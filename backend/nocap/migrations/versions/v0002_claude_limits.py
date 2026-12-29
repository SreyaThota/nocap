"""The monthly Claude cap and the 24-hour pause after a failed explanation (nocap.spend)."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "claude_spend",
        sa.Column("month", sa.String(7), primary_key=True),
        sa.Column("micro_usd", sa.BigInteger(), nullable=False),
    )
    op.create_table(
        "explain_pauses",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("until", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("explain_pauses")
    op.drop_table("claude_spend")
