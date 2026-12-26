from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.auth.jwt_utils import create_access_token
from app.database import engine
from app.models import (
    BasketballBoxScoreDB,
    BasketballGameDB,
    DailyLogDB,
    GoalDB,
    SportAttemptDB,
    UserDB,
)
from app.sports.drills import get_basketball_drill
from main import app


client = TestClient(app)


def _seed_user(
    *,
    position: str | None = "PG",
    availability: dict | None = None,
    team_days: list[str] | None = None,
    team_schedule: dict | None = None,
    locations: list[dict] | None = None,
    basketball_profile: dict | None = None,
) -> tuple[str, dict[str, str]]:
    user_id = str(uuid.uuid4())
    with Session(engine) as session:
        user = UserDB(
            id=user_id,
            user_key=f"test-bball-devplan:{user_id}",
            email=f"{user_id}@example.com",
            hashed_password="not-used",
            is_active=True,
            token_version=1,
            name="Stage4 Player",
            age=16,
            gender="M",
            height=182,
            weight=74,
            sport="koszykówka",
            basketball_position=position,
        )
        if availability is not None:
            user.set_dict("training_availability_json", availability)
        if team_days is not None:
            user.set_list("sport_training_days_json", team_days)
        if team_schedule is not None:
            user.set_dict("sport_training_schedule_json", team_schedule)
        if locations is not None:
            user.set_list("training_locations_json", locations)
        if basketball_profile is not None:
            user.set_dict("basketball_profile_json", basketball_profile)
        session.add(user)
        session.commit()
    token = create_access_token(
        user_id=user_id, email=f"{user_id}@example.com", role="free_user", token_version=1
    )
    return user_id, {"Authorization": f"Bearer {token}"}


def test_missing_data_nulls_and_credibility_warnings_still_generate_plan():
    """Missing data must not be treated as 0 and must not block plan generation."""
    user_id, headers = _seed_user(position=None)

    empty = client.get("/app/basketball/development-plan", headers=headers)
    assert empty.status_code == 200
    assert empty.json()["has_plan"] is False

    res = client.post("/app/basketball/development-plan/generate", headers=headers, json={})
    assert res.status_code == 200
    data = res.json()["development_plan"]
    plan = data["plan"]

    assert 4 <= data["horizon_weeks"] <= 8
    assert plan["confidence"] == "niska"
    gap_fields = {g["field"] for g in plan["data_gaps"]}
    assert {"position", "availability", "locations", "games", "drills", "recovery"}.issubset(gap_fields)
    for gap in plan["data_gaps"]:
        assert gap["title"] and gap["why"] and gap["where"]

    # Every scheduled drill must come from the canonical catalog with explicit measurement
    drills = [d for day in plan["weekly_schedule"] for d in day["drills"]]
    assert len(drills) >= 1
    for d in drills:
        canonical = get_basketball_drill(d["drill_id"])
        assert canonical is not None
        assert d["measurement"] == canonical["measurement"]
        assert d["result_type"] == canonical["result_type"]
        assert d["sets"] and d["repetitions"] and d["target_criteria"]


