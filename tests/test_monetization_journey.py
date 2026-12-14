"""Seller purchase journey: catalogue, order creation and gateway hand-off.

The monetization module carries the money path, so its ordering rules (who may
buy what, and when the gateway is contacted) are covered explicitly here.

Fixes applied compared to the earlier version:

* ``KIDAREH_SEED_DEMO_DATA="0"`` is truthy in Python (``bool("0") is True``),
  so an ``if os.environ.get(...)`` check in the app would have seeded demo
  data, shifting row ids and breaking the hardcoded ids. We now ``delenv`` the
  variable unambiguously.
* All env vars the app reads (``LIARA_APP_ID``, ``KAVENEGAR_API_KEY``,
  ``ADMIN_PHONE``, ``ZIBAL_MERCHANT``, ``ZIBAL_MERCHANT_ID``) are cleared
  before each test, so the package catalogue test is not affected by another
  test that set ``ZIBAL_MERCHANT``.
* The ``seller`` fixture set ``user_id=1`` in the session *before* inserting
  the user. It now inserts, captures ``lastrowid`` and only then primes the
  session.
* Ids in the fixture return value are real ``lastrowid`` values, not ``1``.
* Inserts are committed explicitly.
* ``phone_verified_at`` is an ISO datetime, not the literal ``"verified"``.
* The listing-tag test looks the listing up by id, not by ``items[0]``.
* The seller-without-store test no longer picks a magic id (``7``); it uses
  ``lastrowid``.
"""
import datetime as dt
import importlib

import pytest

from kidareh import create_app
from kidareh.core import get_connection, initialize_database


VERIFIED_AT = dt.datetime(2020, 1, 1, tzinfo=dt.timezone.utc).isoformat()
CSRF_TOKEN = "money-csrf"

_ENV_VARS_TO_CLEAR = (
    "LIARA_APP_ID",
    "KIDAREH_SEED_DEMO_DATA",
    "KAVENEGAR_API_KEY",
    "ADMIN_PHONE",
    "ZIBAL_MERCHANT",
    "ZIBAL_MERCHANT_ID",
    "SECRET_KEY",
)


def _patch_db_path(monkeypatch, db_path):
    """Patch ``DATABASE_PATH`` at every import site that may own it."""
    import main as app_module  # local import: not used by the app fixture
    monkeypatch.setattr(app_module, "DATABASE_PATH", db_path, raising=False)
    for module_name in ("kidareh.core", "kidareh.schema_init"):
        try:
            module = importlib.import_module(module_name)
        except Exception:
            continue
        monkeypatch.setattr(module, "DATABASE_PATH", db_path, raising=False)


@pytest.fixture()
def app(tmp_path, monkeypatch):
    for name in _ENV_VARS_TO_CLEAR:
        monkeypatch.delenv(name, raising=False)

    db_path = tmp_path / "instance" / "monetization.sqlite3"
    _patch_db_path(monkeypatch, db_path)

    application = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "monetization-test-secret",
            "DATABASE_PATH": str(db_path),
            "UPLOAD_FOLDER": str(tmp_path / "uploads"),
        }
    )
    with application.app_context():
        initialize_database()
    return application


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def seller(client):
    """A signed-in seller that owns a store with one listing."""
    with client.application.app_context():
        with get_connection() as db:
            user_id = db.execute(
                "INSERT INTO users (name, phone, password_hash, role, phone_verified_at)"
                " VALUES ('فروشنده', '09121112222', 'hash', 'seller', ?)",
                (VERIFIED_AT,),
            ).lastrowid
            store_id = db.execute(
                "INSERT INTO stores (owner_id, name, city) VALUES (?, 'ویترین', 'تهران')",
                (user_id,),
            ).lastrowid
            listing_id = db.execute(
                "INSERT INTO listings (title, category, city, price, owner_id, store_id)"
                " VALUES ('کالای فروشنده', 'home', 'تهران', 1000, ?, ?)",
                (user_id, store_id),
            ).lastrowid
            db.commit()

    with client.session_transaction() as session:
        session["csrf_token"] = CSRF_TOKEN
        session["user_id"] = user_id

    return {
        "user_id": user_id,
        "store_id": store_id,
        "listing_id": listing_id,
    }


