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
from app.sports import basketball_analytics
from app.sports.basketball_analytics import _catalog_resolver, _resolve_drill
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


def test_basketball_analytics_filters_measurements_drills_and_skills_to_each_period():
    user_id, headers = _seed_user()
    _, other_headers = _seed_user()
    with Session(engine) as session:
        for suffix, measured_on, standing, jump_reach, drill_date, made in (
            ("previous", date(2026, 2, 10), 225, 270, date(2026, 2, 12), 4),
            ("reference", date(2026, 3, 10), 230, 280, date(2026, 3, 12), 8),
        ):
            run_id = f"analytics-range-{suffix}"
            session.add_all([
                BasketballMeasurementDB(
                    user_id=user_id,
                    test_run_id=run_id,
                    measurement_type="standing_reach",
                    value=standing,
                    unit="cm",
                    measured_on=measured_on,
                    source="manual",
                    client_id=f"analytics-range-{suffix}-standing",
                ),
                BasketballMeasurementDB(
                    user_id=user_id,
                    test_run_id=run_id,
                    measurement_type="standing_jump_reach",
                    value=jump_reach,
                    unit="cm",
                    measured_on=measured_on,
                    source="manual",
                    client_id=f"analytics-range-{suffix}-jump",
                ),
                DrillResultDB(
                    user_id=user_id,
                    drill_name="Crossover w miejscu",
                    drill_category="Ball handling",
                    drill_sport="Koszykówka",
                    session_date=drill_date,
                    success_count=made,
                    total_attempts=10,
                    rpe=6,
                ),
                SportAttemptDB(
                    user_id=user_id,
                    attempt_date=drill_date,
                    source="training",
                    category="handle",
                    errors=2,
                    attempts=10,
                    drill_name="Crossover w miejscu",
                    client_id=f"analytics-range-{suffix}-handle",
                ),
            ])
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
    body = response.json()
    assert body["summary"]["measurement_observations"] == 1
    assert body["physical"]["history"][0]["date"] == "2026-03-10"
    assert body["summary"]["latest_measurement"]["standing_jump_height"] == 50.0
    assert body["summary"]["drill_observations"] == 2
    assert {entry["date"] for drill in body["drills"]["drills"] for entry in drill["history"]} == {"2026-03-12"}
    ball_handling = next(skill for skill in body["skills"] if skill["name"] == "Ball handling")
    assert ball_handling["observations"] == 1

    comparison = body["comparison"]
    assert comparison["measurement_observations"] == 1
    assert comparison["reference_measurement_observations"] == 1
    jump_delta = next(metric for metric in comparison["measurements"] if metric["metric"] == "standing_jump_height")
    assert (jump_delta["previous"], jump_delta["reference"], jump_delta["change"]) == (45.0, 50.0, 5.0)
    drill_comparison = next(metric for metric in comparison["drills"] if metric["metric"] == "accuracy_pct")
    assert (drill_comparison["previous"], drill_comparison["reference"]) == (40.0, 80.0)
    assert drill_comparison["previous_observations"] == drill_comparison["reference_observations"] == 1
    assert drill_comparison["sufficient"] is False

    other_response = client.get(
        "/app/basketball/analytics",
        headers=other_headers,
        params={"period_start": "2026-03-01", "period_end": "2026-03-31"},
    )
    assert other_response.status_code == 200
    other_body = other_response.json()
    assert other_body["summary"]["measurement_observations"] == 0
    assert other_body["summary"]["drill_observations"] == 0
    assert next(skill for skill in other_body["skills"] if skill["name"] == "Ball handling")["observations"] == 0


def test_drill_matching_requires_unique_normalized_exact_name():
    catalog, by_name = _catalog_resolver()

    def row(name: str) -> DrillResultDB:
        return DrillResultDB(
            user_id="test-user",
            drill_name=name,
            session_date=date(2026, 3, 1),
            rpe=5,
        )

    exact_name = "Crossover w miejscu"
    expected = next(item for item in catalog if item["name"] == exact_name)
    assert _resolve_drill(row(exact_name), by_name)["id"] == expected["id"]

    polish_name = "Rzuty wolne - seria z rutyną"
    expected_polish = next(item for item in catalog if item["name"] == polish_name)
    assert _resolve_drill(row("RZUTY WOLNE - SERIA Z RUTYNA"), by_name)["id"] == expected_polish["id"]

    assert _resolve_drill(row("Crossover"), by_name) is None

    ambiguous_catalog = {
        "zolc": [
            {"id": "drill-one", "name": "Żółć"},
            {"id": "drill-two", "name": "Zolc"},
        ],
    }
    assert _resolve_drill(row("ŻÓŁĆ"), ambiguous_catalog) is None


