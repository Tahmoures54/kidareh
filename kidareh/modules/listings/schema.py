"""SQLite feature-owned schema for independent inventory freshness."""
def ensure_stock_freshness_schema() -> None:
    """Add/backfill the stock timestamp on SQLite deployments idempotently."""
    from ...core import get_connection

    with get_connection() as connection:
        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(listings)").fetchall()
        }
        if "stock_updated_at" not in columns:
            connection.execute(
                "ALTER TABLE listings ADD COLUMN stock_updated_at TEXT NOT NULL DEFAULT ''"
            )
        connection.execute(
            """UPDATE listings
               SET stock_updated_at = COALESCE(
                   NULLIF(stock_updated_at, ''),
                   NULLIF(price_updated_at, ''),
                   CURRENT_TIMESTAMP
               )
               WHERE stock_updated_at = ''"""
        )
        connection.execute(
            """CREATE INDEX IF NOT EXISTS idx_listings_stock_freshness
               ON listings(availability_status, stock_updated_at)"""
        )
