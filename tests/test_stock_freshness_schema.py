"""SQLite coverage for the independently tracked seller inventory timestamp."""
from test_search_pagination import app_module, setup_test_database


def test_stock_freshness_column_is_created_and_backfilled_for_sqlite(monkeypatch, tmp_path):
    client, owner_id = setup_test_database(monkeypatch, tmp_path, filename="stock-freshness-schema.sqlite3")
    with app_module.get_connection() as connection:
            columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(listings)").fetchall()
            }
            assert "stock_updated_at" in columns
            row = connection.execute(
                """SELECT price_updated_at, stock_updated_at
                   FROM listings ORDER BY id LIMIT 1"""
            ).fetchone()
                    if row is not None and row["price_updated_at"]:
                assert row["stock_updated_at"] == row["price_updated_at"]
            index = connection.execute(
                "SELECT name FROM sqlite_master WHERE type='index' AND name=?",
                ("idx_listings_stock_freshness",),
            ).fetchone()
            assert index is not None
