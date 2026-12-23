"""End-to-end journeys and regression guards for the defects fixed after review.

Each test here protects the exact behaviour that was repaired:

* duplicate blueprint routes silently shadowing a page handler,
* accounts auto-created with a placeholder name instead of the entered profile,
* SQLite connections left open by the request path,
* feature tables created while serving a request instead of at start-up,
* ISO timestamps compared against SQLite's ``CURRENT_TIMESTAMP``.
"""
import importlib
import os
import queue
import re
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from kidareh import create_app
from kidareh.core import get_connection, initialize_database


# Env vars that create_app (or initialize_database) reads. Any that leak from
# the host (e.g. Liara CI) would move us into a different code path.
_ENV_VARS_TO_CLEAR = (
    "LIARA_APP_ID",
    "KIDAREH_SEED_DEMO_DATA",
    "KAVENEGAR_API_KEY",
    "ZIBAL_MERCHANT",
    "ZIBAL_MERCHANT_ID",
    "ADMIN_PHONE",
    "SECRET_KEY",
)


@pytest.fixture()
def app(tmp_path, monkeypatch):
    """Fresh, deterministic app on a throwaway DB.

    Note: we use ``delenv`` rather than ``setenv("KIDAREH_SEED_DEMO_DATA", "0")``.
    ``bool("0")`` is True in Python, so an ``if os.environ.get(...)`` check in
    the app would interpret "0" as "seed demo data". Deleting the variable is
    unambiguous.
    """
    for name in _ENV_VARS_TO_CLEAR:
        monkeypatch.delenv(name, raising=False)

    application = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "journey-test-secret",
            "DATABASE_PATH": str(tmp_path / "instance" / "journey.sqlite3"),
            "UPLOAD_FOLDER": str(tmp_path / "uploads"),
        }
    )
    with application.app_context():
        initialize_database()
    return application


@pytest.fixture()
def client(app):
    return app.test_client()


CSRF = "journey-csrf"


def _prime_session(client, **extra):
    """Seed the CSRF token the API expects, as a rendered page would."""
    with client.session_transaction() as session:
        session["csrf_token"] = CSRF
        session.update(extra)


def _answer_challenge(client):
    question = client.get("/api/auth/challenge").get_json()["question"]
    numbers = re.search(r"(\d+)\s*\+\s*(\d+)", question)
    assert numbers
    return str(int(numbers.group(1)) + int(numbers.group(2)))


def _request_otp(client, phone, monkeypatch, **extra):
    """Send an OTP with the SMS provider stubbed out and return the code."""
    import kidareh.routes.auth as auth_routes

    monkeypatch.setattr(auth_routes, "send_otp", lambda _phone, _code: True)
    client.application.config["TESTING_OTP_CODE"] = True
    _prime_session(client)

    payload = {
        "phone": phone,
        "captcha_answer": _answer_challenge(client),
        "terms_accepted": True,
    }
    payload.update(extra)
    response = client.post(
        "/api/auth/request-otp", json=payload, headers={"X-CSRF-Token": CSRF}
    )
    assert response.status_code == 200, response.get_json()
    return response.get_json()["test_code"]


def _patch_sqlite_connect(monkeypatch, tracking_connect):
    """Patch ``sqlite3.connect`` at every plausible import site.

    ``kidareh.core`` might do ``import sqlite3; sqlite3.connect(...)`` or
    ``from sqlite3 import connect; connect(...)``. The second pattern is not
    affected by patching ``sqlite3.connect`` alone, so we also patch the
    module-level name when it exists and differs.
    """
    monkeypatch.setattr(sqlite3, "connect", tracking_connect)
    for module_name in ("kidareh.core", "kidareh.schema_init"):
        try:
            module = importlib.import_module(module_name)
        except Exception:
            continue
        if hasattr(module, "connect") and module.connect is not tracking_connect:
            monkeypatch.setattr(module, "connect", tracking_connect)


# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------
def test_no_two_blueprints_claim_the_same_page(app):
    """A shadowed page handler renders the wrong context (packages went missing)."""
    owners = {}
    for rule in app.url_map.iter_rules():
        if rule.endpoint == "static":
            continue
        owners.setdefault(rule.rule, set()).add(rule.endpoint)

    cross_blueprint = {
        url: sorted(endpoints)
        for url, endpoints in owners.items()
        if len({endpoint.split(".")[0] for endpoint in endpoints}) > 1
    }
    assert cross_blueprint == {}


