"""Persist source DALK totals independently from player sums."""

from alembic import op
import sqlalchemy as sa


revision = "evolve37basketballsourcetotals"
down_revision = "evolve36basketballgames"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "basketball_games",
        sa.Column("source_totals_json", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("basketball_games", "source_totals_json")
