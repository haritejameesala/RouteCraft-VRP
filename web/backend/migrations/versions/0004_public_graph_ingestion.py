"""Allow public graph-ingestion jobs with scoped access capabilities."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0004_public_graph_ingestion"
down_revision = "0003_public_optimization_jobs"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column(
        "ingestion_jobs",
        "user_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=True,
    )
    op.add_column(
        "ingestion_jobs",
        sa.Column("public_access_token_hash", sa.String(length=64), nullable=True),
    )
    op.create_index(
        "uq_ingestion_jobs_public_access_token_hash",
        "ingestion_jobs",
        ["public_access_token_hash"],
        unique=True,
        postgresql_where=sa.text("public_access_token_hash IS NOT NULL"),
    )


def downgrade():
    op.drop_index(
        "uq_ingestion_jobs_public_access_token_hash",
        table_name="ingestion_jobs",
    )
    op.drop_column("ingestion_jobs", "public_access_token_hash")
    op.alter_column(
        "ingestion_jobs",
        "user_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=False,
    )
