"""Add delivery capacity, signed quote context and isolated request lifecycle."""
from alembic import op
from sqlalchemy import text

revision = "0004_delivery_checkout"
down_revision = "0003_location_preferences"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE delivery_slots (
        id TEXT PRIMARY KEY, company_id TEXT NOT NULL, zone_id TEXT NOT NULL,
        starts_at TIMESTAMPTZ NOT NULL, ends_at TIMESTAMPTZ NOT NULL,
        capacity INTEGER NOT NULL, reserved INTEGER DEFAULT 0 NOT NULL,
        open BOOLEAN NOT NULL, revision INTEGER NOT NULL,
        FOREIGN KEY (zone_id, company_id) REFERENCES delivery_zones (id, company_id) ON DELETE RESTRICT,
        CONSTRAINT delivery_slot_bounds CHECK
            (ends_at > starts_at AND reserved >= 0 AND reserved <= capacity AND revision > 0),
        CONSTRAINT delivery_slot_window UNIQUE (company_id, zone_id, starts_at, ends_at)
    )""")
    op.execute("""CREATE TABLE delivery_quote_context (
        quote_id TEXT PRIMARY KEY REFERENCES "Quote" (id), slot_id TEXT NOT NULL REFERENCES delivery_slots (id),
        context JSONB NOT NULL
    )""")
    op.execute("""CREATE TABLE delivery_holds (
        order_id TEXT PRIMARY KEY REFERENCES "OrderIntent" (id),
        slot_id TEXT NOT NULL REFERENCES delivery_slots (id), expires_at TIMESTAMPTZ NOT NULL,
        state TEXT NOT NULL, CONSTRAINT delivery_hold_state CHECK (state IN ('held','cancelled','expired'))
    )""")
    op.execute("CREATE INDEX delivery_hold_expiry ON delivery_holds (state, expires_at)")
    op.execute("""CREATE TABLE delivery_request_outbox (
        order_id TEXT REFERENCES delivery_holds (order_id), event_type TEXT,
        created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP NOT NULL,
        PRIMARY KEY (order_id, event_type)
    )""")


def downgrade():
    db = op.get_bind()
    tables = ("delivery_request_outbox", "delivery_holds", "delivery_quote_context", "delivery_slots")
    if any(db.scalar(text(f"SELECT EXISTS (SELECT 1 FROM {table})")) for table in tables):
        raise RuntimeError("Location data exists; release or reconcile holds and retain delivery records")
    for table in tables:
        op.drop_table(table)