def _order(client, **payload):
    return client.post(
        "/api/monetization/orders",
        headers={"X-CSRF-Token": CSRF_TOKEN},
        json=payload,
    )


# ---------------------------------------------------------------------------
# catalogue
# ---------------------------------------------------------------------------
def test_packages_endpoint_exposes_store_and_listing_catalogues(client):
    from kidareh.routes.monetization import PACKAGES, TAG_PACKAGES

    payload = client.get("/api/monetization/packages").get_json()

    assert payload["currency"] == "تومان"
    assert {item["id"] for item in payload["items"]} == {
        item["id"] for item in PACKAGES + TAG_PACKAGES
    }
    assert {item["id"] for item in payload["tag_items"]} == {
        item["id"] for item in TAG_PACKAGES
    }
    # No merchant configured in the test environment, so payment must be closed.
    assert payload["payment_enabled"] is False


# ---------------------------------------------------------------------------
# authentication and CSRF
# ---------------------------------------------------------------------------
def test_order_creation_requires_authentication(app):
    anonymous = app.test_client()
    response = anonymous.post(
        "/api/monetization/orders", json={"package_id": "blue_tick_30d"}
    )
    assert response.status_code == 401


def test_order_creation_requires_csrf(client, seller, monkeypatch):
    """A signed-in user with the wrong CSRF token must be rejected before
    the gateway is contacted."""
    import kidareh.routes.monetization as monetization

    monkeypatch.setenv("ZIBAL_MERCHANT", "test-merchant")
    calls = []
    monkeypatch.setattr(
        monetization,
        "zibal_request",
        lambda url, payload: calls.append((url, payload)) or {"result": 100, "trackId": "1"},
    )

    response = client.post(
        "/api/monetization/orders",
        headers={"X-CSRF-Token": "wrong-token"},
        json={"package_id": "blue_tick_30d"},
    )
    assert response.status_code in (400, 403)
    assert calls == [], "gateway was contacted despite CSRF failure"


# ---------------------------------------------------------------------------
# gateway availability and validation
# ---------------------------------------------------------------------------
def test_payment_is_unavailable_without_gateway_configuration(client, seller):
    response = _order(client, package_id="blue_tick_30d")

    assert response.status_code == 503
    assert response.get_json()["error"] == "payment_unavailable"


def test_unknown_package_is_rejected(client, seller):
    response = _order(client, package_id="package-that-does-not-exist")

    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_package"


def test_tag_credit_order_accepts_quantity_and_rejects_invalid_quantity(client, seller, monkeypatch):
    import kidareh.routes.monetization as monetization

    monkeypatch.setenv("ZIBAL_MERCHANT", "test-merchant")
    monkeypatch.setattr(
        monetization,
        "zibal_request",
        lambda _url, _payload: {"result": 100, "trackId": "4242"},
    )

    invalid = _order(client, package_id="listing_tag_sale", quantity=0)
    fractional = _order(client, package_id="listing_tag_sale", quantity=1.5)
    boolean = _order(client, package_id="listing_tag_sale", quantity=True)
    assert invalid.status_code == 400
    assert fractional.status_code == 400
    assert boolean.status_code == 400
    assert invalid.get_json()["error"] == "invalid_quantity"

    response = _order(client, package_id="listing_tag_sale", quantity=4)
    assert response.status_code == 200
    with client.application.app_context():
        with get_connection() as db:
            order = db.execute("SELECT * FROM monetization_orders WHERE id=?", (response.get_json()["order_id"],)).fetchone()
    assert order["listing_id"] is None
    assert order["quantity"] == 4
    assert order["amount_toman"] == 76000


