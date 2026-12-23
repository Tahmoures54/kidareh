"""PostgreSQL integration tests for canonical products and local seller offers."""
import os
import datetime as dt

import pytest


VERIFIED_AT = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc).isoformat()
CSRF_TOKEN = "catalog-test-csrf"


def _postgres_app(tmp_path, monkeypatch):
    url = os.environ.get("KIDAREH_TEST_POSTGRES_URL")
    if not url:
        pytest.skip("KIDAREH_TEST_POSTGRES_URL is not configured")
    monkeypatch.setenv("DATABASE_BACKEND", "postgresql")
    monkeypatch.setenv("DATABASE_URL", url)
    from kidareh import create_app
    app = create_app({
        "TESTING": True,
        "SECRET_KEY": "catalog-product-test-secret",
        "DATABASE_BACKEND": "postgresql",
        "DATABASE_URL": url,
        "DATABASE_PATH": str(tmp_path / "unused.sqlite3"),
        "UPLOAD_FOLDER": str(tmp_path / "uploads"),
        "REDIS_URL": "",
    })
    from kidareh.core import initialize_database
    with app.app_context():
        initialize_database()
    return app


def _login(client, user_id):
    with client.session_transaction() as browser:
        browser["user_id"] = user_id
        browser["csrf_token"] = CSRF_TOKEN
    client.environ_base["HTTP_X_CSRF_TOKEN"] = CSRF_TOKEN


def test_catalog_match_requires_review_before_public_offer(tmp_path, monkeypatch):
    app = _postgres_app(tmp_path, monkeypatch)
    from kidareh.core import get_connection

    with app.app_context():
        with get_connection() as db:
            seller = db.execute(
                """INSERT INTO users(name,phone,password_hash,role,phone_verified_at)
                   VALUES(?,?,?,?,?) RETURNING id""",
                ("فروشنده تست", "09121110001", "test-hash", "seller", VERIFIED_AT),
            ).fetchone()["id"]
            store = db.execute(
                """INSERT INTO stores(owner_id,name,city,address,hours,in_person,latitude,longitude)
                   VALUES(?,?,?,?,?,1,35.6892,51.3890) RETURNING id""",
                (seller, "فروشگاه تست کاتالوگ", "تهران", "خیابان نمونه", "۹ تا ۲۱"),
            ).fetchone()["id"]
            listing = db.execute(
                """INSERT INTO listings(title,category,city,price,description,owner_id,store_id,
                       availability_status,price_updated_at,stock_updated_at,latitude,longitude,stock_quantity)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?) RETURNING id""",
                ("گوشی نمونه X 256", "digital", "تهران", 25000000, "کالای تست",
                 seller, store, "in_stock", dt.datetime.now(dt.timezone.utc).isoformat(),
                 dt.datetime.now(dt.timezone.utc).isoformat(), 35.6892, 51.3890, 3),
            ).fetchone()["id"]
            product = db.execute(
                """INSERT INTO catalog_products(canonical_name,normalized_name,brand,model,variant,category)
                   VALUES(?,?,?,?,?,?) RETURNING id""",
                ("گوشی نمونه X", "brand گوشی نمونه x 256", "Brand", "X", "256GB", "digital"),
            ).fetchone()["id"]

    client = app.test_client()
    _login(client, seller)
    # A curated product must be discoverable before any seller has matched an offer.
    catalog_before = client.get("/api/catalog/products?q=گوشی نمونه").get_json()
    assert len(catalog_before["items"]) == 1
    assert catalog_before["items"][0]["offer_count"] == 0

    submitted = client.post(
        f"/api/catalog/listings/{listing}/match",
        json={"product_id": product},
    )
    assert submitted.status_code == 202

    # Pending matches must never leak into public comparison results.
    before = client.get(f"/api/catalog/products/{product}/offers").get_json()
    assert before["count"] == 0

    with app.app_context():
        with get_connection() as db:
            db.execute(
                "UPDATE listing_product_matches SET status='approved' WHERE listing_id=?",
                (listing,),
            )
    after = client.get(
        f"/api/catalog/products/{product}/offers?lat=35.6892&lon=51.3890&radius_km=5"
    )
    assert after.status_code == 200
    payload = after.get_json()
    assert payload["count"] == 1
    assert payload["items"][0]["store_name"] == "فروشگاه تست کاتالوگ"
    assert payload["items"][0]["distance_km"] == 0
    assert payload["items"][0]["seller_reports_in_stock"] is True
    assert payload["items"][0]["price_freshness"]["state"] == "fresh"
    assert payload["items"][0]["stock_freshness"]["state"] == "fresh"

    with app.app_context():
        with get_connection() as db:
            original_price_updated_at = db.execute(
                "SELECT price_updated_at FROM listings WHERE id=?", (listing,)
            ).fetchone()["price_updated_at"]
            db.execute(
                "UPDATE listings SET stock_updated_at='2020-01-01T00:00:00+00:00' WHERE id=?",
                (listing,),
            )
    stale = client.get(f"/api/catalog/products/{product}/offers").get_json()
    assert stale["items"][0]["stock_freshness"]["state"] == "stale"

    # Updating quantity refreshes stock freshness without falsely refreshing price.
    refreshed = client.patch(f"/api/listings/{listing}", json={"stock_quantity": 2})
    assert refreshed.status_code == 200
    current = client.get(f"/api/catalog/products/{product}/offers").get_json()
    assert current["items"][0]["stock_freshness"]["state"] == "fresh"
    with app.app_context():
        with get_connection() as db:
            unchanged_price_timestamp = db.execute(
                "SELECT price_updated_at FROM listings WHERE id=?", (listing,)
            ).fetchone()["price_updated_at"]
    assert unchanged_price_timestamp == original_price_updated_at

    # Suspended stores must disappear from both public comparison and summaries.
    with app.app_context():
        with get_connection() as db:
            db.execute("UPDATE stores SET moderation_status='suspended' WHERE id=?", (store,))
    hidden = client.get(f"/api/catalog/products/{product}/offers").get_json()
    assert hidden["count"] == 0
    app.extensions["kidareh_db"].dispose()


