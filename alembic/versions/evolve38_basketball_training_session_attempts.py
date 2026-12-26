"""Link basketball drill execution results in sport_attempts to training_sessions."""

from alembic import op
import sqlalchemy as sa


revision = "evolve38bballsessionattempts"
down_revision = "evolve37basketballsourcetotals"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sport_attempts", sa.Column("session_id", sa.String(), nullable=True))
    op.add_column("sport_attempts", sa.Column("drill_id", sa.String(), nullable=True))
    op.add_column("sport_attempts", sa.Column("result_type", sa.String(length=30), nullable=True))
    op.add_column("sport_attempts", sa.Column("time_seconds", sa.Float(), nullable=True))
    op.add_column("sport_attempts", sa.Column("distance_meters", sa.Float(), nullable=True))
    op.add_column("sport_attempts", sa.Column("duration_seconds", sa.Integer(), nullable=True))
    op.add_column("sport_attempts", sa.Column("rpe", sa.Integer(), nullable=True))
    op.create_index("ix_sport_attempts_session_id", "sport_attempts", ["session_id"], unique=False)
    op.create_index("ix_sport_attempts_drill_id", "sport_attempts", ["drill_id"], unique=False)
    # session_id is newly added above as nullable=True, so all existing rows are NULL.
    with op.batch_alter_table("sport_attempts") as batch_op:
        batch_op.create_foreign_key(
            "fk_sport_attempts_session_id",
            "training_sessions",
            ["session_id"],
            ["id"],
        )


def downgrade() -> None:
    with op.batch_alter_table("sport_attempts") as batch_op:
        batch_op.drop_constraint("fk_sport_attempts_session_id", type_="foreignkey")
    op.drop_index("ix_sport_attempts_drill_id", table_name="sport_attempts")
    op.drop_index("ix_sport_attempts_session_id", table_name="sport_attempts")
    op.drop_column("sport_attempts", "rpe")
    op.drop_column("sport_attempts", "duration_seconds")
    op.drop_column("sport_attempts", "distance_meters")
    op.drop_column("sport_attempts", "time_seconds")
    op.drop_column("sport_attempts", "result_type")
    op.drop_column("sport_attempts", "drill_id")
    op.drop_column("sport_attempts", "session_id")