# ---------------------------------------------------------------------------
# happy path
# ---------------------------------------------------------------------------
def test_successful_order_stores_track_id_and_returns_gateway_url(
    client, seller, monkeypatch
):
    import kidareh.routes.monetization as monetization

    monkeypatch.setenv("ZIBAL_MERCHANT", "test-merchant")
    monkeypatch.setattr(
        monetization,
        "zibal_request",
        lambda _url, _payload: {"result": 100, "trackId": "4242"},
    )

    response = _order(client, package_id="listing_tag_sale", quantity=3)
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["redirect_url"].endswith("/4242")

    order_id = payload["order_id"]
    with client.application.app_context():
        with get_connection() as db:
            order = db.execute(
                "SELECT * FROM monetization_orders WHERE id=?", (order_id,)
            ).fetchone()

    assert order["status"] == "pending"
    assert order["gateway_code"] == "4242"
    assert order["listing_id"] is None
    assert order["quantity"] == 3
    assert order["amount_toman"] == 57000


def test_failed_gateway_request_marks_the_order_failed(client, seller, monkeypatch):
    import kidareh.routes.monetization as monetization

    monkeypatch.setenv("ZIBAL_MERCHANT", "test-merchant")

    def refuse(_url, _payload):
        raise RuntimeError("gateway refused")

    monkeypatch.setattr(monetization, "zibal_request", refuse)

    response = _order(client, package_id="blue_tick_30d")
    assert response.status_code == 503
    body = response.get_json()
    assert body["error"] in (
        "gateway_error",
        "payment_failed",
        "gateway_unavailable",
    ), body

    with client.application.app_context():
        with get_connection() as db:
            failed = db.execute(
                "SELECT COUNT(*) FROM monetization_orders WHERE status='failed'"
            ).fetchone()[0]
    assert failed == 1


# ---------------------------------------------------------------------------
# listing tags
# ---------------------------------------------------------------------------
def test_my_listings_reports_the_active_tag(client, seller):
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    with client.application.app_context():
        with get_connection() as db:
            db.execute(
                "INSERT INTO listing_tags"
                " (listing_id, user_id, tag_type, starts_at, ends_at, status, order_id)"
                " VALUES (?, ?, 'listing_tag_sale', ?, ?, 'active', 1)",
                (
                    seller["listing_id"],
                    seller["user_id"],
                    now.isoformat(),
                    (now + timedelta(days=7)).isoformat(),
                ),
            )
            db.commit()

    payload = client.get("/api/my/listings").get_json()
    target = next(
        item for item in payload["items"] if item["id"] == seller["listing_id"]
    )
    assert target["active_tag"] == "listing_tag_sale"
    assert payload["tag_labels"]["listing_tag_sale"] == "حراج"


# ---------------------------------------------------------------------------
# store requirement
# ---------------------------------------------------------------------------
def test_seller_without_a_store_cannot_buy_a_store_package(client, monkeypatch):
    import kidareh.routes.monetization as monetization

    monkeypatch.setenv("ZIBAL_MERCHANT", "test-merchant")
    monkeypatch.setattr(
        monetization,
        "zibal_request",
        lambda _url, _payload: {"result": 100, "trackId": "1"},
    )

    with client.application.app_context():
        with get_connection() as db:
            user_id = db.execute(
                "INSERT INTO users (name, phone, password_hash, role, phone_verified_at)"
                " VALUES ('بدون ویترین', '09121119999', 'hash', 'seller', ?)",
                (VERIFIED_AT,),
            ).lastrowid
            db.commit()

    with client.session_transaction() as session:
        session["csrf_token"] = CSRF_TOKEN
        session["user_id"] = user_id

    response = _order(client, package_id="blue_tick_30d")

    assert response.status_code == 409
    assert response.get_json()["error"] == "store_required"