def test_legacy_monetization_page_redirects_to_unified_seller_center(client, app):
    with app.app_context():
        with get_connection() as connection:
            user_id = connection.execute(
                "INSERT INTO users (name, phone, password_hash, role) VALUES (?, ?, ?, ?)",
                ("فروشنده آزمایشی", "09120000005", "test-hash", "seller"),
            ).lastrowid

    with client.session_transaction() as session:
        session["user_id"] = user_id

    response = client.get("/monetization")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/seller/tags")

    center = client.get(response.headers["Location"])
    assert center.status_code == 200
    body = center.get_data(as_text=True)
    assert "مرکز فروش کی‌داره" in body
    assert 'data-package="listing_tag_sale"' in body
    assert 'data-package="store_banner_24h"' in body


def test_auth_endpoints_are_never_cached(client):
    response = client.get("/api/auth/challenge")
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "private, no-store, max-age=0"
    assert response.headers["Pragma"] == "no-cache"
    assert "Cookie" in response.headers["Vary"]


# ---------------------------------------------------------------------------
# Seller registration journey
# ---------------------------------------------------------------------------
def test_seller_signup_defers_store_creation_to_onboarding(
    app, client, monkeypatch
):
    code = _request_otp(
        client, "09121110000", monkeypatch, registering=True, role="seller"
    )

    verified = client.post(
        "/api/auth/verify-otp",
        json={"code": code},
        headers={"X-CSRF-Token": CSRF},
    )
    assert verified.status_code == 200
    payload = verified.get_json()
    assert payload["existing_user"] is False
    assert payload["phone_verified"] is True
    assert "phone" not in payload

    created = client.post(
        "/api/auth/complete-profile",
        headers={"X-CSRF-Token": CSRF},
        json={"name": "سارا احمدی", "role": "seller"},
    )
    assert created.status_code == 200, created.get_json()
    result = created.get_json()
    user = result["user"]

    assert user["name"] == "سارا احمدی"
    assert user["role"] == "seller"
    assert user["city"] == ""
    assert result["store"] is None
    assert result["onboarding_required"] is True

    # Store creation is a separate, resumable step in the seller dashboard.
    csrf = result["csrf_token"]
    store_response = client.post(
        "/api/stores",
        headers={"X-CSRF-Token": csrf},
        json={
            "name": "ویترین سارا",
            "category": "لوازم خانه",
            "city": "تهران",
            "description": "",
        },
    )
    assert store_response.status_code == 201, store_response.get_json()
    store = store_response.get_json()["item"]
    assert store["name"] == "ویترین سارا"

    # The seller can publish a product after completing the store step.
    product = client.post(
        "/api/listings",
        headers={"X-CSRF-Token": csrf},
        json={
            "title": "میز کار چوبی",
            "category": "home",
            "city": "تهران",
            "price": 2450000,
            "description": "میز مرتب و خوش‌ساخت",
        },
    )
    assert product.status_code == 201, product.get_json()
    assert product.get_json()["item"]["store_id"] == store["id"]

    detail = client.get(f"/product/{product.get_json()['item']['id']}")
    assert detail.status_code == 200


def test_buyer_signup_does_not_require_residential_city(app, client, monkeypatch):
    code = _request_otp(
        client, "09121110001", monkeypatch, registering=True, role="buyer"
    )
    verified = client.post(
        "/api/auth/verify-otp",
        json={"code": code},
        headers={"X-CSRF-Token": CSRF},
    )
    assert verified.status_code == 200
    assert verified.get_json()["phone_verified"] is True

    created = client.post(
        "/api/auth/complete-profile",
        headers={"X-CSRF-Token": CSRF},
        json={"name": "خریدار تازه", "role": "buyer"},
    )
    assert created.status_code == 200, created.get_json()
    assert created.get_json()["user"]["city"] == ""

    # A stale or invalid browser-side city is optional too; it cannot block
    # account creation or be persisted as a residential address.
    code = _request_otp(
        client, "09121110004", monkeypatch, registering=True, role="buyer"
    )
    verified = client.post(
        "/api/auth/verify-otp",
        json={"code": code},
        headers={"X-CSRF-Token": CSRF},
    )
    assert verified.status_code == 200
    created = client.post(
        "/api/auth/complete-profile",
        headers={"X-CSRF-Token": CSRF},
        json={"name": "خریدار دوم", "role": "buyer", "city": "شهر خیالی"},
    )
    assert created.status_code == 200, created.get_json()
    assert created.get_json()["user"]["city"] == ""


# ---------------------------------------------------------------------------
# Database plumbing
# ---------------------------------------------------------------------------
def test_database_connection_is_closed_after_use(app, monkeypatch):
    """The adapter must close its SQLAlchemy Connection after each scope."""
    opened = []
    engine = app.extensions["kidareh_db"].engine
    original_connect = engine.connect

    def tracking_connect(*args, **kwargs):
        connection = original_connect(*args, **kwargs)
        opened.append(connection)
        return connection

    monkeypatch.setattr(engine, "connect", tracking_connect)

    with app.app_context():
        with get_connection() as connection:
            connection.execute("SELECT 1")

    assert len(opened) == 1
    assert opened[0].closed


