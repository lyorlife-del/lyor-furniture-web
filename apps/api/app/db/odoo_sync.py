"""Durable discovery, delivery and staging state for the Odoo projection."""

from sqlalchemy import Boolean, CheckConstraint, Column, ForeignKeyConstraint, Index, Integer, LargeBinary, MetaData, Table, Text
from sqlalchemy.dialects.postgresql import TIMESTAMP

metadata = MetaData(naming_convention={"pk": "%(table_name)s_pkey"})
timestamp = TIMESTAMP(timezone=True)

scans = Table(
    "odoo_sync_scans", metadata,
    Column("source", Text, primary_key=True),
    Column("lease", Text), Column("lease_until", timestamp),
)
checkpoints = Table(
    "odoo_sync_checkpoints", metadata,
    Column("source", Text, primary_key=True), Column("stream", Text, primary_key=True),
    Column("completed_at", timestamp), Column("window_end", timestamp),
    Column("cursor_at", timestamp), Column("cursor_id", Integer),
)
observations = Table(
    "odoo_sync_observations", metadata,
    Column("source", Text, primary_key=True), Column("stream", Text, primary_key=True),
    Column("record_id", Integer, primary_key=True),
    Column("written_at", timestamp, nullable=False), Column("fingerprint", Text, nullable=False),
)
work = Table(
    "odoo_sync_work", metadata,
    Column("source", Text, primary_key=True), Column("template_id", Integer, primary_key=True),
    Column("generation", Text, nullable=False), Column("status", Text, nullable=False),
    Column("attempt", Integer, nullable=False), Column("delivery", Text, nullable=False),
    Column("due_at", timestamp, nullable=False), Column("dispatch_after", timestamp, nullable=False),
    Column("lease", Text), Column("lease_until", timestamp),
    Column("error_code", Text), Column("error_at", timestamp),
    Column("audit", Boolean, nullable=False), Column("updated_at", timestamp, nullable=False),
    CheckConstraint("status IN ('pending','running','complete','failed') AND attempt BETWEEN 0 AND 6", name="odoo_work_state"),
)
Index("odoo_sync_dispatch", work.c.source, work.c.status, work.c.dispatch_after)
links = Table(
    "odoo_sync_links", metadata,
    Column("source", Text, primary_key=True), Column("stream", Text, primary_key=True),
    Column("record_id", Integer, primary_key=True), Column("template_id", Integer, primary_key=True),
)
Index("odoo_sync_links_by_template", links.c.source, links.c.template_id)
staged_images = Table(
    "odoo_sync_staged_images", metadata,
    Column("source", Text, primary_key=True), Column("template_id", Integer, primary_key=True),
    Column("lease", Text, primary_key=True), Column("digest", Text, primary_key=True),
    Column("content_type", Text, nullable=False), Column("content", LargeBinary, nullable=False),
    Column("expires_at", timestamp, nullable=False),
    ForeignKeyConstraint(["source", "template_id"], [work.c.source, work.c.template_id], ondelete="CASCADE"),
)
Index("odoo_sync_staged_expiry", staged_images.c.expires_at)
