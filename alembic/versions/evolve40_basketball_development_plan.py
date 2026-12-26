"""Add user-owned basketball development plans table."""

from alembic import op
import sqlalchemy as sa


revision = "evolve40basketballdevplan"
down_revision = "evolve39sportattemptmetricsjson"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "basketball_development_plans",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("horizon_weeks", sa.Integer(), nullable=False),
        sa.Column("current_week", sa.Integer(), nullable=False),
        sa.Column("primary_goal", sa.String(length=240), nullable=False),
        sa.Column("plan_json", sa.Text(), nullable=False),
        sa.Column("pending_adaptation_json", sa.Text(), nullable=True),
        sa.Column("adaptation_history_json", sa.Text(), nullable=False),
        sa.Column("source_fingerprint", sa.String(length=64), nullable=True),
        sa.Column("last_reviewed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_basketball_development_plans_user_id",
        "basketball_development_plans",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        "ix_basketball_development_plans_status",
        "basketball_development_plans",
        ["status"],
        unique=False,
    )
    op.create_index(
        "ix_basketball_development_plans_created_at",
        "basketball_development_plans",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        "ix_basketball_dev_plans_user_status",
        "basketball_development_plans",
        ["user_id", "status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_basketball_dev_plans_user_status", table_name="basketball_development_plans")
    op.drop_index("ix_basketball_development_plans_created_at", table_name="basketball_development_plans")
    op.drop_index("ix_basketball_development_plans_status", table_name="basketball_development_plans")
    op.drop_index("ix_basketball_development_plans_user_id", table_name="basketball_development_plans")
    op.drop_table("basketball_development_plans")
