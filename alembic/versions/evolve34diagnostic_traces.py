"""EVOLVE Training Intelligence Lab — tabele diagnostyczne trace.

Tworzy tabele:
- diagnostic_traces — główny rekord trace (generation/adaptation/decision)
- diagnostic_trace_events — zdarzenia wewnątrz trace
- diagnostic_trace_input_snapshots — zamrożone dane wejściowe do reprodukowalności

Revision ID: evolve34diagnostic_traces
Revises: evolve33userexperience
"""

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "evolve34diagnostic_traces"
down_revision = "evolve33userexperience"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "diagnostic_traces",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("run_id", sa.String(), nullable=True),
        sa.Column("trace_type", sa.String(), nullable=False),
        sa.Column("trace_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_diagnostic_traces_user_created",
        "diagnostic_traces",
        ["user_id", "created_at"],
    )
    op.create_index(
        "ix_diagnostic_traces_user_run",
        "diagnostic_traces",
        ["user_id", "run_id"],
    )
    op.create_index(
        "ix_diagnostic_traces_type_created",
        "diagnostic_traces",
        ["trace_type", "created_at"],
    )

    op.create_table(
        "diagnostic_trace_events",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("trace_id", sa.String(), nullable=False),
        sa.Column("stage", sa.String(), nullable=False),
        sa.Column("timestamp", sa.DateTime(), nullable=False),
        sa.Column("event_json", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["trace_id"], ["diagnostic_traces.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_diagnostic_trace_events_trace_stage",
        "diagnostic_trace_events",
        ["trace_id", "stage"],
    )
    op.create_index(
        "ix_diagnostic_trace_events_trace_timestamp",
        "diagnostic_trace_events",
        ["trace_id", "timestamp"],
    )

    op.create_table(
        "diagnostic_trace_input_snapshots",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("trace_id", sa.String(), nullable=False),
        sa.Column("profile_fingerprint", sa.String(), nullable=True),
        sa.Column("assessment_fingerprint", sa.String(), nullable=True),
        sa.Column("progress_fingerprint", sa.String(), nullable=True),
        sa.Column("snapshot_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["trace_id"], ["diagnostic_traces.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_diagnostic_trace_snapshots_trace",
        "diagnostic_trace_input_snapshots",
        ["trace_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_diagnostic_trace_snapshots_trace",
        table_name="diagnostic_trace_input_snapshots",
    )
    op.drop_table("diagnostic_trace_input_snapshots")
    op.drop_index(
        "ix_diagnostic_trace_events_trace_timestamp",
        table_name="diagnostic_trace_events",
    )
    op.drop_index(
        "ix_diagnostic_trace_events_trace_stage",
        table_name="diagnostic_trace_events",
    )
    op.drop_table("diagnostic_trace_events")
    op.drop_index(
        "ix_diagnostic_traces_type_created",
        table_name="diagnostic_traces",
    )
    op.drop_index(
        "ix_diagnostic_traces_user_run",
        table_name="diagnostic_traces",
    )
    op.drop_index(
        "ix_diagnostic_traces_user_created",
        table_name="diagnostic_traces",
    )
    op.drop_table("diagnostic_traces")
