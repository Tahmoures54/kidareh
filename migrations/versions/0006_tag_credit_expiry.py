"""Add expiry to purchased listing-tag credit lots.

Revision ID: 0006_tag_credit_expiry
Revises: 0005_seller_business_center
"""
from alembic import op
import sqlalchemy as sa

revision = "0006_tag_credit_expiry"
down_revision = "0005_seller_business_center"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        raise RuntimeError("Kidareh seller monetization migration requires PostgreSQL.")

    inspector = sa.inspect(bind)
    if not inspector.has_table("tag_credit_lots"):
        # Monetization tables are lazily initialized by the application.
        # ensure_tables() creates expires_at when the table is first provisioned.
        return

    columns = {column["name"] for column in inspector.get_columns("tag_credit_lots")}
    if "expires_at" not in columns:
        op.add_column(
            "tag_credit_lots",
            sa.Column("expires_at", sa.Text(), server_default=sa.text("''"), nullable=False),
        )

    op.execute(
        """UPDATE tag_credit_lots
           SET expires_at = to_char(
               (created_at::timestamptz + interval '30 days') AT TIME ZONE 'UTC',
               'YYYY-MM-DD"T"HH24:MI:SS.MS"+00:00"'
           )
           WHERE expires_at = '' OR expires_at IS NULL"""
    )
    op.create_index(
        "idx_tag_credit_lots_available",
        "tag_credit_lots",
        ["user_id", "store_id", "package_id", "expires_at"],
        if_not_exists=True,
    )


def downgrade() -> None:
    raise RuntimeError(
        "Downgrade would remove expiry protection from purchased credits. "
        "Restore a verified database backup instead."
    )
