"""Add seller stock counts and the private cashbook.

Revision ID: 0005_seller_business_center
Revises: 0004_double_precision
"""
from alembic import op
import sqlalchemy as sa

revision = "0005_seller_business_center"
down_revision = "0004_double_precision"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        raise RuntimeError("Kidareh seller business-center migration requires PostgreSQL.")

    inspector = sa.inspect(bind)
    if not inspector.has_table("listings"):
        raise RuntimeError("Required listings table is missing.")
    listing_columns = {column["name"] for column in inspector.get_columns("listings")}
    if "stock_quantity" not in listing_columns:
        op.add_column("listings", sa.Column("stock_quantity", sa.Integer(), nullable=True))
    if "low_stock_threshold" not in listing_columns:
        op.add_column(
            "listings",
            sa.Column("low_stock_threshold", sa.Integer(), server_default=sa.text("2"), nullable=False),
        )

    if not inspector.has_table("seller_transactions"):
        op.create_table(
            "seller_transactions",
            sa.Column("id", sa.Integer(), sa.Identity(), primary_key=True, nullable=False),
            sa.Column("store_id", sa.Integer(), nullable=False),
            sa.Column("owner_id", sa.Integer(), nullable=False),
            sa.Column("kind", sa.String(length=16), nullable=False),
            sa.Column("amount", sa.BigInteger(), nullable=False),
            sa.Column("note", sa.String(length=120), server_default=sa.text("''"), nullable=False),
            sa.Column("created_at", sa.Text(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
            sa.CheckConstraint("kind IN ('sale', 'expense')", name="ck_seller_transactions_kind"),
            sa.CheckConstraint("amount > 0", name="ck_seller_transactions_amount"),
            sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        )
    op.create_index(
        "idx_seller_transactions_owner_date",
        "seller_transactions",
        ["owner_id", "created_at", "id"],
    )


def downgrade() -> None:
    raise RuntimeError(
        "Downgrade would discard seller inventory and financial records. "
        "Restore a verified database backup instead."
    )
