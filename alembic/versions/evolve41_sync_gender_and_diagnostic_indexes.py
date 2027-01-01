"""Sync users.gender nullability and diagnostic trace indexes with SQLModel metadata.

Revision ID: evolve41syncmodels
Revises: evolve40basketballdevplan
Create Date: 2027-01-01 23:18:00.000000
"""

from alembic import op
import sqlalchemy as sa

revision = "evolve41syncmodels"
down_revision = "evolve40basketballdevplan"
branch_labels = None
depends_on = None


_DIAGNOSTIC_INDEXES = [
    ("ix_diagnostic_traces_user_id", "diagnostic_traces", ["user_id"]),
    ("ix_diagnostic_traces_run_id", "diagnostic_traces", ["run_id"]),
    ("ix_diagnostic_traces_trace_type", "diagnostic_traces", ["trace_type"]),
    ("ix_diagnostic_traces_created_at", "diagnostic_traces", ["created_at"]),
    ("ix_diagnostic_trace_events_trace_id", "diagnostic_trace_events", ["trace_id"]),
    ("ix_diagnostic_trace_events_stage", "diagnostic_trace_events", ["stage"]),
    ("ix_diagnostic_trace_events_timestamp", "diagnostic_trace_events", ["timestamp"]),
    ("ix_diagnostic_trace_input_snapshots_trace_id", "diagnostic_trace_input_snapshots", ["trace_id"]),
    ("ix_diagnostic_trace_input_snapshots_created_at", "diagnostic_trace_input_snapshots", ["created_at"]),
]


def upgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.alter_column(
            "gender",
            existing_type=sa.String(),
            nullable=True,
        )

    for index_name, table_name, columns in _DIAGNOSTIC_INDEXES:
        op.create_index(index_name, table_name, columns, unique=False, if_not_exists=True)


def downgrade() -> None:
    for index_name, table_name, _ in reversed(_DIAGNOSTIC_INDEXES):
        op.drop_index(index_name, table_name=table_name, if_exists=True)

    with op.batch_alter_table("users") as batch_op:
        batch_op.alter_column(
            "gender",
            existing_type=sa.String(),
            nullable=False,
        )
