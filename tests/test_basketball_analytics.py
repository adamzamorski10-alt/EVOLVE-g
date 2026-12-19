from __future__ import annotations

import uuid
from datetime import date, datetime

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.auth.jwt_utils import create_access_token
from app.database import engine
from app.models import (
    BasketballBoxScoreDB,
    BasketballGameDB,
    BasketballMeasurementDB,
    DrillResultDB,
    SportAttemptDB,
    UserDB,
)
from main import app


client = TestClient(app)


def _seed_user():
    suffix = uuid.uuid4().hex[:12]
    user = UserDB(
        user_key=f"test-basketball-analytics:{suffix}",
        email=f"basketball-analytics-{suffix}@example.com",
        nickname=f"basketball_analytics_{suffix}",
        name="Analytics Test",
        hashed_password="x",
        is_active=True,
        token_version=1,
        role="free_user",
        plan="free",
    )
    with Session(engine) as session:
        session.add(user)
        session.commit()
        session.refresh(user)
        token = create_access_token(user.id, user.email or "", user.role)
    return user.id, {"Authorization": f"Bearer {token}"}


def test_basketball_analytics_empty_state_and_user_scoping():
    _, headers = _seed_user()
    _, other_headers = _seed_user()

    response = client.get("/app/basketball/analytics", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["summary"]["game_observations"] == 0
    assert body["summary"]["measurement_observations"] == 0
    assert body["summary"]["drill_observations"] == 0
    assert body["shooting"]["training"]["attempts"] == 0
    assert all(skill["rating"] is None for skill in body["skills"])

    assert client.get("/app/basketball/analytics", headers=other_headers).json()["summary"]["game_observations"] == 0


def test_basketball_analytics_separates_sources_and_calculates_shooting():
    user_id, headers = _seed_user()
    with Session(engine) as session:
        game = BasketballGameDB(
            id=str(uuid.uuid4()),
            user_id=user_id,
            opponent="River Club",
            game_date=datetime(2026, 3, 15, 18, 30),
            status="played",
            own_score=20,
            opponent_score=18,
            source="dalk",
        )
        session.add(game)
        session.flush()
        session.add(BasketballBoxScoreDB(
            user_id=user_id,
            game_id=game.id,
            team_side="own",
            row_index=0,
            player_name="Analytics Test",
            is_user=True,
            points=15,
            two_pm=3,
            two_pa=6,
            three_pm=2,
            three_pa=5,
            ftm=3,
            fta=4,
            def_rebounds=4,
            off_rebounds=2,
            rebounds=6,
            assists=3,
            blocks=1,
            steals=2,
            turnovers=1,
            fouls=2,
        ))
        session.add(SportAttemptDB(
            user_id=user_id,
            attempt_date=date(2026, 3, 10),
            source="training",
            category="shot",
            zone="corner_l",
            made=7,
            attempts=10,
            client_id="analytics-shot-1",
        ))
        session.add(DrillResultDB(
            user_id=user_id,
            drill_name="Crossover w miejscu",
            drill_category="Ball handling",
            drill_sport="Koszykówka",
            session_date=date(2026, 3, 12),
            success_count=0,
            total_attempts=0,
            rpe=6,
            time_seconds=18.5,
            notes="",
        ))
        session.add(BasketballMeasurementDB(
            user_id=user_id,
            test_run_id="run-1",
            measurement_type="standing_reach",
            value=230,
            unit="cm",
            measured_on=date(2026, 3, 1),
            source="manual",
            client_id="analytics-standing",
        ))
        session.add(BasketballMeasurementDB(
            user_id=user_id,
            test_run_id="run-1",
            measurement_type="standing_jump_reach",
            value=280,
            unit="cm",
            measured_on=date(2026, 3, 1),
            source="manual",
            client_id="analytics-jump",
        ))
        session.commit()

    response = client.get(
        "/app/basketball/analytics",
        headers=headers,
        params={"period_start": "2026-03-01", "period_end": "2026-03-31"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["shooting"]["game"]["two"]["pct"] == 50.0
    assert body["shooting"]["game"]["three"]["pct"] == 40.0
    assert body["shooting"]["game"]["free_throw"]["pct"] == 75.0
    assert body["shooting"]["training"]["pct"] == 70.0
    assert body["shooting"]["source_separation"].startswith("Dane meczowe")
    assert body["physical"]["latest"]["standing_jump_height"] == 50.0
    assert body["drills"]["drills"][0]["history"][0]["time_seconds"] == 18.5


def test_basketball_analytics_period_comparison_requires_enough_observations():
    user_id, headers = _seed_user()
    with Session(engine) as session:
        for index, (attempt_date, made, attempts) in enumerate((
            ("2026-02-10", 6, 10),
            ("2026-03-10", 8, 10),
        ), start=1):
            session.add(SportAttemptDB(
                user_id=user_id,
                attempt_date=date.fromisoformat(attempt_date),
                source="training",
                category="shot",
                zone="top3",
                made=made,
                attempts=attempts,
                client_id=f"analytics-comparison-{index}",
            ))
        session.commit()

    response = client.get(
        "/app/basketball/analytics",
        headers=headers,
        params={
            "period_start": "2026-03-01",
            "period_end": "2026-03-31",
            "comparison_start": "2026-02-01",
            "comparison_end": "2026-02-28",
        },
    )
    assert response.status_code == 200
    comparison = response.json()["comparison"]
    assert comparison["training"]["pct"] == 60.0
    assert comparison["reference_training"]["pct"] == 80.0


def test_basketball_analytics_rejects_invalid_ranges():
    _, headers = _seed_user()
    response = client.get(
        "/app/basketball/analytics",
        headers=headers,
        params={"period_start": "2026-04-01", "period_end": "2026-03-01"},
    )
    assert response.status_code == 422
