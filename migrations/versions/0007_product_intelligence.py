"""Add a canonical product catalog and moderated listing matches.

Revision ID: 0007_product_intelligence
Revises: 0006_tag_credit_expiry
"""
from alembic import op
import sqlalchemy as sa

revision = "0007_product_intelligence"
down_revision = "0006_tag_credit_expiry"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        raise RuntimeError("Kidareh product catalog migration requires PostgreSQL.")

    # Price and inventory are separate seller claims and need independent freshness.
    op.add_column(
        "listings",
        sa.Column("stock_updated_at", sa.Text(), server_default=sa.text("''"), nullable=False),
    )
    op.execute(
        """UPDATE listings
           SET stock_updated_at = COALESCE(NULLIF(price_updated_at, ''), CURRENT_TIMESTAMP::text)
           WHERE stock_updated_at = ''"""
    )
    op.create_index(
        "idx_listings_stock_freshness",
        "listings", ["availability_status", "stock_updated_at"],
    )

    op.create_table(
        "catalog_products",
        sa.Column("id", sa.Integer(), sa.Identity(), primary_key=True, nullable=False),
        sa.Column("canonical_name", sa.String(length=180), nullable=False),
        sa.Column("normalized_name", sa.String(length=220), nullable=False),
        sa.Column("brand", sa.String(length=100), server_default=sa.text("''"), nullable=False),
        sa.Column("model", sa.String(length=120), server_default=sa.text("''"), nullable=False),
        sa.Column("variant", sa.String(length=120), server_default=sa.text("''"), nullable=False),
        sa.Column("category", sa.String(length=60), nullable=False),
        sa.Column("description", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("attributes_json", sa.Text(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("status", sa.String(length=16), server_default=sa.text("'active'"), nullable=False),
        sa.Column("created_at", sa.Text(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.Text(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint("status IN ('active', 'inactive')", name="ck_catalog_products_status"),
        sa.UniqueConstraint("normalized_name", name="uq_catalog_products_normalized_name"),
    )
    op.create_index(
        "idx_catalog_products_category_status",
        "catalog_products", ["category", "status", "id"],
    )
    op.create_index(
        "idx_catalog_products_brand_model",
        "catalog_products", ["brand", "model"],
    )

    op.create_table(
        "listing_product_matches",
        sa.Column("id", sa.Integer(), sa.Identity(), primary_key=True, nullable=False),
        sa.Column("listing_id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("confidence", sa.Numeric(5, 4), nullable=True),
        sa.Column("submitted_by", sa.Integer(), nullable=True),
        sa.Column("reviewed_by", sa.Integer(), nullable=True),
        sa.Column("review_note", sa.String(length=500), server_default=sa.text("''"), nullable=False),
        sa.Column("created_at", sa.Text(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.Text(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint("status IN ('pending', 'approved', 'rejected')", name="ck_listing_product_matches_status"),
        sa.CheckConstraint("confidence IS NULL OR (confidence >= 0 AND confidence <= 1)", name="ck_listing_product_matches_confidence"),
        sa.ForeignKeyConstraint(["listing_id"], ["listings.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["catalog_products.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["submitted_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("listing_id", name="uq_listing_product_matches_listing"),
    )
    op.create_index(
        "idx_listing_product_matches_product_status",
        "listing_product_matches", ["product_id", "status", "listing_id"],
    )
    op.create_index(
        "idx_listing_product_matches_status_created",
        "listing_product_matches", ["status", "created_at", "id"],
    )


def downgrade() -> None:
    raise RuntimeError(
        "Downgrade would discard canonical product matches. Restore a verified "
        "database backup instead."
    )