def test_plan_respects_team_practice_availability_games_conditions_and_recovery():
    """Schedule must avoid team windows, respect games (G-1/G+1), home conditions, and low recovery."""
    today = date.today()
    game_day = today + timedelta(days=2)
    weekdays = ["Poniedziałek", "Wtorek", "Środa", "Czwartek", "Piątek", "Sobota", "Niedziela"]
    game_wd = weekdays[game_day.weekday()]
    pre_wd = weekdays[(game_day - timedelta(days=1)).weekday()]
    post_wd = weekdays[(game_day + timedelta(days=1)).weekday()]
    team_wd = weekdays[(game_day + timedelta(days=2)).weekday()]
    avail_wd = weekdays[(game_day + timedelta(days=3)).weekday()]

    user_id, headers = _seed_user(
        position="SG",
        availability={
            "days": [avail_wd, team_wd],
            "windows": {
                avail_wd: {"start": "16:00", "end": "17:00"},
                team_wd: {"start": "18:00", "end": "19:30"},
            },
            "session_duration_minutes": 50,
        },
        team_days=[team_wd],
        team_schedule={
            "windows": {team_wd: {"start": "18:00", "end": "19:30"}},
            "intensities": {team_wd: "demanding"},
        },
        locations=[{"id": "loc1", "name": "Hala klubowa", "equipment": ["Kosz", "Piłka"]}],
        basketball_profile={"primary_position": "SG", "self_assessment": {"three_point": 9}},
    )

    # Seed upcoming game + played game with poor 3PT% vs high training % (contradiction check) + low recovery
    with Session(engine) as session:
        session.add(
            BasketballGameDB(
                user_id=user_id,
                opponent="KS Rywal",
                game_date=datetime.combine(game_day, datetime.min.time()).replace(hour=19),
                status="scheduled",
            )
        )
        played = BasketballGameDB(
            user_id=user_id,
            opponent="BC Poprzedni",
            game_date=datetime.combine(today - timedelta(days=5), datetime.min.time()),
            status="played",
            own_score=62,
            opponent_score=68,
        )
        session.add(played)
        session.flush()
        session.add(
            BasketballBoxScoreDB(
                user_id=user_id,
                game_id=played.id,
                team_side="own",
                row_index=0,
                player_name="Stage4 Player",
                is_user=True,
                points=10,
                two_pm=2,
                two_pa=6,
                three_pm=2,
                three_pa=16,
                ftm=0,
                fta=2,
                def_rebounds=2,
                off_rebounds=0,
                rebounds=2,
                assists=2,
                blocks=0,
                steals=1,
                turnovers=4,
                fouls=2,
            )
        )
        session.add(
            SportAttemptDB(
                user_id=user_id,
                attempt_date=today - timedelta(days=2),
                category="shot",
                zone="three",
                made=20,
                attempts=25,
                source="shot_tracker",
                client_id=str(uuid.uuid4()),
            )
        )
        # Low recovery check-in today -> reduce_volume_50
        session.add(
            DailyLogDB(
                user_id=user_id,
                log_date=today,
                sleep_hours=5.0,
                fatigue_score=9,
                stress_level=8,
                mood_score=2,
            )
        )
        session.add(
            GoalDB(
                user_id=user_id,
                goal_type="sport",
                title="Poprawa rzutu za 3 pkt",
                description="Lepsza skuteczność z dystansu",
                status="active",
                target_date=today + timedelta(days=28),
            )
        )
        session.commit()

    res = client.post("/app/basketball/development-plan/generate", headers=headers, json={})
    assert res.status_code == 200
    plan = res.json()["development_plan"]["plan"]

    assert plan["horizon_weeks"] == 4  # matched 28-day goal deadline
    assert plan["recovery_snapshot"]["constraint"] == "reduce_volume_50"
    assert any("Rozbieżność trening vs mecz" in w for w in plan["reliability_warnings"])
    assert any("Samoocena rzutu za 3" in w for w in plan["reliability_warnings"])

    by_day = {item["day"]: item for item in plan["weekly_schedule"]}
    assert by_day[game_wd]["activity_type"] == "game"
    assert by_day[post_wd]["activity_type"] == "recovery"
    assert by_day[team_wd]["activity_type"] != "individual_basketball"  # never overlaps team window
    assert by_day[avail_wd]["duration_minutes"] <= 30  # reduced due to low recovery
    if by_day[pre_wd]["activity_type"] == "individual_basketball":
        assert "przedmeczowa" in by_day[pre_wd]["title"].lower()


