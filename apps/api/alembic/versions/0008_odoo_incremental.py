"""Add durable Odoo catalogue synchronization state."""

from alembic import op
from sqlalchemy import text

revision = "0008_odoo_incremental"
down_revision = "0007_odoo_images"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE odoo_sync_scans (
        source TEXT PRIMARY KEY, lease TEXT, lease_until TIMESTAMPTZ)""")
    op.execute("""CREATE TABLE odoo_sync_checkpoints (
        source TEXT, stream TEXT, completed_at TIMESTAMPTZ, window_end TIMESTAMPTZ,
        cursor_at TIMESTAMPTZ, cursor_id INTEGER, PRIMARY KEY (source, stream))""")
    op.execute("""CREATE TABLE odoo_sync_observations (
        source TEXT, stream TEXT, record_id INTEGER, written_at TIMESTAMPTZ NOT NULL,
        fingerprint TEXT NOT NULL, PRIMARY KEY (source, stream, record_id))""")
    op.execute("""CREATE TABLE odoo_sync_work (
        source TEXT, template_id INTEGER, generation TEXT NOT NULL, status TEXT NOT NULL,
        attempt INTEGER NOT NULL, delivery TEXT NOT NULL, due_at TIMESTAMPTZ NOT NULL,
        dispatch_after TIMESTAMPTZ NOT NULL, lease TEXT, lease_until TIMESTAMPTZ, error_code TEXT,
        error_at TIMESTAMPTZ, audit BOOLEAN NOT NULL, updated_at TIMESTAMPTZ NOT NULL,
        PRIMARY KEY (source, template_id), CONSTRAINT odoo_work_state CHECK (
            status IN ('pending','running','complete','failed') AND attempt BETWEEN 0 AND 6))""")
    op.create_index("odoo_sync_dispatch", "odoo_sync_work", ["source", "status", "dispatch_after"])
    op.execute("""CREATE TABLE odoo_sync_links (
        source TEXT, stream TEXT, record_id INTEGER, template_id INTEGER,
        PRIMARY KEY (source, stream, record_id, template_id))""")
    op.create_index("odoo_sync_links_by_template", "odoo_sync_links", ["source", "template_id"])
    op.execute("""CREATE TABLE odoo_sync_staged_images (
        source TEXT, template_id INTEGER, lease TEXT, digest TEXT, content_type TEXT NOT NULL,
        content BYTEA NOT NULL, expires_at TIMESTAMPTZ NOT NULL, PRIMARY KEY (source, template_id, lease, digest),
        FOREIGN KEY (source, template_id) REFERENCES odoo_sync_work (source, template_id) ON DELETE CASCADE)""")
    op.create_index("odoo_sync_staged_expiry", "odoo_sync_staged_images", ["expires_at"])


def downgrade():
    db = op.get_bind()
    if db.scalar(text("SELECT EXISTS (SELECT 1 FROM odoo_sync_work WHERE status <> 'complete')")) or db.scalar(
        text("SELECT EXISTS (SELECT 1 FROM odoo_sync_checkpoints)")
    ):
        raise RuntimeError("Retain Odoo checkpoints and outstanding work when rolling back the sync")
    for table in ("odoo_sync_staged_images", "odoo_sync_links", "odoo_sync_work", "odoo_sync_observations",
                  "odoo_sync_checkpoints", "odoo_sync_scans"):
        op.drop_table(table)
