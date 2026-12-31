"""Support anonymous optimization jobs with scoped access tokens."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0003_public_optimization_jobs"
down_revision = "0002_postgres_job_queue"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column("optimization_jobs", "user_id", existing_type=postgresql.UUID(as_uuid=True), nullable=True)
    op.add_column(
        "optimization_jobs",
        sa.Column("public_access_token_hash", sa.String(length=64), nullable=True),
    )
    op.create_index(
        "uq_optimization_jobs_public_access_token_hash",
        "optimization_jobs",
        ["public_access_token_hash"],
        unique=True,
        postgresql_where=sa.text("public_access_token_hash IS NOT NULL"),
    )


def downgrade():
    op.drop_index(
        "uq_optimization_jobs_public_access_token_hash",
        table_name="optimization_jobs",
    )
    op.drop_column("optimization_jobs", "public_access_token_hash")
    op.alter_column("optimization_jobs", "user_id", existing_type=postgresql.UUID(as_uuid=True), nullable=False)