# ---------------------------------------------------------------------------
# capped 24-hour store banner inventory
# ---------------------------------------------------------------------------
def test_banner_order_reserves_a_slot_and_activates_after_verified_payment(
    client, seller, monkeypatch
):
    import kidareh.routes.monetization as monetization

    monkeypatch.setenv("ZIBAL_MERCHANT", "test-merchant")
    gateway_calls = []

    def gateway(url, payload):
        gateway_calls.append((url, payload))
        if url == monetization.ZIBAL_VERIFY_URL:
            order_id = int(str(payload["trackId"]))
            with client.application.app_context():
                with get_connection() as db:
                    order = db.execute(
                        "SELECT id FROM monetization_orders WHERE gateway_code=?",
                        (str(payload["trackId"]),),
                    ).fetchone()
            return {
                "result": 201,
                "amount": 190000,
                "orderId": f"kidareh-{order['id']}",
                "refNumber": "banner-ref",
            }
        return {"result": 100, "trackId": "8181"}

    monkeypatch.setattr(monetization, "zibal_request", gateway)
    response = _order(
        client, package_id="store_banner_24h", campaign_key="spring"
    )
    assert response.status_code == 200
    order_id = response.get_json()["order_id"]

    with client.application.app_context():
        with get_connection() as db:
            order = db.execute(
                "SELECT * FROM monetization_orders WHERE id=?", (order_id,)
            ).fetchone()
            occupied = db.execute(
                "SELECT COUNT(*) FROM monetization_banner_slots WHERE expires_at>?",
                (dt.datetime.now(dt.timezone.utc).isoformat(),),
            ).fetchone()[0]
    assert order["campaign_key"] == "spring"
    assert order["banner_slot_no"] is None
    assert occupied == 0

    callback = client.get(
        f"/monetization/callback?order_id={order_id}&trackId=8181&success=1"
    )
    assert callback.status_code == 302
    assert "campaign=banner" in callback.headers["Location"]

    with client.application.app_context():
        with get_connection() as db:
            paid = db.execute(
                "SELECT status FROM monetization_orders WHERE id=?", (order_id,)
            ).fetchone()
            promotion = db.execute(
                "SELECT * FROM store_promotions WHERE store_id=? AND package_id='store_banner_24h'",
                (seller["store_id"],),
            ).fetchone()
            slot = db.execute(
                "SELECT * FROM monetization_banner_slots WHERE order_id=?",
                (order_id,),
            ).fetchone()
    assert paid["status"] == "active"
    assert promotion["campaign_key"] == "spring"
    assert promotion["banner_slot_no"] == slot["slot_no"]
    assert slot["expires_at"] > dt.datetime.now(dt.timezone.utc).isoformat()
    assert len(gateway_calls) == 2


def test_banner_capacity_full_still_accepts_payment_and_queues_order(
    client, seller, monkeypatch
):
    import kidareh.routes.monetization as monetization

    monkeypatch.setenv("ZIBAL_MERCHANT", "test-merchant")
    calls = []

    def gateway(url, payload):
        calls.append((url, payload))
        if url == monetization.ZIBAL_VERIFY_URL:
            with client.application.app_context():
                with get_connection() as db:
                    order = db.execute("SELECT id FROM monetization_orders WHERE gateway_code='9090'").fetchone()
            return {"result": 201, "amount": 190000, "orderId": f"kidareh-{order['id']}", "refNumber": "queued-ref"}
        return {"result": 100, "trackId": "9090"}

    monkeypatch.setattr(monetization, "zibal_request", gateway)
    future = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=3)).isoformat()
    with client.application.app_context():
        with get_connection() as db:
            for slot_no in range(1, 11):
                db.execute(
                    "UPDATE monetization_banner_slots SET order_id=?, expires_at=? WHERE slot_no=?",
                    (1000 + slot_no, future, slot_no),
                )

    response = _order(client, package_id="store_banner_24h", campaign_key="winter")
    assert response.status_code == 200
    order_id = response.get_json()["order_id"]
    callback = client.get(f"/monetization/callback?order_id={order_id}&trackId=9090&success=1")
    assert callback.status_code == 302
    assert "payment=queued" in callback.headers["Location"]
    with client.application.app_context():
        with get_connection() as db:
            queued = db.execute("SELECT status FROM monetization_orders WHERE id=?", (order_id,)).fetchone()
    assert queued["status"] == "queued"
    assert len(calls) == 2



