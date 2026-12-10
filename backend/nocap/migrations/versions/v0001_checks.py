"""The checks table: history and job queue in one."""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    moment = sa.DateTime(timezone=True)
    op.create_table(
        "checks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("session_hash", sa.String(64), nullable=False),
        sa.Column("created_at", moment, nullable=False),
        sa.Column("updated_at", moment, nullable=False),
        sa.Column("delete_after", moment, nullable=False),
        sa.Column("file_name", sa.String(255), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("step_read", sa.String(8), nullable=False),
        sa.Column("step_validate", sa.String(8), nullable=False),
        sa.Column("step_explain", sa.String(8), nullable=False),
        sa.Column("error_code", sa.String(32), nullable=True),
        sa.Column("outcome", sa.String(32), nullable=True),
        sa.Column("error_count", sa.Integer(), nullable=True),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("invoice_key", sa.JSON(), nullable=True),
        sa.Column("claimed_at", moment, nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
    )
    op.create_index("ix_checks_session_newest", "checks", ["session_hash", "created_at", "id"])
    op.create_index("ix_checks_queue", "checks", ["status", "created_at"])
    op.create_index("ix_checks_delete_after", "checks", ["delete_after"])


def downgrade() -> None:
    op.drop_table("checks")
