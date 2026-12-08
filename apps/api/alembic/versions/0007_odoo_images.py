"""Store catalogue images with their marketplace product."""
from alembic import op
from sqlalchemy import Column, ForeignKey, LargeBinary, Text, text

revision = "0007_odoo_images"
down_revision = "0006_odoo_catalogue"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "odoo_catalogue_images",
        Column("product_id", Text, ForeignKey("Product.id"), primary_key=True),
        Column("digest", Text, primary_key=True),
        Column("content_type", Text, nullable=False),
        Column("content", LargeBinary, nullable=False),
    )


def downgrade():
    if op.get_bind().scalar(text("SELECT EXISTS (SELECT 1 FROM odoo_catalogue_images)")):
        raise RuntimeError("Retain imported Odoo catalogue images before downgrading")
    op.drop_table("odoo_catalogue_images")
