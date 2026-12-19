"""Record Odoo event versions and product-specific availability consent."""
from alembic import op
from sqlalchemy import text

revision = "0006_odoo_catalogue"
down_revision = "0005_expansion_interest"
branch_labels = None
depends_on = None


def upgrade():
    op.execute('''CREATE TABLE odoo_catalogue_versions (
        product_id TEXT PRIMARY KEY REFERENCES "Product" (id),
        written_at TIMESTAMPTZ NOT NULL, payload JSONB NOT NULL)''')
    op.execute('''CREATE TABLE product_availability_interests (
        product_id TEXT REFERENCES "Product" (id), email TEXT, created_at TIMESTAMPTZ NOT NULL,
        PRIMARY KEY (product_id, email))''')


def downgrade():
    db = op.get_bind()
    tables = ("product_availability_interests", "odoo_catalogue_versions")
    if any(db.scalar(text(f"SELECT EXISTS (SELECT 1 FROM {table})")) for table in tables):
        raise RuntimeError("Location data exists; retain Odoo event versions and consent records")
    for table in tables:
        op.drop_table(table)
