"""Add user-owned basketball games and normalized box scores."""

from alembic import op
import sqlalchemy as sa


revision = "evolve36basketballgames"
down_revision = "evolve35basketballmeasurements"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "basketball_games",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("opponent", sa.String(length=160), nullable=False),
        sa.Column("game_date", sa.DateTime(), nullable=False),
        sa.Column("venue", sa.String(length=160), nullable=True),
        sa.Column("competition", sa.String(length=160), nullable=True),
        sa.Column("team_name", sa.String(length=160), nullable=True),
        sa.Column("category", sa.String(length=120), nullable=True),
        sa.Column("opponent_observations_json", sa.Text(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("own_score", sa.Integer(), nullable=True),
        sa.Column("opponent_score", sa.Integer(), nullable=True),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("client_id", sa.String(), nullable=True),
        sa.Column("source_fingerprint", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "client_id", name="uq_basketball_games_user_client"),
    )
    op.create_index("ix_basketball_games_user_id", "basketball_games", ["user_id"])
    op.create_index("ix_basketball_games_game_date", "basketball_games", ["game_date"])
    op.create_index("ix_basketball_games_status", "basketball_games", ["status"])
    op.create_index("ix_basketball_games_client_id", "basketball_games", ["client_id"])
    op.create_index("ix_basketball_games_created_at", "basketball_games", ["created_at"])
    op.create_index("ix_basketball_games_user_date", "basketball_games", ["user_id", "game_date"])

    op.create_table(
        "basketball_box_scores",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("game_id", sa.String(), nullable=False),
        sa.Column("team_side", sa.String(length=12), nullable=False),
        sa.Column("team_name", sa.String(length=160), nullable=True),
        sa.Column("row_index", sa.Integer(), nullable=False),
        sa.Column("jersey_number", sa.Integer(), nullable=True),
        sa.Column("player_name", sa.String(length=120), nullable=False),
        sa.Column("is_user", sa.Boolean(), nullable=False),
        sa.Column("minutes_seconds", sa.Integer(), nullable=True),
        sa.Column("points", sa.Integer(), nullable=False),
        sa.Column("two_pm", sa.Integer(), nullable=False),
        sa.Column("two_pa", sa.Integer(), nullable=False),
        sa.Column("three_pm", sa.Integer(), nullable=False),
        sa.Column("three_pa", sa.Integer(), nullable=False),
        sa.Column("ftm", sa.Integer(), nullable=False),
        sa.Column("fta", sa.Integer(), nullable=False),
        sa.Column("def_rebounds", sa.Integer(), nullable=False),
        sa.Column("off_rebounds", sa.Integer(), nullable=False),
        sa.Column("rebounds", sa.Integer(), nullable=False),
        sa.Column("assists", sa.Integer(), nullable=False),
        sa.Column("blocks", sa.Integer(), nullable=False),
        sa.Column("steals", sa.Integer(), nullable=False),
        sa.Column("turnovers", sa.Integer(), nullable=False),
        sa.Column("fouls", sa.Integer(), nullable=False),
        sa.Column("efficiency", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["game_id"], ["basketball_games.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "game_id", "team_side", "row_index",
            name="uq_basketball_box_scores_game_team_row",
        ),
    )
    op.create_index("ix_basketball_box_scores_user_id", "basketball_box_scores", ["user_id"])
    op.create_index("ix_basketball_box_scores_game_id", "basketball_box_scores", ["game_id"])
    op.create_index("ix_basketball_box_scores_team_side", "basketball_box_scores", ["team_side"])
    op.create_index("ix_basketball_box_scores_is_user", "basketball_box_scores", ["is_user"])
    op.create_index("ix_basketball_box_scores_created_at", "basketball_box_scores", ["created_at"])
    op.create_index(
        "ix_basketball_box_scores_user_game",
        "basketball_box_scores",
        ["user_id", "game_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_basketball_box_scores_user_game", table_name="basketball_box_scores")
    op.drop_index("ix_basketball_box_scores_created_at", table_name="basketball_box_scores")
    op.drop_index("ix_basketball_box_scores_is_user", table_name="basketball_box_scores")
    op.drop_index("ix_basketball_box_scores_team_side", table_name="basketball_box_scores")
    op.drop_index("ix_basketball_box_scores_game_id", table_name="basketball_box_scores")
    op.drop_index("ix_basketball_box_scores_user_id", table_name="basketball_box_scores")
    op.drop_table("basketball_box_scores")

    op.drop_index("ix_basketball_games_user_date", table_name="basketball_games")
    op.drop_index("ix_basketball_games_created_at", table_name="basketball_games")
    op.drop_index("ix_basketball_games_client_id", table_name="basketball_games")
    op.drop_index("ix_basketball_games_status", table_name="basketball_games")
    op.drop_index("ix_basketball_games_game_date", table_name="basketball_games")
    op.drop_index("ix_basketball_games_user_id", table_name="basketball_games")
    op.drop_table("basketball_games")
