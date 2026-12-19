"""Add append-only basketball reach measurements."""

from alembic import op
import sqlalchemy as sa

revision = "evolve35basketballmeasurements"
down_revision = "evolve34diagnostic_traces"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "basketball_measurements",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("test_run_id", sa.String(), nullable=False),
        sa.Column("measurement_type", sa.String(), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("unit", sa.String(length=10), nullable=False),
        sa.Column("measured_on", sa.Date(), nullable=False),
        sa.Column("source", sa.String(length=30), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("client_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "client_id", name="uq_basketball_measurements_user_client"),
    )
    op.create_index("ix_basketball_measurements_user_id", "basketball_measurements", ["user_id"])
    op.create_index("ix_basketball_measurements_test_run_id", "basketball_measurements", ["test_run_id"])
    op.create_index("ix_basketball_measurements_measurement_type", "basketball_measurements", ["measurement_type"])
    op.create_index("ix_basketball_measurements_measured_on", "basketball_measurements", ["measured_on"])
    op.create_index("ix_basketball_measurements_client_id", "basketball_measurements", ["client_id"])
    op.create_index("ix_basketball_measurements_created_at", "basketball_measurements", ["created_at"])
    op.create_index("ix_basketball_measurements_user_date", "basketball_measurements", ["user_id", "measured_on"])
    op.create_index("ix_basketball_measurements_user_run", "basketball_measurements", ["user_id", "test_run_id"])


def downgrade() -> None:
    op.drop_index("ix_basketball_measurements_user_run", table_name="basketball_measurements")
    op.drop_index("ix_basketball_measurements_user_date", table_name="basketball_measurements")
    op.drop_index("ix_basketball_measurements_created_at", table_name="basketball_measurements")
    op.drop_index("ix_basketball_measurements_client_id", table_name="basketball_measurements")
    op.drop_index("ix_basketball_measurements_measured_on", table_name="basketball_measurements")
    op.drop_index("ix_basketball_measurements_measurement_type", table_name="basketball_measurements")
    op.drop_index("ix_basketball_measurements_test_run_id", table_name="basketball_measurements")
    op.drop_index("ix_basketball_measurements_user_id", table_name="basketball_measurements")
    op.drop_table("basketball_measurements")