def test_database_connection_commits_on_success(app):
    with app.app_context():
        with get_connection() as connection:
            connection.execute(
                "INSERT INTO users (name, phone, password_hash, role) VALUES (?, ?, ?, ?)",
                ("ذخیره‌شده", "09121110002", "hash", "buyer"),
            )
        with get_connection() as connection:
            row = connection.execute(
                "SELECT 1 FROM users WHERE phone = ?", ("09121110002",)
            ).fetchone()
        assert row is not None


def test_feature_tables_are_created_at_startup(app):
    """Report and rate-limit tables must not be created while serving a request."""
    with app.app_context():
        with get_connection() as connection:
            tables = {
                row["name"]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }

    assert {"otp_rate_limits", "content_reports"} <= tables


def test_report_endpoint_does_not_run_schema_statements(app, client, monkeypatch):
    with app.app_context():
        with get_connection() as connection:
            user_id = connection.execute(
                "INSERT INTO users (name, phone, password_hash, role, phone_verified_at)"
                " VALUES ('گزارش‌دهنده', '09121110003', 'hash', 'buyer', ?)",
                (datetime.now(timezone.utc).isoformat(),),
            ).lastrowid
            listing_id = connection.execute(
                "INSERT INTO listings (title, category, city, price)"
                " VALUES ('کالا', 'home', 'تهران', 1000)"
            ).lastrowid

    _prime_session(client, user_id=user_id)

    statements = []
    original_connect = sqlite3.connect

    def tracing_connect(*args, **kwargs):
        connection = original_connect(*args, **kwargs)
        connection.set_trace_callback(statements.append)
        return connection

    _patch_sqlite_connect(monkeypatch, tracing_connect)

    response = client.post(
        "/api/reports",
        headers={"X-CSRF-Token": CSRF},
        json={
            "target_type": "listing",
            "target_id": listing_id,
            "reason": "spam",
            "details": "تست",
        },
    )
    assert response.status_code == 201

    schema_statements = [
        statement
        for statement in statements
        if "CREATE TABLE" in statement.upper() or "CREATE INDEX" in statement.upper()
    ]
    assert schema_statements == []


# ---------------------------------------------------------------------------
# Timestamps
# ---------------------------------------------------------------------------
def test_expired_store_promotion_is_not_reported_active(app, client):
    now = datetime.now(timezone.utc)
    expired = (now - timedelta(hours=5)).isoformat()  # expired earlier today
    live = (now + timedelta(days=2)).isoformat()

    with app.app_context():
        with get_connection() as connection:
            user_id = connection.execute(
                "INSERT INTO users (name, phone, password_hash, role, phone_verified_at)"
                " VALUES ('فروشنده', '09121110004', 'hash', 'seller', ?)",
                (now.isoformat(),),
            ).lastrowid
            store_id = connection.execute(
                "INSERT INTO stores (owner_id, name, city) VALUES (?, 'ویترین', 'تهران')",
                (user_id,),
            ).lastrowid
            connection.execute(
                "INSERT INTO store_promotions"
                " (store_id, user_id, package_id, starts_at, ends_at, status)"
                " VALUES (?, ?, 'market_story_1d', ?, ?, 'active')",
                (store_id, user_id, expired, expired),
            )
            connection.execute(
                "INSERT INTO store_promotions"
                " (store_id, user_id, package_id, starts_at, ends_at, status)"
                " VALUES (?, ?, 'homepage_banner_7d', ?, ?, 'active')",
                (store_id, user_id, expired, live),
            )

    _prime_session(client, user_id=user_id)
    payload = client.get("/api/monetization/status").get_json()
    assert [promotion["package_id"] for promotion in payload["promotions"]] == [
        "homepage_banner_7d"
    ]


# ---------------------------------------------------------------------------
# Concurrent start-up
# ---------------------------------------------------------------------------
def _initialize_in_child(database_path, upload_folder, outcomes):
    """Run initialize_database() in a forked worker, as a Gunicorn worker would."""
    # Under fork the child inherits the parent's ``os.environ`` and any
    # module-level constants already imported. Passing the path through the
    # app config is the only reliable way to target the intended DB.
    os.environ["DATABASE_PATH"] = database_path
    os.environ["UPLOAD_FOLDER"] = upload_folder
    os.environ["KIDAREH_SEED_DEMO_DATA"] = "false"
    try:
        # Re-import to be sure the child reads the fresh environment for any
        # module that reads env at import-time.
        for name in list(sys_modules_to_reload()):
            sys_modules_to_reload_pop(name)

        from kidareh import create_app
        from kidareh.core import initialize_database as init_db

        worker_app = create_app({
            "TESTING": True,
            "SECRET_KEY": "concurrent-worker-test-secret",
            "DATABASE_PATH": database_path,
            "UPLOAD_FOLDER": upload_folder,
        })
        with worker_app.app_context():
            init_db()
        outcomes.put("ok")
    except Exception as error:  # pragma: no cover - reported via the queue
        outcomes.put(f"{type(error).__name__}: {error}")