def test_ambiguous_drill_matches_do_not_merge_history(monkeypatch):
    user_id, _ = _seed_user()
    monkeypatch.setattr(
        basketball_analytics,
        "list_basketball_drills",
        lambda: [
            {"id": "ambiguous-one", "name": "Crossover"},
            {"id": "ambiguous-two", "name": "CROSSOVER"},
        ],
    )
    with Session(engine) as session:
        session.add_all([
            DrillResultDB(
                user_id=user_id,
                drill_name="Crossover",
                drill_category="Ball handling",
                drill_sport="Koszykówka",
                session_date=date(2026, 3, 1),
                success_count=4,
                total_attempts=10,
                rpe=5,
            ),
            DrillResultDB(
                user_id=user_id,
                drill_name="Crossover",
                drill_category="Ball handling",
                drill_sport="Koszykówka",
                session_date=date(2026, 3, 2),
                success_count=7,
                total_attempts=10,
                rpe=5,
            ),
        ])
        session.commit()

        drill_data = basketball_analytics._drills(
            session, user_id, date(2026, 3, 1), date(2026, 3, 31)
        )

    assert drill_data["observations"] == 2
    assert len(drill_data["drills"]) == 2
    assert all(drill["drill_id"] is None and drill["observations"] == 1 for drill in drill_data["drills"])


def test_basketball_analytics_rejects_invalid_ranges():
    _, headers = _seed_user()
    response = client.get(
        "/app/basketball/analytics",
        headers=headers,
        params={"period_start": "2026-04-01", "period_end": "2026-03-01"},
    )
    assert response.status_code == 422


