"""Persist consented local expansion interest and withdrawal."""
from alembic import op
from sqlalchemy import text

revision = "0005_expansion_interest"
down_revision = "0004_delivery_checkout"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE expansion_interests (
        id TEXT PRIMARY KEY, company_id TEXT NOT NULL, pincode TEXT NOT NULL, contact_key TEXT NOT NULL,
        email TEXT, owner_id TEXT, token_hash TEXT NOT NULL, request_key TEXT NOT NULL,
        channel TEXT NOT NULL, consent_version TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL,
        withdrawn_at TIMESTAMPTZ,
        CONSTRAINT interest_token_key UNIQUE (company_id, token_hash),
        CONSTRAINT interest_owner_request_key UNIQUE NULLS NOT DISTINCT (company_id, owner_id, request_key),
        CONSTRAINT interest_format CHECK (pincode ~ '^[1-9][0-9]{5}$' AND channel = 'email'),
        CONSTRAINT interest_withdrawal_state CHECK ((withdrawn_at IS NULL) = (email IS NOT NULL))
    )""")
    op.execute("""CREATE UNIQUE INDEX interest_active_contact
        ON expansion_interests (company_id, pincode, contact_key) WHERE withdrawn_at IS NULL""")


def downgrade():
    if op.get_bind().scalar(text("SELECT EXISTS (SELECT 1 FROM expansion_interests)")):
        raise RuntimeError("Location data exists; retain consent and withdrawal records")
    op.drop_table("expansion_interests")