def test_home_condition_selects_home_compatible_drills():
    """Home-only condition must avoid hoop-requiring drills."""
    _, headers = _seed_user(
        position="PG",
        locations=[{"id": "home", "name": "Dom / pokój", "equipment": ["Piłka"]}],
    )
    res = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers,
        json={"preferred_locations": ["dom"]},
    )
    assert res.status_code == 200
    plan = res.json()["development_plan"]["plan"]
    assert plan["conditions"] == ["dom"]
    drills = [d for day in plan["weekly_schedule"] for d in day["drills"]]
    assert len(drills) >= 1
    for d in drills:
        canonical = get_basketball_drill(d["drill_id"])
        assert canonical is not None
        assert not any("kosz" in eq.casefold() for eq in canonical["equipment"])


def test_weekly_adaptation_approval_rejection_persistence_and_user_isolation():
    """Weekly review proposes changes from real drill results; user must approve or reject; user-scoped."""
    user_id, headers = _seed_user(position="PG")
    _, other_headers = _seed_user(position="C")

    gen = client.post("/app/basketball/development-plan/generate", headers=headers, json={"horizon_weeks": 6})
    assert gen.status_code == 200
    plan_obj = gen.json()["development_plan"]
    drills = [d for day in plan_obj["plan"]["weekly_schedule"] for d in day["drills"]]
    target_drill = next((d for d in drills if d.get("target_pct") is not None), drills[0])

    # Other user cannot see or modify user_id's plan
    other_get = client.get("/app/basketball/development-plan", headers=other_headers)
    assert other_get.status_code == 200
    assert other_get.json()["has_plan"] is False
    assert client.post("/app/basketball/development-plan/review", headers=other_headers).status_code == 404
    assert client.post("/app/basketball/development-plan/adaptation/approve", headers=other_headers, json={}).status_code == 404

    # Log 2 consecutive drill attempts exceeding target_pct
    today = date.today()
    with Session(engine) as session:
        for offset in (3, 1):
            session.add(
                SportAttemptDB(
                    user_id=user_id,
                    attempt_date=today - timedelta(days=offset),
                    category="shot",
                    drill_id=target_drill["drill_id"],
                    drill_name=target_drill["name"],
                    made=19,
                    attempts=20,
                    source="basketball_session",
                    client_id=str(uuid.uuid4()),
                )
            )
        session.commit()

    review = client.post("/app/basketball/development-plan/review", headers=headers)
    assert review.status_code == 200
    review_data = review.json()["review"]
    assert review_data["has_changes"] is True
    assert any(c["type"] == "drill_progression" for c in review_data["proposed_changes"])

    # Reject first -> plan week stays 1, history records rejection
    rej = client.post(
        "/app/basketball/development-plan/adaptation/reject",
        headers=headers,
        json={"note": "Chcę jeszcze tydzień utrwalić formę"},
    )
    assert rej.status_code == 200
    assert rej.json()["development_plan"]["current_week"] == 1
    assert rej.json()["development_plan"]["pending_adaptation"] is None
    assert rej.json()["development_plan"]["adaptation_history"][0]["decision"] == "rejected"

    # Re-run review and approve -> current_week advances to 2, history records approval
    review2 = client.post("/app/basketball/development-plan/review", headers=headers)
    assert review2.status_code == 200
    assert review2.json()["review"]["has_changes"] is True

    app_res = client.post(
        "/app/basketball/development-plan/adaptation/approve",
        headers=headers,
        json={"note": "Zatwierdzam progresję"},
    )
    assert app_res.status_code == 200
    updated = app_res.json()["development_plan"]
    assert updated["current_week"] == 2
    assert updated["pending_adaptation"] is None
    assert updated["adaptation_history"][0]["decision"] == "approved"

    # Re-open / persist check + PATCH primary_goal
    patched = client.patch(
        "/app/basketball/development-plan",
        headers=headers,
        json={"primary_goal": "Nowy cel: 40% za 3 w lidze"},
    )
    assert patched.status_code == 200
    fetched = client.get("/app/basketball/development-plan", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["development_plan"]["primary_goal"] == "Nowy cel: 40% za 3 w lidze"
    assert fetched.json()["development_plan"]["current_week"] == 2