def test_paid_banner_queue_promotes_fifo_order_when_a_slot_expires(client, seller, monkeypatch):
    import kidareh.routes.monetization as monetization

    monkeypatch.setenv("ZIBAL_MERCHANT", "test-merchant")
    def gateway(url, payload):
        if url == monetization.ZIBAL_VERIFY_URL:
            with client.application.app_context():
                with get_connection() as db:
                    order = db.execute("SELECT id FROM monetization_orders WHERE gateway_code='9191'").fetchone()
            return {"result": 201, "amount": 190000, "orderId": f"kidareh-{order['id']}", "refNumber": "fifo-ref"}
        return {"result": 100, "trackId": "9191"}
    monkeypatch.setattr(monetization, "zibal_request", gateway)

    future = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=3)).isoformat()
    with client.application.app_context():
        with get_connection() as db:
            for slot_no in range(1, 11):
                db.execute(
                    "UPDATE monetization_banner_slots SET order_id=?, expires_at=? WHERE slot_no=?",
                    (2000 + slot_no, future, slot_no),
                )
    created = _order(client, package_id="store_banner_24h", campaign_key="festival")
    order_id = created.get_json()["order_id"]
    client.get(f"/monetization/callback?order_id={order_id}&trackId=9191&success=1")

    with client.application.app_context():
        with get_connection() as db:
            db.execute(
                "UPDATE monetization_banner_slots SET expires_at=? WHERE slot_no=1",
                ((dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=5)).isoformat(),),
            )
    status = client.get("/api/monetization/status").get_json()
    assert status["banner_queue"] == []
    with client.application.app_context():
        with get_connection() as db:
            promoted = db.execute("SELECT status, banner_slot_no FROM monetization_orders WHERE id=?", (order_id,)).fetchone()
            promotion = db.execute("SELECT * FROM store_promotions WHERE store_id=? AND package_id='store_banner_24h' AND status='active'", (seller["store_id"],)).fetchone()
    assert promoted["status"] == "active"
    assert promoted["banner_slot_no"] == 1
    assert promotion["campaign_key"] == "festival"


def test_applying_tag_consumes_one_credit_and_starts_7_day_term(client, seller):
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    with client.application.app_context():
        with get_connection() as db:
            purchase = db.execute(
                """INSERT INTO monetization_orders
                   (user_id,store_id,package_id,amount_toman,status,quantity)
                   VALUES (?,?,? ,19000,'paid',2) RETURNING id""",
                (seller["user_id"], seller["store_id"], "listing_tag_sale"),
            ).fetchone()
            order_id = purchase["id"]
            db.execute(
                """INSERT INTO tag_credit_lots
                   (user_id,store_id,package_id,source_order_id,quantity_remaining,expires_at)
                   VALUES (?,?,?,?,2,?)""",
                (seller["user_id"], seller["store_id"], "listing_tag_sale", order_id,
                 (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=30)).isoformat()),
            )
    response = client.post(
        "/api/listing-tags/apply",
        headers={"X-CSRF-Token": CSRF_TOKEN},
        json={"listing_id": seller["listing_id"], "package_id": "listing_tag_sale"},
    )
    assert response.status_code == 200
    with client.application.app_context():
        with get_connection() as db:
            lot = db.execute("SELECT quantity_remaining FROM tag_credit_lots WHERE source_order_id=?", (order_id,)).fetchone()
            tag = db.execute("SELECT * FROM listing_tags WHERE listing_id=? AND status='active'", (seller["listing_id"],)).fetchone()
            ledger = db.execute("SELECT delta, reason FROM tag_credit_ledger WHERE listing_id=?", (seller["listing_id"],)).fetchone()
    assert lot["quantity_remaining"] == 1
    assert tag["tag_type"] == "listing_tag_sale"
    assert dt.datetime.fromisoformat(tag["ends_at"]) - dt.datetime.fromisoformat(tag["starts_at"]) == dt.timedelta(days=7)
    assert (ledger["delta"], ledger["reason"]) == (-1, "apply")

def test_banner_purchase_requires_a_known_campaign(client, seller, monkeypatch):
    monkeypatch.setenv("ZIBAL_MERCHANT", "test-merchant")
    response = _order(
        client, package_id="store_banner_24h", campaign_key="not-a-campaign"
    )
    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_campaign"


def test_sales_center_is_the_single_seller_promotion_page(client, seller):
    center = client.get("/seller/tags")
    assert center.status_code == 200
    assert "مرکز فروش کی‌داره" in center.get_data(as_text=True)
    assert "کارت بنر ۲۴ ساعته کی‌داره" in center.get_data(as_text=True)

    legacy = client.get("/monetization")
    assert legacy.status_code == 302
    assert legacy.headers["Location"].endswith("/seller/tags")