def test_basketball_analytics_includes_stage2_results_without_errors_and_metrics_json():
    user_id, headers = _seed_user()
    today_iso = date.today().isoformat()

    # 1. Passing with decisions (no errors field!)
    s_pass = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers,
        json={"drill_id": "bball_bounce_read"},
    )
    assert s_pass.status_code == 200, s_pass.text
    sid_pass = s_pass.json()["session"]["id"]
    r_pass = client.post(
        f"/app/training/sessions/{sid_pass}/basketball-results",
        headers=headers,
        json={
            "drill_id": "bball_bounce_read",
            "client_id": "stage3-pass-1",
            "metrics": {"made": 12, "attempts": 15, "correct_decisions": 10, "decision_attempts": 12},
            "rpe": 6,
        },
    )
    assert r_pass.status_code == 200, r_pass.text
    assert r_pass.json()["result"]["errors"] is None
    assert client.post(
        f"/app/training/sessions/{sid_pass}/complete",
        headers=headers,
        json={"final_rpe": 6, "notes": ""},
    ).status_code == 200

    # 2. Ball handling without errors field
    s_bh = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers,
        json={"drill_id": "bball_stationary_crossover"},
    )
    assert s_bh.status_code == 200, s_bh.text
    sid_bh = s_bh.json()["session"]["id"]
    r_bh = client.post(
        f"/app/training/sessions/{sid_bh}/basketball-results",
        headers=headers,
        json={
            "drill_id": "bball_stationary_crossover",
            "client_id": "stage3-bh-1",
            "metrics": {"time_seconds": 23.4},
            "rpe": 7,
        },
    )
    assert r_bh.status_code == 200, r_bh.text
    assert r_bh.json()["result"]["errors"] is None
    assert client.post(
        f"/app/training/sessions/{sid_bh}/complete",
        headers=headers,
        json={"final_rpe": 7, "notes": ""},
    ).status_code == 200

    # 3. Vertical jump with landing stability (no errors)
    s_vj = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers,
        json={"drill_id": "bball_jump_range"},
    )
    assert s_vj.status_code == 200, s_vj.text
    sid_vj = s_vj.json()["session"]["id"]
    r_vj = client.post(
        f"/app/training/sessions/{sid_vj}/basketball-results",
        headers=headers,
        json={
            "drill_id": "bball_jump_range",
            "client_id": "stage3-vj-1",
            "metrics": {"value": 61.5, "landing_stability": 4},
        },
    )
    assert r_vj.status_code == 200, r_vj.text
    assert client.post(
        f"/app/training/sessions/{sid_vj}/complete",
        headers=headers,
        json={"final_rpe": 6, "notes": ""},
    ).status_code == 200

    # 4. Target attempts (10 makes) - must NOT compute fake accuracy_pct
    s_ta = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers,
        json={"drill_id": "bball_three_make_ten"},
    )
    assert s_ta.status_code == 200, s_ta.text
    sid_ta = s_ta.json()["session"]["id"]
    r_ta = client.post(
        f"/app/training/sessions/{sid_ta}/basketball-results",
        headers=headers,
        json={
            "drill_id": "bball_three_make_ten",
            "client_id": "stage3-ta-1",
            "metrics": {"attempts": 17},
        },
    )
    assert r_ta.status_code == 200, r_ta.text
    assert client.post(
        f"/app/training/sessions/{sid_ta}/complete",
        headers=headers,
        json={"final_rpe": 7, "notes": ""},
    ).status_code == 200

    # 5. Legacy DrillResultDB record coexists without double-counting
    with Session(engine) as session:
        session.add(DrillResultDB(
            user_id=user_id,
            drill_name="Crossover w miejscu",
            drill_category="Ball handling",
            drill_sport="Koszykówka",
            session_date=date.today(),
            success_count=0,
            total_attempts=0,
            time_seconds=25.0,
            rpe=6,
        ))
        session.commit()

    response = client.get(
        "/app/basketball/analytics",
        headers=headers,
        params={"period_start": today_iso, "period_end": today_iso},
    )
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["summary"]["drill_observations"] == 5
    by_id = {item["drill_id"]: item for item in body["drills"]["drills"]}
    assert "bball_bounce_read" in by_id
    assert by_id["bball_bounce_read"]["sources"] == ["training_basketball"]
    pass_entry = by_id["bball_bounce_read"]["history"][0]
    assert pass_entry["result_type"] == "passing_with_decisions"
    assert pass_entry["accuracy_pct"] == 80.0
    assert pass_entry["metrics"]["correct_decisions"] == 10
    assert pass_entry["errors"] is None

    # Legacy + Stage 2 crossover stay distinct entries in history (no double counting of same row)
    xo = by_id["bball_stationary_crossover"]
    assert xo["observations"] == 2
    assert xo["sources"] == ["drill", "training_basketball"]

    # Target attempts must keep accuracy_pct None
    ta_entry = by_id["bball_three_make_ten"]["history"][0]
    assert ta_entry["result_type"] == "target_attempts"
    assert ta_entry["accuracy_pct"] is None
    assert ta_entry["total_attempts"] == 17

    # Vertical jump preserves value, unit, and landing_stability
    vj_entry = by_id["bball_jump_range"]["history"][0]
    assert vj_entry["value"] == 61.5
    assert vj_entry["unit"] == "cm"
    assert vj_entry["metrics"]["landing_stability"] == 4

    # Skills reflect real records and keep rating=None
    skills = {item["name"]: item for item in body["skills"]}
    assert skills["Podania i decyzje"]["observations"] == 1
    assert skills["Podania i decyzje"]["sources"] == ["training_basketball"]
    assert skills["Ball handling"]["observations"] == 1
    assert skills["Ball handling"]["sources"] == ["training_basketball"]
    assert skills["Wyskok i atletyka"]["observations"] == 1
    assert skills["Wyskok i atletyka"]["sources"] == ["training_basketball"]
    assert all(item["rating"] is None for item in body["skills"])


def test_active_progress_ui_uses_player_points_and_preserves_null():
    from pathlib import Path

    init_src = Path("app/__init__.py").read_text(encoding="utf-8")
    assert "g.own_score||0" not in init_src
    assert "g.own_score || 0" not in init_src
    assert "item.pct == null ? 0" not in init_src
    assert "z.pct == null ? 0" not in init_src
    assert "r.standing_jump_height == null ? 0" not in init_src
    assert "r.approach_jump_height == null ? 0" not in init_src
    assert "r.standing_jump_reach == null ? 0" not in init_src
    assert "r.approach_jump_reach == null ? 0" not in init_src
    assert "playerPointGames" in init_src
    assert "return {value: g.points, label: g.date};" in init_src
    assert "window._formatBasketballAttemptSummary" in init_src
    assert '<div class="prog-kpi-label">Wyniki drillów</div>' in init_src
    assert '<div class="prog-kpi-label">Treningi koszykarskie</div>' not in init_src
    assert "obserwacje wyników" in init_src

