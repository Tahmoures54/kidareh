"""PostgreSQL regression tests for the listings route fixes in this PR.

These tests guard against two regressions:

1. ``NameError`` when combining a full-text search query with a nearby
   filter (``q`` + ``lat``/``lon``/``radius_km``) on PostgreSQL. Before the
   fix, the PostgreSQL FTS+nearby branch referenced ``delta_lat``,
   ``delta_lon`` and ``cos_lat`` — variables that were only defined inside
   the SQLite ``elif`` branch — causing HTTP 500 on the production path.

2. Phone-number harvesting via unbounded ``GET /api/listings/<id>``. Listing
   detail returns the seller's phone (``include_contact=True``) with no
   authentication. The fix adds a 120/hour rate limit so an anonymous
   client cannot enumerate IDs and collect every phone on the platform.

These tests run only when ``KIDAREH_TEST_POSTGRES_URL`` is set (CI). The
SQLite test suite cannot catch regression #1 because the bug is specific to
the PostgreSQL code branch.
"""
import hashlib
import os
import time

import pytest


def _create_postgres_app(tmp_path, monkeypatch, secret_key):
    """Create a Flask app backed by the disposable CI PostgreSQL database."""
    url = os.environ.get("KIDAREH_TEST_POSTGRES_URL")
    if not url:
        pytest.skip("KIDAREH_TEST_POSTGRES_URL is not configured")

    monkeypatch.setenv("DATABASE_BACKEND", "postgresql")
    monkeypatch.setenv("DATABASE_URL", url)

    from kidareh import create_app

    app = create_app({
        "TESTING": True,
        "SECRET_KEY": secret_key,
        "DATABASE_BACKEND": "postgresql",
        "DATABASE_URL": url,
        "DATABASE_PATH": str(tmp_path / "unused.sqlite3"),
        "UPLOAD_FOLDER": str(tmp_path / "uploads"),
        "REDIS_URL": "",
    })
    return app


def test_postgres_fts_nearby_search_does_not_raise_nameerror(tmp_path, monkeypatch):
    """FTS + nearby filter on PostgreSQL must return 200, not NameError → 500.

    Before the fix, the PostgreSQL FTS+nearby branch in ``listings()``
    referenced ``delta_lat``, ``delta_lon`` and ``cos_lat`` — variables that
    were only defined inside the SQLite ``elif`` branch. On PostgreSQL this
    raised ``NameError`` and returned HTTP 500 for the exact query pattern a
    buyer uses most: a text search combined with a nearby filter.

    This test exercises that combination against a real PostgreSQL database
    to ensure the regression cannot return silently.
    """
    app = _create_postgres_app(
        tmp_path, monkeypatch, "postgres-fts-nearby-regression-only"
    )
    from kidareh.core import initialize_database
    from kidareh.infrastructure.database.session import get_database

    with app.app_context():
        initialize_database()

    listing_title = "میز چوبی نزدیک بازار"
    tehran_lat, tehran_lon = 35.6892, 51.3890

    with app.app_context():
        with get_database().engine.begin() as connection:
            connection.exec_driver_sql(
                """INSERT INTO listings (title, category, city, description, latitude, longitude)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (listing_title, "home", "تهران",
                 "تست regression جست‌وجوی نزدیک روی PostgreSQL",
                 tehran_lat, tehran_lon),
            )

    client = app.test_client()
    # The exact query pattern that triggered NameError before the fix:
    # a text query combined with lat/lon/radius_km on PostgreSQL.
    response = client.get("/api/listings", query_string={
        "q": listing_title,
        "lat": tehran_lat,
        "lon": tehran_lon,
        "radius_km": 25,
    })
    assert response.status_code == 200, response.get_json()
    payload = response.get_json()
    assert payload["nearby"] is True
    assert payload["radius_km"] == 25.0
    assert len(payload["items"]) >= 1
    match = payload["items"][0]
    assert match["title"] == listing_title
    assert match["distance_km"] is not None
    assert match["distance_km"] <= 25.0

    app.extensions["kidareh_db"].dispose()


def test_postgres_listing_detail_rate_limit_blocks_enumeration(tmp_path, monkeypatch):
    """Listing detail exposes the seller phone; a read budget prevents harvest.

    ``GET /api/listings/<id>`` returns the seller's phone number
    (``include_contact=True``) with no authentication requirement. Without a
    rate limit an anonymous client can enumerate IDs and collect every phone
    on the platform. This test verifies the 120/hour budget blocks the
    121st request with HTTP 429.
    """
    app = _create_postgres_app(
        tmp_path, monkeypatch, "postgres-listing-detail-ratelimit-only"
    )
    from kidareh.core import initialize_database
    from kidareh.infrastructure.database.session import get_database

    with app.app_context():
        initialize_database()

    with app.app_context():
        with get_database().engine.begin() as connection:
            inserted = connection.exec_driver_sql(
                """INSERT INTO listings (title, category, city, description, seller_phone)
                   VALUES (%s, %s, %s, %s, %s) RETURNING id""",
                ("کالای آزمایشی rate limit", "home", "تهران",
                 "تست حد سقف بازدید", "09120000000"),
            ).fetchone()
            listing_id = inserted[0]

    # Use a documentation-range IP (RFC 5737 TEST-NET-3) so this test never
    # collides with other rate-limit tests that share the kidareh_test DB.
    test_ip = "203.0.113.42"
    identity_key = f"listing_detail:ip:{test_ip}"
    key_hash = hashlib.sha256(identity_key.encode("utf-8")).hexdigest()

    # Pre-consume 119 of the 120/hour budget so exactly one request remains.
    # This avoids making 120 HTTP requests in the test while still exercising
    # the full route → rate_limits.enforce → shared table → 429 path.
    now = time.time()
    with app.app_context():
        with get_database().engine.begin() as connection:
            connection.exec_driver_sql(
                """INSERT INTO rate_limits (scope, key_hash, last_request_at, window_started_at, request_count)
                   VALUES (%s, %s, %s, %s, 119)
                   ON CONFLICT (scope, key_hash) DO UPDATE SET
                       last_request_at = EXCLUDED.last_request_at,
                       window_started_at = EXCLUDED.window_started_at,
                       request_count = EXCLUDED.request_count""",
                ("listing_detail", key_hash, now, now),
            )

    client = app.test_client()
    environ_base = {"REMOTE_ADDR": test_ip}

    # 119 consumed → 1 remaining → this request succeeds (the 120th).
    response = client.get(f"/api/listings/{listing_id}", environ_base=environ_base)
    assert response.status_code == 200, response.get_json()
    assert response.get_json()["item"]["seller_phone"] == "09120000000"

    # Budget exhausted → the next request must be blocked with 429.
    blocked = client.get(f"/api/listings/{listing_id}", environ_base=environ_base)
    assert blocked.status_code == 429
    assert blocked.get_json()["error"] == "listing_detail"
    assert "retry_after" in blocked.get_json()

    app.extensions["kidareh_db"].dispose()