def test_expired_tag_credit_cannot_be_applied_and_is_written_off(client, seller):
    now = dt.datetime.now(dt.timezone.utc)
    with client.application.app_context():
        with get_connection() as db:
            purchase = db.execute(
                """INSERT INTO monetization_orders
                   (user_id,store_id,package_id,amount_toman,status,quantity)
                   VALUES (?,?,? ,19000,'paid',2) RETURNING id""",
                (seller["user_id"], seller["store_id"], "listing_tag_sale"),
            ).fetchone()
            order_id = purchase["id"]
            db.execute(
                """INSERT INTO tag_credit_lots
                   (user_id,store_id,package_id,source_order_id,quantity_remaining,expires_at)
                   VALUES (?,?,?,?,2,?)""",
                (seller["user_id"], seller["store_id"], "listing_tag_sale", order_id,
                 (now - dt.timedelta(seconds=1)).isoformat()),
            )
    response = client.post(
        "/api/listing-tags/apply",
        headers={"X-CSRF-Token": CSRF_TOKEN},
        json={"listing_id": seller["listing_id"], "package_id": "listing_tag_sale"},
    )
    assert response.status_code == 409
    assert response.get_json()["error"] == "insufficient_tag_credit"
    with client.application.app_context():
        with get_connection() as db:
            lot = db.execute("SELECT quantity_remaining FROM tag_credit_lots WHERE source_order_id=?", (order_id,)).fetchone()
            ledger = db.execute("SELECT delta, reason FROM tag_credit_ledger WHERE order_id=? ORDER BY id", (order_id,)).fetchall()
    assert lot["quantity_remaining"] == 0
    assert [(row["delta"], row["reason"]) for row in ledger] == [(-2, "expired")]


def test_verified_tag_payment_grants_credit_with_30_day_expiry(client, seller, monkeypatch):
    import kidareh.routes.monetization as monetization

    monkeypatch.setenv("ZIBAL_MERCHANT", "test-merchant")
    def gateway(url, payload):
        if url == monetization.ZIBAL_VERIFY_URL:
            with client.application.app_context():
                with get_connection() as db:
                    order = db.execute("SELECT id FROM monetization_orders WHERE gateway_code='5252'").fetchone()
            return {"result": 201, "amount": 380000, "orderId": f"kidareh-{order['id']}", "refNumber": "tag-credit-ref"}
        return {"result": 100, "trackId": "5252"}

    monkeypatch.setattr(monetization, "zibal_request", gateway)
    response = _order(client, package_id="listing_tag_sale", quantity=2)
    assert response.status_code == 200
    order_id = response.get_json()["order_id"]
    callback_url = f"/monetization/callback?order_id={order_id}&trackId=5252&success=1"
    callback = client.get(callback_url)
    assert callback.status_code == 302
    assert "payment=success" in callback.headers["Location"]
    # A repeated gateway redirect must remain a success without granting twice.
    repeated = client.get(callback_url)
    assert repeated.status_code == 302
    assert "payment=success" in repeated.headers["Location"]
    with client.application.app_context():
        with get_connection() as db:
            lot = db.execute("SELECT quantity_remaining, expires_at FROM tag_credit_lots WHERE source_order_id=?", (order_id,)).fetchone()
            purchases = db.execute("SELECT COUNT(*) FROM tag_credit_ledger WHERE order_id=? AND reason='purchase'", (order_id,)).fetchone()[0]
    assert lot["quantity_remaining"] == 2
    assert purchases == 1
    remaining = dt.datetime.fromisoformat(lot["expires_at"]) - dt.datetime.now(dt.timezone.utc)
    assert dt.timedelta(days=29, hours=23) < remaining <= dt.timedelta(days=30, seconds=2)


