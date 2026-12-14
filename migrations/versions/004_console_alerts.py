"""Persist alert policy, per-robot timers and first acknowledgement."""

import sqlalchemy as sa
from alembic import op

revision = "004"
down_revision = "003"


def upgrade():
    op.add_column("events", sa.Column("acknowledged_by", sa.String(64)))
    op.add_column("events", sa.Column("acknowledged_at", sa.DateTime(timezone=True)))
    op.create_index("ix_events_recent", "events", ["captured_at", "event_id"])
    op.create_table(
        "alert_rules",
        sa.Column("rule_id", sa.String(64), primary_key=True),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("runtime", sa.JSON(), nullable=False),
    )


def downgrade():
    op.drop_table("alert_rules")
    op.drop_index("ix_events_recent", table_name="events")
    op.drop_column("events", "acknowledged_at")
    op.drop_column("events", "acknowledged_by")
