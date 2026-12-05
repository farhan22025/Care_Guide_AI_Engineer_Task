"""add renewable, token-fenced job leases"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    op.add_column("jobs", sa.Column("heartbeat_at", sa.DateTime(timezone=True)))
    op.add_column("jobs", sa.Column("lease_token", postgresql.UUID(as_uuid=True)))
    op.execute(
        "CREATE UNIQUE INDEX uq_jobs_one_active_per_document "
        "ON jobs (document_id) WHERE status IN ('queued', 'running')"
    )


def downgrade() -> None:
    op.drop_index("uq_jobs_one_active_per_document", table_name="jobs")
    op.drop_column("jobs", "lease_token")
    op.drop_column("jobs", "heartbeat_at")