def test_buyer_cannot_use_seller_monetization_endpoints(client, monkeypatch):
    import kidareh.routes.monetization as monetization

    monkeypatch.setenv("ZIBAL_MERCHANT", "test-merchant")
    gateway_calls = []
    monkeypatch.setattr(monetization, "zibal_request", lambda *args: gateway_calls.append(args) or {"result": 100, "trackId": "7777"})
    with client.application.app_context():
        with get_connection() as db:
            user_id = db.execute(
                "INSERT INTO users (name, phone, password_hash, role, phone_verified_at)"
                " VALUES ('خریدار', '09121113333', 'hash', 'buyer', ?)",
                (VERIFIED_AT,),
            ).lastrowid
            store_id = db.execute(
                "INSERT INTO stores (owner_id, name, city) VALUES (?, 'فروشگاه آزمایشی', 'تهران')",
                (user_id,),
            ).lastrowid
            listing_id = db.execute(
                "INSERT INTO listings (title, category, city, price, owner_id, store_id)"
                " VALUES ('کالا', 'home', 'تهران', 1000, ?, ?)",
                (user_id, store_id),
            ).lastrowid
            db.commit()
    with client.session_transaction() as session:
        session["csrf_token"] = CSRF_TOKEN
        session["user_id"] = user_id

    order = _order(client, package_id="blue_tick_30d")
    apply = client.post(
        "/api/listing-tags/apply",
        headers={"X-CSRF-Token": CSRF_TOKEN},
        json={"listing_id": listing_id, "package_id": "listing_tag_sale"},
    )
    status = client.get("/api/monetization/status")
    assert order.status_code == 403
    assert apply.status_code == 403
    assert status.status_code == 403
    assert gateway_calls == []


def test_zibal_amount_mismatch_never_grants_tag_credits(client, seller, monkeypatch):
    import kidareh.routes.monetization as monetization

    monkeypatch.setenv("ZIBAL_MERCHANT", "test-merchant")
    def gateway(url, payload):
        if url == monetization.ZIBAL_VERIFY_URL:
            with client.application.app_context():
                with get_connection() as db:
                    order = db.execute("SELECT id FROM monetization_orders WHERE gateway_code='6262'").fetchone()
            return {"result": 201, "amount": 1, "orderId": f"kidareh-{order['id']}", "refNumber": "wrong-amount"}
        return {"result": 100, "trackId": "6262"}

    monkeypatch.setattr(monetization, "zibal_request", gateway)
    response = _order(client, package_id="listing_tag_sale", quantity=1)
    order_id = response.get_json()["order_id"]
    callback = client.get(f"/monetization/callback?order_id={order_id}&trackId=6262&success=1")
    assert callback.status_code == 302
    assert "payment=unverified" in callback.headers["Location"]
    with client.application.app_context():
        with get_connection() as db:
            order = db.execute("SELECT status FROM monetization_orders WHERE id=?", (order_id,)).fetchone()
            credits = db.execute("SELECT COUNT(*) FROM tag_credit_lots WHERE source_order_id=?", (order_id,)).fetchone()[0]
    assert order["status"] == "pending"
    assert credits == 0


def test_cancel_flag_cannot_override_a_verified_successful_zibal_payment(client, seller, monkeypatch):
    import kidareh.routes.monetization as monetization

    monkeypatch.setenv("ZIBAL_MERCHANT", "test-merchant")
    verify_calls = []
    def gateway(url, payload):
        if url == monetization.ZIBAL_VERIFY_URL:
            verify_calls.append(payload)
            with client.application.app_context():
                with get_connection() as db:
                    order = db.execute("SELECT id FROM monetization_orders WHERE gateway_code='7373'").fetchone()
            return {"result": 201, "amount": 190000, "orderId": f"kidareh-{order['id']}", "refNumber": "verified-despite-query"}
        return {"result": 100, "trackId": "7373"}

    monkeypatch.setattr(monetization, "zibal_request", gateway)
    response = _order(client, package_id="store_banner_24h", campaign_key="always_on")
    order_id = response.get_json()["order_id"]
    callback = client.get(f"/monetization/callback?order_id={order_id}&trackId=7373&success=0")
    assert callback.status_code == 302
    assert "payment=success" in callback.headers["Location"]
    assert verify_calls == [{"trackId": 7373}]
    with client.application.app_context():
        with get_connection() as db:
            order = db.execute("SELECT status FROM monetization_orders WHERE id=?", (order_id,)).fetchone()
    assert order["status"] == "active"