def sys_modules_to_reload():
    import sys
    return [
        name
        for name in sys.modules
        if name == "kidareh.core" or name.startswith("kidareh.")
    ]


def sys_modules_to_reload_pop(name):
    import sys
    sys.modules.pop(name, None)


def test_concurrent_schema_initialization_does_not_crash_workers(tmp_path):
    """Four workers booting at once used to collide on the migration ledger."""
    import multiprocessing

    if not hasattr(os, "fork"):  # pragma: no cover - spawn-only platforms
        pytest.skip("fork-based worker simulation is unavailable")

    concurrent_db = tmp_path / "concurrent.sqlite3"
    outcomes = multiprocessing.Queue()
    workers = [
        multiprocessing.Process(
            target=_initialize_in_child,
            args=(str(concurrent_db), str(tmp_path / "up"), outcomes),
        )
        for _ in range(4)
    ]
    for worker in workers:
        worker.start()

    try:
        results = [outcomes.get(timeout=120) for _ in workers]
    except queue.Empty:
        for worker in workers:
            if worker.is_alive():
                worker.terminate()
        pytest.fail("workers did not report within 120s")

    for worker in workers:
        worker.join(timeout=30)
        if worker.is_alive():
            worker.terminate()

    assert results == ["ok"] * 4, results

    # Guard against the silent-pass failure mode where initialize_database()
    # reads DATABASE_PATH from a module-level constant or the parent's env
    # instead of from the worker app's config: in that case the workers would
    # have raced on ``journey.sqlite3`` (the parent DB) and left
    # ``concurrent.sqlite3`` empty, while the test still saw four "ok"s.
    assert concurrent_db.exists(), "workers did not create the concurrent DB"
    with sqlite3.connect(str(concurrent_db)) as conn:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
    assert "users" in tables, f"concurrent DB has no schema: {sorted(tables)}"


# ---------------------------------------------------------------------------
# OTP server-side secrets
# ---------------------------------------------------------------------------
def test_otp_challenge_secrets_are_server_side_and_success_is_one_time(
    app, client, monkeypatch
):
    code = _request_otp(
        client, "09121110009", monkeypatch, registering=True, role="buyer"
    )

    with client.session_transaction() as session:
        assert session.get("otp_challenge_id")
        assert "otp_hash" not in session
        assert "otp_phone" not in session
        assert "otp_expires_at" not in session
        challenge_id = session["otp_challenge_id"]

    with app.app_context():
        with get_connection() as connection:
            challenge = connection.execute(
                "SELECT phone, otp_hash, attempts, consumed_at FROM otp_challenges WHERE id = ?",
                (challenge_id,),
            ).fetchone()
    assert challenge["phone"] == "09121110009"
    assert challenge["otp_hash"]
    assert challenge["attempts"] == 0
    assert challenge["consumed_at"] is None

    verified = client.post(
        "/api/auth/verify-otp",
        json={"code": code},
        headers={"X-CSRF-Token": CSRF},
    )
    assert verified.status_code == 200
    assert verified.get_json()["existing_user"] is False

    with app.app_context():
        with get_connection() as connection:
            consumed = connection.execute(
                "SELECT consumed_at FROM otp_challenges WHERE id = ?",
                (challenge_id,),
            ).fetchone()
    assert consumed["consumed_at"] is not None

    replay = client.post(
        "/api/auth/verify-otp",
        json={"code": code},
        headers={"X-CSRF-Token": CSRF},
    )
    assert replay.status_code == 400
    assert replay.get_json()["error"] == "otp_expired"


def test_otp_failed_attempt_counter_is_persisted_server_side(
    app, client, monkeypatch
):
    _request_otp(
        client, "09121110010", monkeypatch, registering=True, role="buyer"
    )
    with client.session_transaction() as session:
        challenge_id = session["otp_challenge_id"]

    response = client.post(
        "/api/auth/verify-otp",
        json={"code": "000000"},
        headers={"X-CSRF-Token": CSRF},
    )
    assert response.status_code == 400
    assert response.get_json()["error"] == "otp_invalid"

    with app.app_context():
        with get_connection() as connection:
            challenge = connection.execute(
                "SELECT attempts FROM otp_challenges WHERE id = ?",
                (challenge_id,),
            ).fetchone()
    assert challenge["attempts"] == 1