def test_catalog_match_rejects_non_owner_and_invalid_location(tmp_path, monkeypatch):
    app = _postgres_app(tmp_path, monkeypatch)
    from kidareh.core import get_connection

    with app.app_context():
        with get_connection() as db:
            owner = db.execute(
                """INSERT INTO users(name,phone,password_hash,role,phone_verified_at)
                   VALUES(?,?,?,?,?) RETURNING id""",
                ("مالک", "09121110002", "test-hash", "seller", VERIFIED_AT),
            ).fetchone()["id"]
            other = db.execute(
                """INSERT INTO users(name,phone,password_hash,role,phone_verified_at)
                   VALUES(?,?,?,?,?) RETURNING id""",
                ("کاربر دیگر", "09121110003", "test-hash", "seller", VERIFIED_AT),
            ).fetchone()["id"]
            store = db.execute(
                "INSERT INTO stores(owner_id,name,city) VALUES(?,?,?) RETURNING id",
                (owner, "فروشگاه مالک", "تهران"),
            ).fetchone()["id"]
            listing = db.execute(
                "INSERT INTO listings(title,category,city,price,owner_id,store_id) VALUES(?,?,?,?,?,?) RETURNING id",
                ("کالای مالک", "home", "تهران", 1000, owner, store),
            ).fetchone()["id"]
            product = db.execute(
                "INSERT INTO catalog_products(canonical_name,normalized_name,category) VALUES(?,?,?) RETURNING id",
                ("محصول استاندارد", "محصول استاندارد", "home"),
            ).fetchone()["id"]

    client = app.test_client()
    assert client.get("/compare").status_code == 200
    assert client.get("/admin/catalog").status_code in {302, 303}
    _login(client, other)
    denied = client.post(f"/api/catalog/listings/{listing}/match", json={"product_id": product})
    assert denied.status_code == 403
    invalid = client.get(f"/api/catalog/products/{product}/offers?lat=500&lon=20")
    assert invalid.status_code == 400
    app.extensions["kidareh_db"].dispose()
