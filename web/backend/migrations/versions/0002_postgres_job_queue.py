"""Add PostgreSQL queue and lease state."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0002_postgres_job_queue"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table(
        "queue_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("job_type", sa.String(24), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="queued"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("locked_by", sa.String(128)),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("job_type IN ('optimize', 'ingest')", name="ck_queue_jobs_type"),
        sa.CheckConstraint("status IN ('queued', 'processing', 'completed', 'failed')", name="ck_queue_jobs_status"),
        sa.CheckConstraint("attempts >= 0 AND max_attempts >= 1", name="ck_queue_jobs_attempts"),
    )
    op.create_index("ix_queue_jobs_claim", "queue_jobs", ["job_type", "status", "available_at", "created_at"])
    op.create_index("ix_queue_jobs_job_id", "queue_jobs", ["job_type", "job_id"])

def downgrade():
    op.drop_index("ix_queue_jobs_job_id", table_name="queue_jobs")
    op.drop_index("ix_queue_jobs_claim", table_name="queue_jobs")
    op.drop_table("queue_jobs")
