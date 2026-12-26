"""Add metrics_json column to sport_attempts for structured drill-specific metrics."""

from alembic import op
import sqlalchemy as sa


revision = "evolve39sportattemptmetricsjson"
down_revision = "evolve38basketballsessionattempts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sport_attempts", sa.Column("metrics_json", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("sport_attempts", "metrics_json")
