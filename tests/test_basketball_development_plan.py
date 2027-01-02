from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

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
    TrainingSessionDB,
    UserDB,
)
from app.sports.development_plan import _today_warsaw
from app.sports.drills import get_basketball_drill, list_basketball_drills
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
    today = _today_warsaw()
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

    gen = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers,
        json={"horizon_weeks": 6, "priority_overrides": ["three_point", "ball_handling", "finishing"]},
    )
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
    today = _today_warsaw()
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


def test_wizard_context_interval_collisions_five_on_five_and_week_advance_without_changes():
    """Verify wizard context, real time-window overlap detection, 5v5 intentions/notes, and week advancement when review has no changes."""
    today = _today_warsaw()
    weekdays = ["Poniedziałek", "Wtorek", "Środa", "Czwartek", "Piątek", "Sobota", "Niedziela"]
    # Pick days guaranteed not to be today's game/post-game
    overlap_day = weekdays[(today.weekday() + 1) % 7]
    free_window_day = weekdays[(today.weekday() + 2) % 7]
    five_v_five_day = weekdays[(today.weekday() + 3) % 7]

    user_id, headers = _seed_user(
        position="PG",
        availability={
            "days": [overlap_day, free_window_day],
            "windows": {
                overlap_day: {"start": "17:30", "end": "19:00"},      # overlaps 18:00-19:30!
                free_window_day: {"start": "15:00", "end": "16:15"},  # does NOT overlap 18:00-19:30!
            },
            "session_duration_minutes": 45,
        },
        team_days=[overlap_day, free_window_day],
        team_schedule={
            "windows": {
                overlap_day: {"start": "18:00", "end": "19:30"},
                free_window_day: {"start": "18:00", "end": "19:30"},
            }
        },
    )

    # 1. Wizard context pre-generation summary
    wiz = client.get("/app/basketball/development-plan/wizard-context", headers=headers)
    assert wiz.status_code == 200
    wiz_data = wiz.json()
    assert wiz_data["configuration_summary"]["position"] == "PG"
    assert 4 <= wiz_data["configuration_summary"]["auto_horizon_weeks"] <= 8
    assert len(wiz_data["proposed_priorities"]) == 3
    assert len(wiz_data["available_skills"]) >= 6
    assert any(g.get("nav_target") for g in wiz_data["data_gaps"])

    # 2. Generate with 5v5 day mode & custom priority override
    gen = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers,
        json={
            "priority_overrides": ["passing_decisions", "three_point", "defense_footwork"],
            "day_modes": {five_v_five_day: "five_on_five"},
        },
    )
    assert gen.status_code == 200
    plan = gen.json()["development_plan"]["plan"]
    by_day = {d["day"]: d for d in plan["weekly_schedule"]}

    # Overlapping window must NOT schedule full individual session; shifted to pre/post micro
    assert by_day[overlap_day]["activity_type"] == "pre_post_practice_micro"
    # Non-overlapping window allows individual session on the same day as team practice
    assert by_day[free_window_day]["activity_type"] == "individual_basketball"
    # 5v5 day has no forced drills, has observation intentions, and accepts optional note
    assert by_day[five_v_five_day]["activity_type"] == "five_on_five"
    assert by_day[five_v_five_day]["drills"] == []
    assert len(by_day[five_v_five_day]["observation_intentions"]) >= 1

    note_res = client.patch(
        "/app/basketball/development-plan",
        headers=headers,
        json={"five_on_five_note": {"day": five_v_five_day, "note": "Dobre czytanie pick-and-roll w 2. połowie"}},
    )
    assert note_res.status_code == 200
    updated_5v5 = next(
        d for d in note_res.json()["development_plan"]["plan"]["weekly_schedule"]
        if d["day"] == five_v_five_day
    )
    assert updated_5v5["observation_note"] == "Dobre czytanie pick-and-roll w 2. połowie"

    # 3. Log 1 completed planned session so adherence >= 50% (no schedule adjustment),
    #    then run weekly review with NO drill changes -> still advances current_week from 1 to 2!
    planned_drill_id = next(
        d["drill_id"] for day in plan["weekly_schedule"] for d in day["drills"]
    )
    with Session(engine) as session:
        session.add(
            TrainingSessionDB(
                user_id=user_id,
                session_date=_today_warsaw(),
                status="completed",
                planned_snapshot_json=f'{{"session_type": "basketball", "drill": {{"id": "{planned_drill_id}"}}}}',
            )
        )
        session.commit()

    rev = client.post("/app/basketball/development-plan/review", headers=headers)
    assert rev.status_code == 200
    assert rev.json()["review"]["has_changes"] is False
    assert rev.json()["development_plan"]["current_week"] == 2
    assert rev.json()["development_plan"]["adaptation_history"][0]["decision"] == "week_advanced"


def test_basketball_development_plan_integrates_with_trening_execution():
    """Executing a planned drill via /app/training/sessions/basketball/* updates development plan adherence."""
    _, headers = _seed_user(position="SG")
    gen = client.post("/app/basketball/development-plan/generate", headers=headers, json={})
    assert gen.status_code == 200
    plan_data = gen.json()["development_plan"]
    drills = [d for day in plan_data["plan"]["weekly_schedule"] for d in day["drills"]]
    drill = drills[0]

    # Start basketball session in canonical Trening module
    start = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers,
        json={"drill_id": drill["drill_id"]},
    )
    assert start.status_code == 200
    sess_id = start.json()["session"]["id"]

    # Log a typed drill result inside the Trening session (required before completing)
    canonical = get_basketball_drill(drill["drill_id"])
    r_type = canonical["result_type"] if canonical else "general"
    result_payload: dict = {"drill_id": drill["drill_id"], "client_id": str(uuid.uuid4()), "rpe": 6}
    if r_type in {"shooting", "shooting_with_decisions", "shooting_with_turnovers", "passing", "passing_with_decisions", "repetitions"}:
        result_payload.update({"made": 12, "attempts": 20})
    elif r_type == "shooting_sides":
        result_payload["metrics"] = {"left_made": 4, "left_attempts": 5, "right_made": 4, "right_attempts": 5}
    elif r_type == "repetitions_timed":
        result_payload.update({"made": 8, "attempts": 10, "time_seconds": 18.0})
    elif r_type in {"ball_handling", "timed"}:
        result_payload.update({"time_seconds": 22.5, "errors": 1})
    elif r_type == "distance_handling":
        result_payload.update({"distance_meters": 45.0, "errors": 1})
    elif r_type == "target_attempts":
        result_payload.update({"attempts": 16})
    elif r_type == "streak":
        result_payload.update({"best_streak": 10})
    elif r_type == "decisions":
        result_payload.update({"correct_decisions": 8, "attempts": 10})
    elif r_type == "defense_reaction":
        result_payload.update({"made": 10, "errors": 1})
    elif r_type in {"vertical_jump", "vertical_jump_stability"}:
        result_payload.update({"value": 58.0})
    else:
        result_payload.update({"duration_seconds": 600})

    logged = client.post(
        f"/app/training/sessions/{sess_id}/basketball-results",
        headers=headers,
        json=result_payload,
    )
    assert logged.status_code == 200, logged.text

    # Complete session in Trening
    comp = client.post(
        f"/app/training/sessions/{sess_id}/complete",
        headers=headers,
        json={"final_rpe": 6, "notes": "Wykonane z planu rozwoju"},
    )
    assert comp.status_code == 200, comp.text

    # Development plan execution summary reflects completed Trening session
    fetched = client.get("/app/basketball/development-plan", headers=headers)
    assert fetched.status_code == 200
    execution = fetched.json()["development_plan"]["execution"]
    assert execution["completed_sessions"] == 1
    assert execution["drill_entries"] == 1
    assert execution["adherence_pct"] is not None and execution["adherence_pct"] > 0


def test_off_plan_drills_retries_and_user_isolation_do_not_double_count():
    """Off-plan drills must not count toward planned adherence; retries in one session count once; user-scoped."""
    user_id, headers = _seed_user(position="SG")
    other_id, other_headers = _seed_user(position="PG")

    gen = client.post("/app/basketball/development-plan/generate", headers=headers, json={})
    assert gen.status_code == 200
    plan_data = gen.json()["development_plan"]
    planned_ids = {d["drill_id"] for day in plan_data["plan"]["weekly_schedule"] for d in day["drills"]}
    planned_drill_id = next(iter(planned_ids))

    # Find an off-plan drill not in planned_ids
    off_plan_drill = next(d for d in list_basketball_drills() if d["id"] not in planned_ids)

    # 1. Execute an OFF-PLAN drill via Trening -> must NOT count as completed planned session
    off_start = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers,
        json={"drill_id": off_plan_drill["id"]},
    )
    assert off_start.status_code == 200
    off_sess_id = off_start.json()["session"]["id"]

    # Also log a second user's planned session -> must NOT leak into user_id's execution
    other_start = client.post(
        "/app/training/sessions/basketball/start",
        headers=other_headers,
        json={"drill_id": planned_drill_id},
    )
    assert other_start.status_code == 200

    # Complete off-plan session with a valid result
    with Session(engine) as session:
        session.add(
            SportAttemptDB(
                user_id=user_id,
                session_id=off_sess_id,
                attempt_date=_today_warsaw(),
                category="shot",
                drill_id=off_plan_drill["id"],
                drill_name=off_plan_drill["name"],
                made=10,
                attempts=15,
                source="training_basketball",
                client_id=str(uuid.uuid4()),
            )
        )
        sess_row = session.get(TrainingSessionDB, off_sess_id)
        sess_row.status = "completed"
        session.add(sess_row)
        session.commit()

    after_off = client.get("/app/basketball/development-plan", headers=headers).json()["development_plan"]["execution"]
    assert after_off["completed_sessions"] == 0
    assert after_off["off_plan_entries"] >= 1

    # 2. Execute a PLANNED drill via Trening with 2 retry results in the same session -> counts as 1 session, not 2
    on_start = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers,
        json={"drill_id": planned_drill_id},
    )
    assert on_start.status_code == 200
    on_sess_id = on_start.json()["session"]["id"]

    with Session(engine) as session:
        for _ in range(2):
            session.add(
                SportAttemptDB(
                    user_id=user_id,
                    session_id=on_sess_id,
                    attempt_date=_today_warsaw(),
                    category="shot",
                    drill_id=planned_drill_id,
                    drill_name="Planned Drill",
                    made=14,
                    attempts=20,
                    source="training_basketball",
                    client_id=str(uuid.uuid4()),
                )
            )
        sess_row = session.get(TrainingSessionDB, on_sess_id)
        sess_row.status = "completed"
        session.add(sess_row)
        session.commit()

    after_on = client.get("/app/basketball/development-plan", headers=headers).json()["development_plan"]["execution"]
    assert after_on["completed_sessions"] == 1
    assert after_on["drill_entries"] == 2


def test_part3_transparency_multi_activity_schedule_and_collisions():
    """Part 3: transparency metadata, multi-activity same-day scheduling, persistence, and collision guards."""
    today = _today_warsaw()
    team_day = ["Poniedziałek", "Wtorek", "Środa", "Czwartek", "Piątek", "Sobota", "Niedziela"][today.weekday()]
    multi_day = ["Poniedziałek", "Wtorek", "Środa", "Czwartek", "Piątek", "Sobota", "Niedziela"][(today.weekday() + 1) % 7]

    _, headers = _seed_user(
        position="SG",
        availability={"days": [multi_day], "session_duration_minutes": 45, "windows": {multi_day: {"start": "16:00", "end": "17:00"}}},
        team_days=[team_day],
        team_schedule={"windows": {team_day: {"start": "18:00", "end": "19:30"}}},
        locations=[{"id": "court", "name": "Hala", "equipment": ["Kosz", "Piłka"]}],
    )

    # 1. Transparency in wizard-context
    wiz = client.get("/app/basketball/development-plan/wizard-context", headers=headers)
    assert wiz.status_code == 200
    wiz_data = wiz.json()
    assert wiz_data["configuration_summary"]["confidence_explanation"]
    assert len(wiz_data["data_sources"]) >= 5
    assert any(s["key"] == "availability" and "Poniedziałek" not in s["value"] for s in wiz_data["data_sources"])
    assert "played_games" in wiz_data["activity_summary_explanation"]

    # 2. Collision guards: overlapping hours on the same day must be rejected (422)
    overlap_res = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers,
        json={
            "day_activities": {
                multi_day: [
                    {"mode": "individual", "start": "16:00", "end": "17:00"},
                    {"mode": "five_on_five", "start": "16:30", "end": "18:00"},
                ]
            }
        },
    )
    assert overlap_res.status_code == 422
    assert "Kolizja" in overlap_res.json()["detail"]

    # Collision with club team practice window (18:00-19:30) must be rejected (422)
    team_clash = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers,
        json={
            "day_activities": {
                team_day: [
                    {"mode": "individual", "start": "18:30", "end": "19:15"},
                ]
            }
        },
    )
    assert team_clash.status_code == 422
    assert "drużynowym" in team_clash.json()["detail"]

    # 3. Valid multi-activity same-day schedule with separate hours persists across GET & PATCH
    valid_res = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers,
        json={
            "day_activities": {
                multi_day: [
                    {"mode": "individual", "start": "08:00", "end": "08:45"},
                    {"mode": "five_on_five", "start": "19:00", "end": "20:00"},
                ]
            }
        },
    )
    assert valid_res.status_code == 200
    plan_payload = valid_res.json()["development_plan"]["plan"]
    assert plan_payload["confidence_explanation"]
    assert len(plan_payload["data_sources"]) >= 5
    assert "planned_vs_completed" in plan_payload["activity_summary_explanation"]

    multi_items = [it for it in plan_payload["weekly_schedule"] if it["day"] == multi_day]
    assert len(multi_items) == 2
    assert multi_items[0]["time_window"] == {"start": "08:00", "end": "08:45"}
    assert multi_items[0]["activity_type"] == "individual_basketball"
    assert multi_items[1]["time_window"] == {"start": "19:00", "end": "20:00"}
    assert multi_items[1]["activity_type"] == "five_on_five"
    assert multi_items[0]["activity_id"] != multi_items[1]["activity_id"]

    # Reload via GET confirms persistence
    fetched = client.get("/app/basketball/development-plan", headers=headers)
    assert fetched.status_code == 200
    fetched_multi = [it for it in fetched.json()["development_plan"]["plan"]["weekly_schedule"] if it["day"] == multi_day]
    assert len(fetched_multi) == 2

    # PATCH schedule with a third non-overlapping micro session
    patched = client.patch(
        "/app/basketball/development-plan",
        headers=headers,
        json={
            "day_activities": {
                multi_day: [
                    {"mode": "individual", "start": "08:00", "end": "08:45"},
                    {"mode": "pre_post_micro", "start": "18:30", "end": "18:45"},
                    {"mode": "five_on_five", "start": "19:00", "end": "20:00"},
                ]
            }
        },
    )
    assert patched.status_code == 200
    patched_multi = [it for it in patched.json()["development_plan"]["plan"]["weekly_schedule"] if it["day"] == multi_day]
    assert len(patched_multi) == 3


def test_part3_linked_activity_session_lifecycle_and_ui_routes():
    """Part 3: starting & completing a scheduled activity updates active/completed tracking; UI routes avoid blank views."""
    _, headers = _seed_user(position="PG")
    gen = client.post("/app/basketball/development-plan/generate", headers=headers, json={})
    assert gen.status_code == 200
    dev_plan = gen.json()["development_plan"]
    planned_item = next(
        it for it in dev_plan["plan"]["weekly_schedule"]
        if it.get("drills")
    )
    drill = planned_item["drills"][0]
    act_id = planned_item["activity_id"]

    # Start linked session in Trening
    start_res = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers,
        json={
            "drill_id": drill["drill_id"],
            "development_plan_id": dev_plan["id"],
            "scheduled_activity_id": act_id,
            "scheduled_day": planned_item["day"],
            "scheduled_title": planned_item["title"],
        },
    )
    assert start_res.status_code == 200
    sess = start_res.json()["session"]
    assert sess["planned"]["development_plan_link"]["scheduled_activity_id"] == act_id

    # While active, execution shows active_activity_ids
    during = client.get("/app/basketball/development-plan", headers=headers).json()["development_plan"]["execution"]
    assert act_id in during["active_activity_ids"]
    assert act_id not in during["completed_activity_ids"]

    # Log a valid drill result using the drill's canonical result_schema and complete session via API
    catalog_drill = get_basketball_drill(drill["drill_id"])
    schema_fields = (catalog_drill.get("result_schema") or {}).get("fields") or []
    metrics_payload = {}
    for f in schema_fields:
        fname = f["name"]
        if fname == "attempts":
            metrics_payload[fname] = 20
        elif fname == "made":
            metrics_payload[fname] = 12
        elif f.get("type") == "str":
            metrics_payload[fname] = "s"
        elif f.get("type") == "int":
            metrics_payload[fname] = int(f.get("min") or 10)
        else:
            metrics_payload[fname] = float(f.get("min") or 15.0)
    if not metrics_payload:
        metrics_payload = {"duration_seconds": 300}

    log_res = client.post(
        f"/app/training/sessions/{sess['id']}/basketball-results",
        headers=headers,
        json={"drill_id": drill["drill_id"], "client_id": str(uuid.uuid4()), "metrics": metrics_payload},
    )
    assert log_res.status_code == 200
    comp_res = client.post(
        f"/app/training/sessions/{sess['id']}/complete",
        headers=headers,
        json={"final_rpe": 7, "notes": "Zrealizowane z planu"},
    )
    assert comp_res.status_code == 200

    # After completion, completed_activity_ids and completed_sessions update
    after = client.get("/app/basketball/development-plan", headers=headers).json()["development_plan"]["execution"]
    assert act_id in after["completed_activity_ids"]
    assert act_id not in after["active_activity_ids"]
    assert after["completed_sessions"] == 1

    # Verify index.html navigation & CTA fixes (no blank showTab('today'), recovery CTA wired, Wykonaj trening wired)
    with open("index.html", "r", encoding="utf-8") as fh:
        html = fh.read()
    assert "showTab('today')" not in html
    assert "showTab('recovery')" in html
    assert "showTab('my-day')" in html
    assert "▶ Wykonaj trening" in html
    assert "scheduled_activity_id" in html


def test_played_or_past_game_is_not_shown_as_upcoming_in_development_plan():
    """Regression: a game marked played in Mecze (e.g. Elite Mosquitos) must not remain upcoming."""
    user_id, headers = _seed_user(position="PG", availability={"days": ["Poniedziałek", "Środa"]})
    today = _today_warsaw()
    game_dt = datetime.combine(today + timedelta(days=1), datetime.min.time()).replace(hour=18, minute=0)

    with Session(engine) as session:
        game = BasketballGameDB(
            user_id=user_id,
            opponent="Elite Mosquitos",
            game_date=game_dt,
            status="scheduled",
            venue="Hala A",
        )
        session.add(game)
        session.commit()
        session.refresh(game)
        game_id = game.id

    gen_res = client.post("/app/basketball/development-plan/generate", headers=headers, json={})
    assert gen_res.status_code == 200
    plan_before = gen_res.json()["development_plan"]["plan"]
    game_items_before = [it for it in plan_before["weekly_schedule"] if it.get("activity_type") == "game"]
    assert len(game_items_before) == 1
    assert game_items_before[0]["game_id"] == game_id
    assert "Elite Mosquitos" in game_items_before[0]["title"]

    # Record game result in Mecze -> status becomes played
    result_res = client.put(
        f"/app/basketball/games/{game_id}/result",
        headers=headers,
        json={"own_score": 74, "opponent_score": 68, "notes": "Wygrana"},
    )
    assert result_res.status_code == 200

    # Fetching development plan must reconcile live game status and drop played game from upcoming
    after_res = client.get("/app/basketball/development-plan", headers=headers)
    assert after_res.status_code == 200
    plan_after = after_res.json()["development_plan"]["plan"]
    game_items_after = [it for it in plan_after["weekly_schedule"] if it.get("activity_type") == "game"]
    assert game_items_after == []

    evidence_src = next((s for s in plan_after.get("data_sources", []) if s.get("key") == "activity_evidence"), None)
    assert evidence_src is not None
    assert "0 nadchodzących (7 dni)" in evidence_src["value"]

    # Also verify legacy saved plan items without game_id are reconciled out once played
    import json as _json
    from app.models import BasketballDevelopmentPlanDB
    from sqlmodel import select

    with Session(engine) as session:
        row = session.exec(
            select(BasketballDevelopmentPlanDB)
            .where(BasketballDevelopmentPlanDB.user_id == user_id)
            .where(BasketballDevelopmentPlanDB.status == "active")
        ).first()
        assert row is not None
        raw_plan = _json.loads(row.plan_json)
        raw_plan["weekly_schedule"].append({
            "day": "Piątek",
            "activity_type": "game",
            "title": "Mecz vs Elite Mosquitos",
            "location_type": "mecz",
            "drills": [],
        })
        row.plan_json = _json.dumps(raw_plan, ensure_ascii=False)
        session.add(row)
        session.commit()

    legacy_after = client.get("/app/basketball/development-plan", headers=headers).json()["development_plan"]["plan"]
    assert [it for it in legacy_after["weekly_schedule"] if it.get("activity_type") == "game"] == []


def test_execution_metrics_linked_session_drills_and_off_plan_separation():
    """Verify drill_entries counts drills logged inside a planned session, and off-plan stays separate."""
    user_id, headers = _seed_user(
        position="SG",
        availability={"days": ["Wtorek", "Czwartek"]},
        team_days=["Poniedziałek"],
    )
    gen_res = client.post("/app/basketball/development-plan/generate", headers=headers, json={})
    assert gen_res.status_code == 200
    dev_plan = gen_res.json()["development_plan"]
    schedule = dev_plan["plan"]["weekly_schedule"]
    planned_item = next(
        it for it in schedule
        if it.get("activity_type") in {"individual_basketball", "pre_post_practice_micro"} and it.get("drills")
    )
    act_id = planned_item["activity_id"]
    first_drill = planned_item["drills"][0]
    other_drill = next(d for d in list_basketball_drills() if d["id"] != first_drill["drill_id"])

    expected_total_activities = sum(1 for it in schedule if it.get("activity_type") != "recovery")
    assert dev_plan["execution"]["planned_total_activities"] == expected_total_activities
    assert dev_plan["execution"]["in_progress_sessions"] == 0

    # Start planned session, log a different drill inside that planned session, and complete it
    start_res = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers,
        json={
            "drill_id": first_drill["drill_id"],
            "development_plan_id": dev_plan["id"],
            "scheduled_activity_id": act_id,
            "scheduled_day": planned_item["day"],
            "scheduled_title": planned_item["title"],
        },
    )
    assert start_res.status_code == 200
    sess_id = start_res.json()["session"]["id"]

    during = client.get("/app/basketball/development-plan", headers=headers).json()["development_plan"]["execution"]
    assert during["in_progress_sessions"] == 1

    # Simulate a drill attempt recorded inside the planned session with a non-schedule drill_id
    # (e.g. drill variant or plan drill swap after session started)
    with Session(engine) as session:
        session.add(
            SportAttemptDB(
                user_id=user_id,
                session_id=sess_id,
                drill_id=other_drill["id"],
                result_type=other_drill["result_type"],
                attempt_date=_today_warsaw(),
                source="training_basketball",
                category=other_drill["category"],
                made=7,
                attempts=10,
                drill_name=other_drill["name"],
                client_id=str(uuid.uuid4()),
            )
        )
        session.commit()

    assert client.post(
        f"/app/training/sessions/{sess_id}/complete",
        headers=headers,
        json={"final_rpe": 6},
    ).status_code == 200

    after = client.get("/app/basketball/development-plan", headers=headers).json()["development_plan"]["execution"]
    assert after["in_progress_sessions"] == 0
    assert after["completed_sessions"] == 1
    assert after["drill_entries"] == 1
    assert after["off_plan_entries"] == 0
    assert after["total_drill_entries"] == 1


def test_stage2a_ten_canonical_priorities_and_recommendations():
    """Verify all 10 canonical priorities, split categories, unassessed vs data-backed recommendations."""
    user_id, headers = _seed_user(position="PG", availability={"days": ["Poniedziałek", "Środa"]})

    # 1. Without data: all 10 categories present, unassessed categories marked explicitly
    ctx_empty = client.get("/app/basketball/development-plan/wizard-context", headers=headers).json()
    expected_keys = {
        "free_throw", "three_point", "midrange", "pullup", "finishing",
        "ball_handling", "passing_playmaking", "defense", "athleticism", "decision_pressure",
    }
    profile_empty = ctx_empty["priority_profile"]
    assert {e["skill_key"] for e in profile_empty} == expected_keys
    assert {s["skill_key"] for s in ctx_empty["available_skills"]} == expected_keys
    by_key_empty = {e["skill_key"]: e for e in profile_empty}
    assert by_key_empty["midrange"]["categories"] == ["Półdystans"]
    assert by_key_empty["pullup"]["categories"] == ["Rzuty po koźle"]
    assert by_key_empty["passing_playmaking"]["categories"] == ["Podania i podejmowanie decyzji"]
    assert by_key_empty["decision_pressure"]["categories"] == ["Sytuacje meczowe"]
    assert by_key_empty["free_throw"]["is_unassessed"] is True
    assert by_key_empty["free_throw"]["confidence"] == "nieoceniona"

    # 2. Single tiny drill sample must not produce high/medium confidence conclusions
    from app.models import AssessmentDB
    today = _today_warsaw()
    with Session(engine) as session:
        session.add(
            SportAttemptDB(
                user_id=user_id,
                drill_id="bball_midrange_pullup",
                result_type="shot_percentage",
                attempt_date=today,
                source="sport_drill",
                category="Półdystans",
                made=1,
                attempts=5,
                drill_name="Rzut po koźle z półdystansu",
                client_id=str(uuid.uuid4()),
            )
        )
        session.commit()

    ctx_tiny = client.get("/app/basketball/development-plan/wizard-context", headers=headers).json()
    mid_tiny = next(e for e in ctx_tiny["priority_profile"] if e["skill_key"] == "midrange")
    assert mid_tiny["is_unassessed"] is True
    assert mid_tiny["confidence"] == "niska"
    assert "za mało danych" in mid_tiny["rationale"].casefold()

    # 3. Real evidence (Assessment + Box Score + Drill sample) raises priority & confidence
    with Session(engine) as session:
        session.add(
            AssessmentDB(
                user_id=user_id,
                assessment_version=1,
                status="completed",
                assessment_date=today,
                free_throw_pct=58.0,
                shooting_pct=40.0,
            )
        )
        game = BasketballGameDB(
            user_id=user_id,
            opponent="Box Score Test",
            game_date=datetime.combine(today - timedelta(days=2), datetime.min.time()),
            status="played",
            own_score=60,
            opponent_score=62,
        )
        session.add(game)
        session.commit()
        session.refresh(game)
        session.add(
            BasketballBoxScoreDB(
                game_id=game.id,
                user_id=user_id,
                team_side="own",
                team_name="Own",
                row_index=0,
                is_user=True,
                player_name="Player",
                points=12,
                ftm=5,
                fta=12,
                three_pm=2,
                three_pa=14,
                two_pm=3,
                two_pa=10,
                def_rebounds=2,
                off_rebounds=1,
                rebounds=3,
                turnovers=4,
                assists=2,
                blocks=0,
                steals=1,
                fouls=2,
                efficiency=8,
            )
        )
        session.commit()

    ctx_rich = client.get("/app/basketball/development-plan/wizard-context", headers=headers).json()
    by_key_rich = {e["skill_key"]: e for e in ctx_rich["priority_profile"]}
    assert by_key_rich["free_throw"]["is_unassessed"] is False
    assert by_key_rich["free_throw"]["confidence"] in {"średnia", "wysoka"}
    assert by_key_rich["free_throw"]["recommended_priority"] >= 8
    assert by_key_rich["three_point"]["is_unassessed"] is False
    assert by_key_rich["three_point"]["recommended_priority"] >= 7
    assert any("Box Score" in s for s in by_key_rich["three_point"]["sources"])


def test_stage2a_manual_priority_ratings_persistence_and_drill_selection():
    """Manual 1-10 ratings for all 10 categories persist across wizard, PATCH, regeneration, and guide drill selection."""
    user_id, headers = _seed_user(
        position="C",
        availability={"days": ["Poniedziałek", "Środa", "Piątek"]},
        locations=[{"id": "court", "name": "Boisko", "equipment": ["Piłka", "Kosz"]}],
    )

    # Validation rejects out-of-range rating
    bad_res = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers,
        json={"priority_ratings": {"midrange": 11}},
    )
    assert bad_res.status_code == 422

    manual_ratings = {
        "free_throw": 2,
        "three_point": 3,
        "midrange": 10,
        "pullup": 9,
        "finishing": 4,
        "ball_handling": 3,
        "passing_playmaking": 2,
        "defense": 1,
        "athleticism": 2,
        "decision_pressure": 8,
    }
    gen_res = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers,
        json={"priority_ratings": manual_ratings},
    )
    assert gen_res.status_code == 200
    dev_plan = gen_res.json()["development_plan"]
    plan = dev_plan["plan"]

    assert [p["skill_key"] for p in plan["priorities"]] == ["midrange", "pullup", "decision_pressure"]
    profile_by_key = {e["skill_key"]: e for e in plan["priority_profile"]}
    assert len(profile_by_key) == 10
    for k, val in manual_ratings.items():
        assert profile_by_key[k]["user_priority"] == val
        assert profile_by_key[k]["is_manual_override"] is True
        assert 1 <= profile_by_key[k]["recommended_priority"] <= 10

    # Scheduled drills must belong strictly to the selected categories
    allowed_cats = {"Półdystans", "Rzuty po koźle", "Sytuacje meczowe"}
    drills = [d for day in plan["weekly_schedule"] for d in day["drills"]]
    assert len(drills) >= 1
    assert all(d["category"] in allowed_cats for d in drills)

    # Wizard context & PATCH & regeneration without priority_ratings preserve manual choices
    ctx_after = client.get("/app/basketball/development-plan/wizard-context", headers=headers).json()
    ctx_by_key = {e["skill_key"]: e for e in ctx_after["priority_profile"]}
    assert ctx_by_key["midrange"]["user_priority"] == 10
    assert ctx_by_key["midrange"]["is_manual_override"] is True

    patch_res = client.patch(
        "/app/basketball/development-plan",
        headers=headers,
        json={"day_activities": {"Poniedziałek": [{"mode": "individual", "start": "18:00", "end": "19:00"}]}},
    )
    assert patch_res.status_code == 200
    assert [p["skill_key"] for p in patch_res.json()["development_plan"]["plan"]["priorities"]] == [
        "midrange", "pullup", "decision_pressure"
    ]

    regen_res = client.post("/app/basketball/development-plan/generate", headers=headers, json={})
    assert regen_res.status_code == 200
    assert [p["skill_key"] for p in regen_res.json()["development_plan"]["plan"]["priorities"]] == [
        "midrange", "pullup", "decision_pressure"
    ]

    # Home-only with manual rating for category without home drills: must NOT substitute unrelated drills
    home_res = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers,
        json={
            "preferred_locations": ["dom"],
            "priority_ratings": {**manual_ratings, "free_throw": 10, "midrange": 9, "pullup": 8},
        },
    )
    assert home_res.status_code == 200
    home_plan = home_res.json()["development_plan"]["plan"]
    assert any("Brak pasujących drillów" in w for w in home_plan.get("reliability_warnings", []))
    home_drills = [d for day in home_plan["weekly_schedule"] for d in day["drills"]]
    assert home_drills == []

    # Legacy saved plan without priority_profile still loads cleanly
    import json as _json
    from app.models import BasketballDevelopmentPlanDB
    from sqlmodel import select

    with Session(engine) as session:
        row = session.exec(
            select(BasketballDevelopmentPlanDB)
            .where(BasketballDevelopmentPlanDB.user_id == user_id)
            .where(BasketballDevelopmentPlanDB.status == "active")
        ).first()
        assert row is not None
        raw = _json.loads(row.plan_json)
        raw.pop("priority_profile", None)
        raw["priorities"] = [{"rank": 1, "skill_key": "midrange_pullup", "label": "Legacy", "confidence": "niska", "rationale": "x", "expected_outcome": "y", "evaluation_criteria": "z"}]
        row.plan_json = _json.dumps(raw, ensure_ascii=False)
        session.add(row)
        session.commit()

    legacy_get = client.get("/app/basketball/development-plan", headers=headers)
    assert legacy_get.status_code == 200
    assert legacy_get.json()["has_plan"] is True


def test_generator_quality_dynamic_drill_count_and_session_durations_15_45_60():
    """15/45/60 min sessions scale drill count dynamically (>3 for 60 min) with consistent time breakdowns and no repeats."""
    user_id, headers = _seed_user(
        position="PG",
        locations=[{"name": "Hala klubowa", "equipment": ["Kosz", "Piłka do koszykówki"]}],
    )
    with Session(engine) as session:
        u = session.get(UserDB, user_id)
        u.age = 22
        session.add(u)
        session.commit()

    ratings = {
        "three_point": 10,
        "ball_handling": 9,
        "finishing": 8,
        "passing_playmaking": 7,
        "defense": 7,
        "free_throw": 6,
        "midrange": 4,
        "pullup": 4,
        "athleticism": 3,
        "decision_pressure": 3,
    }
    res = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers,
        json={
            "priority_ratings": ratings,
            "day_activities": {
                "Poniedziałek": [{"mode": "individual", "start": "17:00", "end": "17:15"}],
                "Środa": [{"mode": "individual", "start": "17:00", "end": "17:45"}],
                "Piątek": [{"mode": "individual", "start": "17:00", "end": "18:00"}],
            },
        },
    )
    assert res.status_code == 200
    schedule = res.json()["development_plan"]["plan"]["weekly_schedule"]
    by_day = {item["day"]: item for item in schedule}

    s15 = by_day["Poniedziałek"]
    s45 = by_day["Środa"]
    s60 = by_day["Piątek"]

    assert 1 <= len(s15["drills"]) <= 2
    assert 10 <= s15["duration_minutes"] <= 18
    assert len(s45["drills"]) >= 3
    assert 35 <= s45["duration_minutes"] <= 48
    assert len(s60["drills"]) > 3  # no artificial 3-drill cap
    assert 50 <= s60["duration_minutes"] <= 63
    assert len({d["category"] for d in s60["drills"]}) >= 3

    for sess in (s15, s45, s60):
        tb = sess["time_breakdown"]
        expected_total = tb["warmup_minutes"] + tb["drills_minutes"] + tb["transitions_minutes"] + tb["cooldown_minutes"]
        assert tb["total_estimated_minutes"] == expected_total
        assert sess["duration_minutes"] == expected_total
        assert tb["drills_minutes"] == sum(d["estimated_duration_minutes"] for d in sess["drills"])
        for d in sess["drills"]:
            assert d["duration_is_estimate"] is True
            assert "szac." in d["duration"]
            assert d["estimated_duration_minutes"] > 0

    all_drills = s15["drills"] + s45["drills"] + s60["drills"]
    all_ids = [d["drill_id"] for d in all_drills]
    assert len(all_ids) == len(set(all_ids))  # no unnecessary weekly repetition
    assert len({d["estimated_duration_minutes"] for d in all_drills}) >= 2  # not all identical durations


def test_generator_quality_strict_schedule_no_unsolicited_saturday_and_preserves_games_recovery():
    """Wizard day_activities overrides older Profile availability, never adds Saturday individual, and preserves games/recovery/team."""
    today = _today_warsaw()
    days_until_fri = (4 - today.weekday()) % 7
    fri_dt = datetime.combine(today + timedelta(days=days_until_fri), datetime.min.time()) + timedelta(hours=18)

    user_id, headers = _seed_user(
        position="SG",
        availability={"days": ["Poniedziałek", "Środa", "Sobota"], "session_duration_minutes": 60},
        team_days=["Wtorek"],
        team_schedule={"windows": {"Wtorek": {"start": "18:00", "end": "19:30"}}},
        locations=[{"name": "Hala", "equipment": ["Kosz", "Piłka do koszykówki"]}],
    )

    # Case A: without game, Saturday in Profile availability must NOT get individual_basketball
    res_no_game = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers,
        json={
            "day_activities": {
                "Poniedziałek": [
                    {"mode": "individual", "start": "07:00", "end": "08:00"},
                    {"mode": "five_on_five", "start": "19:00", "end": "20:30"},
                ],
                "Środa": [{"mode": "individual", "start": "17:00", "end": "18:00"}],
            }
        },
    )
    assert res_no_game.status_code == 200
    sched_a = res_no_game.json()["development_plan"]["plan"]["weekly_schedule"]
    mon_items = [it for it in sched_a if it["day"] == "Poniedziałek"]
    assert [it["activity_type"] for it in mon_items] == ["individual_basketball", "five_on_five"]
    tue_items = [it for it in sched_a if it["day"] == "Wtorek"]
    assert [it["activity_type"] for it in tue_items] == ["team_practice"]
    sat_items = [it for it in sched_a if it["day"] == "Sobota"]
    assert [it["activity_type"] for it in sat_items] == ["recovery"]
    assert sat_items[0]["drills"] == []

    # Case B: with Friday game, game & Saturday post-game recovery are preserved automatically
    with Session(engine) as session:
        session.add(
            BasketballGameDB(
                user_id=user_id,
                opponent="KS Basket",
                game_date=fri_dt,
                venue="dom",
                status="scheduled",
                source="manual",
            )
        )
        session.commit()

    res_with_game = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers,
        json={
            "day_activities": {
                "Poniedziałek": [{"mode": "individual", "start": "17:00", "end": "18:00"}],
                "Środa": [{"mode": "individual", "start": "17:00", "end": "18:00"}],
            }
        },
    )
    assert res_with_game.status_code == 200
    sched_b = res_with_game.json()["development_plan"]["plan"]["weekly_schedule"]
    by_day_b = {it["day"]: it for it in sched_b}
    assert by_day_b["Piątek"]["activity_type"] == "game"
    assert by_day_b["Sobota"]["activity_type"] == "recovery"
    assert "Regeneracja po meczu" in by_day_b["Sobota"]["title"]


def test_generator_quality_no_mismatched_drills_for_home_and_respects_low_recovery():
    """Home-only sessions pick only home-compatible drills and scale down under low recovery."""
    today = _today_warsaw()
    user_id, headers = _seed_user(
        position="PG",
        locations=[{"name": "Dom", "equipment": ["Piłka do koszykówki"]}],
    )
    with Session(engine) as session:
        session.add(
            DailyLogDB(
                user_id=user_id,
                log_date=today,
                sleep_hours=4.5,
                fatigue_score=9,
                stress_level=8,
                soreness_score=8,
            )
        )
        session.commit()

    res = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers,
        json={
            "preferred_locations": ["dom"],
            "priority_ratings": {
                "ball_handling": 10,
                "defense": 9,
                "athleticism": 8,
            },
            "day_activities": {
                "Poniedziałek": [{"mode": "individual", "start": "17:00", "end": "18:00"}],
            },
        },
    )
    assert res.status_code == 200
    sched = res.json()["development_plan"]["plan"]["weekly_schedule"]
    mon = next(it for it in sched if it["day"] == "Poniedziałek")
    assert mon["location_type"] == "dom"
    assert mon["duration_minutes"] <= 35  # reduced due to low recovery
    assert len(mon["drills"]) >= 1
    for d in mon["drills"]:
        cat_info = get_basketball_drill(d["drill_id"])
        assert cat_info is not None
        assert not any("kosz" in eq.casefold() for eq in cat_info["equipment"])


def test_participant_availability_solo_vs_partner_group_wall_pass_and_wizard_persistence():
    """Verify participant-aware drill filtering, solo variants, wall passes, group minimums, and wizard persistence."""
    today = _today_warsaw()
    fri_delta = (4 - today.weekday()) % 7
    fri_dt = datetime.combine(today + timedelta(days=fri_delta), datetime.min.time()) + timedelta(hours=18)

    user_id, headers = _seed_user(
        position="PG",
        team_days=["Czwartek"],
        team_schedule={"windows": {"Czwartek": {"start": "18:00", "end": "19:30"}}},
        locations=[{"name": "Hala", "equipment": ["Kosz", "Piłka do koszykówki"]}],
    )
    with Session(engine) as session:
        u = session.get(UserDB, user_id)
        u.age = 22
        session.add(u)
        session.add(
            BasketballGameDB(
                user_id=user_id,
                opponent="AZS Test",
                game_date=fri_dt,
                venue="dom",
                status="scheduled",
                source="manual",
            )
        )
        session.commit()

    # Monday: 1 person (solo), Tuesday: 2 people (partner), Wednesday: 4 people (group),
    # Thursday: team_practice (no participant requirement), Friday: game, Saturday: post-game recovery, Sunday: 5v5
    res = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers,
        json={
            "priority_ratings": {
                "passing_playmaking": 10,
                "decision_pressure": 9,
                "defense": 8,
                "three_point": 7,
                "finishing": 6,
            },
            "day_participants": {
                "Poniedziałek": 1,
                "Wtorek": 2,
                "Środa": 4,
            },
            "day_activities": {
                "Poniedziałek": [{"mode": "individual", "start": "17:00", "end": "18:00"}],
                "Wtorek": [{"mode": "individual", "start": "17:00", "end": "18:00"}],
                "Środa": [{"mode": "individual", "start": "17:00", "end": "18:00"}],
                "Niedziela": [{"mode": "five_on_five", "start": "19:00", "end": "20:30"}],
            },
        },
    )
    assert res.status_code == 200
    plan = res.json()["development_plan"]["plan"]
    by_day = {it["day"]: it for it in plan["weekly_schedule"]}

    # 1. Monday (1 person): NO partner or group drills, wall pass IS available for passing_playmaking
    mon = by_day["Poniedziałek"]
    assert mon["participants_count"] == 1
    assert len(mon["drills"]) >= 1
    for d in mon["drills"]:
        assert d["participant_mode"] in {"solo", "solo_or_partner"}
        assert d["min_participants"] == 1
        if d["participant_mode"] == "solo_or_partner":
            assert d["participant_variant_applied"] == "solo"
            assert "Wariant solo" in d["variant_note"]
    assert any(d["drill_id"] == "bball_chest_pass_wall" for d in mon["drills"])

    # 2. Tuesday (2 people): can receive partner drills (min_participants <= 2), NO group drills (min >= 3)
    tue = by_day["Wtorek"]
    assert tue["participants_count"] == 2
    assert len(tue["drills"]) >= 1
    for d in tue["drills"]:
        assert d["min_participants"] <= 2
        assert d["participant_mode"] != "group"

    # 3. Wednesday (4 people): group drills are allowed when priorities match
    wed = by_day["Środa"]
    assert wed["participants_count"] == 4
    assert len(wed["drills"]) >= 1

    # 4. Team practice, 5v5, and game remain untouched
    assert by_day["Czwartek"]["activity_type"] == "team_practice"
    assert by_day["Piątek"]["activity_type"] == "game"
    assert by_day["Niedziela"]["activity_type"] == "five_on_five"

    # 5. Reopening wizard preserves day_participants
    wiz = client.get("/app/basketball/development-plan/wizard-context", headers=headers)
    assert wiz.status_code == 200
    saved_dp = wiz.json()["configuration_summary"]["day_participants"]
    assert saved_dp["Poniedziałek"] == 1
    assert saved_dp["Wtorek"] == 2
    assert saved_dp["Środa"] == 4

    # 6. Changing one day's participant count via PATCH does not alter unrelated days' participant counts
    patch_res = client.patch(
        "/app/basketball/development-plan",
        headers=headers,
        json={
            "day_participants": {
                "Poniedziałek": 2,
                "Wtorek": 2,
                "Środa": 4,
            }
        },
    )
    assert patch_res.status_code == 200
    patched_by_day = {it["day"]: it for it in patch_res.json()["development_plan"]["plan"]["weekly_schedule"]}
    assert patched_by_day["Poniedziałek"]["participants_count"] == 2
    assert patched_by_day["Wtorek"]["participants_count"] == 2
    assert patched_by_day["Środa"]["participants_count"] == 4
    assert patched_by_day["Czwartek"]["activity_type"] == "team_practice"
    assert patched_by_day["Niedziela"]["activity_type"] == "five_on_five"


def test_participant_catalog_classification_and_legacy_plan_compatibility():
    """Verify catalog participant rules (solo_or_partner, group, solo) and legacy plans without day_participants."""
    catalog = {d["id"]: d for d in list_basketball_drills()}
    assert len(catalog) == 61
    assert all(not d.get("participant_uncertainty") for d in catalog.values())
    assert catalog["bball_chest_pass_wall"]["participant_mode"] == "solo"
    assert catalog["bball_catch_shoot_corner"]["participant_mode"] == "solo_or_partner"
    assert "Wariant solo" in catalog["bball_catch_shoot_corner"]["solo_variant"]
    assert catalog["bball_situational_outlet"]["participant_mode"] == "group"
    assert catalog["bball_situational_outlet"]["min_participants"] >= 3
    assert catalog["bball_defense_shell"]["participant_mode"] == "group"
    assert catalog["bball_defense_shell"]["min_participants"] >= 4

    # Decision pressure only has group/partner drills -> with 1 person, generator must NOT substitute unrelated categories
    user_id, headers = _seed_user(
        position="PG",
        locations=[{"name": "Hala", "equipment": ["Kosz", "Piłka do koszykówki"]}],
    )
    res_dp_solo = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers,
        json={
            "priority_ratings": {
                "decision_pressure": 10,
                "free_throw": 4,
                "three_point": 4,
                "midrange": 4,
                "pullup": 4,
                "finishing": 4,
                "ball_handling": 4,
                "passing_playmaking": 4,
                "defense": 4,
                "athleticism": 4,
            },
            "day_participants": {"Poniedziałek": 1},
            "day_activities": {"Poniedziałek": [{"mode": "individual", "start": "17:00", "end": "18:00"}]},
        },
    )
    assert res_dp_solo.status_code == 200
    plan_dp = res_dp_solo.json()["development_plan"]["plan"]
    mon_dp = next(it for it in plan_dp["weekly_schedule"] if it["day"] == "Poniedziałek")
    # If decision_pressure has no solo drills and top 3 includes 2 others, all drills must still be solo-compatible
    for d in mon_dp["drills"]:
        assert d["participant_mode"] in {"solo", "solo_or_partner"}

    # Legacy saved plan without day_participants still loads cleanly in GET and wizard-context
    import json as _json
    from app.models import BasketballDevelopmentPlanDB
    from sqlmodel import select

    with Session(engine) as session:
        row = session.exec(
            select(BasketballDevelopmentPlanDB)
            .where(BasketballDevelopmentPlanDB.user_id == user_id)
            .where(BasketballDevelopmentPlanDB.status == "active")
        ).first()
        assert row is not None
        raw = _json.loads(row.plan_json)
        raw.pop("day_participants", None)
        row.plan_json = _json.dumps(raw, ensure_ascii=False)
        session.add(row)
        session.commit()

    assert client.get("/app/basketball/development-plan", headers=headers).status_code == 200
    assert client.get("/app/basketball/development-plan/wizard-context", headers=headers).status_code == 200


def test_drill_details_catalog_solo_and_partner_variants():
    """Verify canonical drill details endpoint and solo vs partner variant selection in generated plans."""
    _, headers = _seed_user(
        position="SG",
        locations=[{"name": "Boisko", "equipment": ["Kosz", "Piłka do koszykówki"]}],
    )

    # Catalog detail endpoint returns full canonical fields for solo_or_partner and partner drills
    res_corner = client.get("/app/drills/catalog/bball_catch_shoot_corner", headers=headers)
    assert res_corner.status_code == 200
    corner = res_corner.json()
    assert corner["id"] == "bball_catch_shoot_corner"
    assert corner["participant_mode"] == "solo_or_partner"
    assert "Wariant solo" in corner["solo_variant"]
    assert corner["execution"] and corner["equipment"] and corner["location"]
    assert corner["measurement"] and corner["progression"]
    assert corner["easier_variant"] and corner["harder_variant"]

    res_partner = client.get("/app/drills/catalog/bball_catch_shoot_left_right", headers=headers)
    assert res_partner.status_code == 200
    partner_drill = res_partner.json()
    assert partner_drill["participant_mode"] == "partner"
    assert partner_drill["min_participants"] >= 2
    assert partner_drill["solo_variant"] == ""

    # Generate with 1 person on Monday and 2 people on Wednesday
    gen_res = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers,
        json={
            "priority_ratings": {
                "three_point": 10,
                "free_throw": 4,
                "midrange": 4,
                "pullup": 4,
                "finishing": 4,
                "ball_handling": 4,
                "passing_playmaking": 4,
                "defense": 4,
                "athleticism": 4,
                "decision_pressure": 4,
            },
            "day_participants": {"Poniedziałek": 1, "Środa": 2},
            "day_activities": {
                "Poniedziałek": [{"mode": "individual", "start": "17:00", "end": "17:45"}],
                "Środa": [{"mode": "individual", "start": "17:00", "end": "17:45"}],
            },
        },
    )
    assert gen_res.status_code == 200
    sched = gen_res.json()["development_plan"]["plan"]["weekly_schedule"]
    mon = next(d for d in sched if d["day"] == "Poniedziałek")
    wed = next(d for d in sched if d["day"] == "Środa")

    assert all(d["participant_mode"] in {"solo", "solo_or_partner"} for d in mon["drills"])
    for d in mon["drills"]:
        if d["drill_id"] == "bball_catch_shoot_corner":
            assert d["participant_variant_applied"] == "solo"
            assert "Wariant solo" in d["variant_note"]
    for d in wed["drills"]:
        if d["participant_mode"] == "solo_or_partner":
            assert d["participant_variant_applied"] == "partner"


def test_diagnostic_export_json_txt_full_and_non_mutating():
    """Verify JSON and TXT diagnostic export contain sections A-E and do not mutate plan or history."""
    import json as _json
    from app.models import BasketballDevelopmentPlanDB
    from sqlmodel import select

    user_id, headers = _seed_user(
        position="PG",
        availability={"days": ["Poniedziałek", "Środa"], "session_duration_minutes": 45},
        locations=[{"name": "Boisko", "equipment": ["Kosz", "Piłka do koszykówki"]}],
    )

    gen_res = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers,
        json={
            "priority_ratings": {"three_point": 10, "ball_handling": 8},
            "day_participants": {"Poniedziałek": 1, "Środa": 2},
            "day_activities": {
                "Poniedziałek": [{"mode": "individual", "start": "17:00", "end": "17:45"}],
                "Środa": [{"mode": "individual", "start": "18:00", "end": "18:45"}],
            },
        },
    )
    assert gen_res.status_code == 200

    with Session(engine) as session:
        before_row = session.exec(
            select(BasketballDevelopmentPlanDB)
            .where(BasketballDevelopmentPlanDB.user_id == user_id)
            .where(BasketballDevelopmentPlanDB.status == "active")
        ).first()
        assert before_row is not None
        before_snapshot = (
            before_row.version,
            before_row.plan_json,
            before_row.adaptation_history_json,
            before_row.updated_at.isoformat(),
        )

    res_json = client.get("/app/basketball/development-plan/export?format=json", headers=headers)
    assert res_json.status_code == 200
    assert "attachment" in res_json.headers.get("content-disposition", "")
    report = res_json.json()

    # A. Informacje o planie
    assert report["plan_info"]["status"] == "active"
    assert 4 <= report["plan_info"]["horizon_weeks"] <= 8
    assert len(report["plan_info"]["weekly_schedule"]) >= 2

    # B. Dane wejściowe generatora
    assert report["generator_inputs"]["saved_in_plan"]["day_participants"]["Poniedziałek"] == 1
    assert report["generator_inputs"]["current_user_profile_context"]["basketball_position"] == "PG"

    # C. Priorytety (wszystkie 10 kategorii)
    assert report["priorities"]["has_full_10_category_profile"] is True
    assert len(report["priorities"]["all_categories"]) == 10
    tp_prio = next(p for p in report["priorities"]["all_categories"] if p["skill_key"] == "three_point")
    assert tp_prio["effective_priority"] == 10
    assert tp_prio["is_manual_override"] is True

    # D. Wybrane drille (kanoniczne + wystąpienia)
    assert report["selected_drills"]["unique_drills_count"] >= 1
    first_drill = report["selected_drills"]["drills"][0]
    assert first_drill["catalog_data_origin"] == "enriched_from_current_catalog"
    assert first_drill["canonical_catalog_entry"]["goal"]
    assert first_drill["scheduled_occurrences"][0]["data_origin"] == "saved_in_plan"

    # E. Diagnostyka generatora
    diag = report["generator_diagnostics"]
    assert len(diag["priority_coverage"]) == 10
    assert len(diag["skill_distribution_by_week"]) == 1
    assert "saved_in_plan" in diag["provenance"]
    assert "enriched_from_current_catalog" in diag["provenance"]

    # TXT format works cleanly too
    res_txt = client.get("/app/basketball/development-plan/export?format=txt", headers=headers)
    assert res_txt.status_code == 200
    assert "EVOLVE — RAPORT DIAGNOSTYCZNY PLANU KOSZYKARSKIEGO" in res_txt.text
    assert "C. PRIORYTETY (10 KATEGORII)" in res_txt.text

    # Export must NOT mutate plan or history
    with Session(engine) as session:
        after_row = session.exec(
            select(BasketballDevelopmentPlanDB)
            .where(BasketballDevelopmentPlanDB.user_id == user_id)
            .where(BasketballDevelopmentPlanDB.status == "active")
        ).first()
        assert after_row is not None
        after_snapshot = (
            after_row.version,
            after_row.plan_json,
            after_row.adaptation_history_json,
            after_row.updated_at.isoformat(),
        )
        assert after_snapshot == before_snapshot


def test_diagnostic_export_legacy_plan_and_missing_data():
    """Verify diagnostic export handles older plans with missing fields without crashing or inventing data."""
    import json as _json
    from app.models import BasketballDevelopmentPlanDB
    from sqlmodel import select

    user_id, headers = _seed_user(position=None)
    # 404 when no plan exists
    assert client.get("/app/basketball/development-plan/export", headers=headers).status_code == 404

    gen_res = client.post("/app/basketball/development-plan/generate", headers=headers, json={})
    assert gen_res.status_code == 200

    with Session(engine) as session:
        row = session.exec(
            select(BasketballDevelopmentPlanDB)
            .where(BasketballDevelopmentPlanDB.user_id == user_id)
            .where(BasketballDevelopmentPlanDB.status == "active")
        ).first()
        assert row is not None
        raw = _json.loads(row.plan_json)
        for legacy_removed in ("priority_profile", "day_activities", "day_participants", "data_sources"):
            raw.pop(legacy_removed, None)
        row.plan_json = _json.dumps(raw, ensure_ascii=False)
        session.add(row)
        session.commit()

    res_export = client.get("/app/basketball/development-plan/export?format=json", headers=headers)
    assert res_export.status_code == 200
    report = res_export.json()
    assert report["priorities"]["has_full_10_category_profile"] is False
    assert len(report["priorities"]["all_categories"]) == 10
    assert any(c["data_status"] == "missing_in_legacy_plan" for c in report["priorities"]["all_categories"])
    assert any("day_participants" in m for m in report["generator_inputs"]["missing_inputs"])


def test_three_point_priority_coverage_control():
    """Verify three_point coverage diagnostics across covered, home-only, and budget/rotation cases."""
    # Case A: three_point is top priority on court -> covered
    _, headers_a = _seed_user(
        position="SG",
        locations=[{"name": "Boisko", "equipment": ["Kosz", "Piłka do koszykówki"]}],
    )
    res_a = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers_a,
        json={
            "priority_ratings": {"three_point": 10},
            "day_activities": {"Poniedziałek": [{"mode": "individual", "start": "17:00", "end": "17:45"}]},
        },
    )
    assert res_a.status_code == 200
    exp_a = client.get("/app/basketball/development-plan/export?format=json", headers=headers_a).json()
    cov_a = next(c for c in exp_a["generator_diagnostics"]["priority_coverage"] if c["skill_key"] == "three_point")
    assert cov_a["covered_in_weekly_schedule"] is True
    assert cov_a["coverage_status"] == "covered"
    assert cov_a["scheduled_drill_count"] >= 1

    # Case B: home-only condition (dom) -> no hoop -> three_point not covered with explicit reason
    _, headers_b = _seed_user(
        position="SG",
        locations=[{"name": "Dom", "equipment": ["Piłka do koszykówki"]}],
    )
    res_b = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers_b,
        json={
            "preferred_locations": ["dom"],
            "priority_ratings": {"three_point": 9, "ball_handling": 8},
            "day_activities": {"Poniedziałek": [{"mode": "individual", "start": "17:00", "end": "17:45"}]},
        },
    )
    assert res_b.status_code == 200
    exp_b = client.get("/app/basketball/development-plan/export?format=json", headers=headers_b).json()
    cov_b = next(c for c in exp_b["generator_diagnostics"]["priority_coverage"] if c["skill_key"] == "three_point")
    assert cov_b["covered_in_weekly_schedule"] is False
    assert cov_b["coverage_status"] == "not_covered_no_matching_drills_for_conditions"

    # Case C: three_point high (7), but 4 higher priorities (10,10,10,9) & single 20-min session -> budget/rotation
    _, headers_c = _seed_user(
        position="PF",
        locations=[{"name": "Hala", "equipment": ["Kosz", "Piłka do koszykówki"]}],
    )
    res_c = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers_c,
        json={
            "priority_ratings": {
                "finishing": 10,
                "defense": 10,
                "ball_handling": 10,
                "free_throw": 9,
                "three_point": 7,
                "midrange": 4,
                "pullup": 4,
                "passing_playmaking": 4,
                "athleticism": 4,
                "decision_pressure": 4,
            },
            "day_activities": {"Poniedziałek": [{"mode": "individual", "start": "17:00", "end": "17:20"}]},
        },
    )
    assert res_c.status_code == 200
    exp_c = client.get("/app/basketball/development-plan/export?format=json", headers=headers_c).json()
    cov_c = next(c for c in exp_c["generator_diagnostics"]["priority_coverage"] if c["skill_key"] == "three_point")
    assert cov_c["covered_in_weekly_schedule"] is False
    assert cov_c["coverage_status"] == "not_covered_budget_or_rotation"


def test_single_drill_edit_persistence_and_isolation():
    """Verify editing a single drill's variant, sets, reps, and duration persists without affecting other days."""
    _, headers = _seed_user(
        position="SG",
        locations=[{"name": "Boisko", "equipment": ["Kosz", "Piłka do koszykówki"]}],
    )
    gen_res = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers,
        json={
            "priority_ratings": {"three_point": 10, "free_throw": 8},
            "day_participants": {"Poniedziałek": 1, "Środa": 1},
            "day_activities": {
                "Poniedziałek": [{"mode": "individual", "start": "17:00", "end": "17:45"}],
                "Środa": [{"mode": "individual", "start": "17:00", "end": "17:45"}],
            },
        },
    )
    assert gen_res.status_code == 200
    sched = gen_res.json()["development_plan"]["plan"]["weekly_schedule"]
    mon = next(d for d in sched if d["day"] == "Poniedziałek")
    wed = next(d for d in sched if d["day"] == "Środa")
    target_drill = mon["drills"][0]
    wed_snapshot = list(wed["drills"])

    patch_res = client.patch(
        "/app/basketball/development-plan/drill",
        headers=headers,
        json={
            "activity_id": mon["activity_id"],
            "drill_index": 0,
            "drill_id": target_drill["drill_id"],
            "variant": "harder",
            "sets": "6 serii",
            "repetitions": "10 rzutów",
            "estimated_duration_minutes": 14,
        },
    )
    assert patch_res.status_code == 200

    # Reload via GET and verify persistence and that Wednesday is untouched
    get_res = client.get("/app/basketball/development-plan", headers=headers)
    assert get_res.status_code == 200
    reloaded = get_res.json()["development_plan"]["plan"]["weekly_schedule"]
    mon_after = next(d for d in reloaded if d["day"] == "Poniedziałek")
    wed_after = next(d for d in reloaded if d["day"] == "Środa")
    edited = mon_after["drills"][0]
    assert edited["drill_id"] == target_drill["drill_id"]
    assert edited["sets"] == "6 serii"
    assert edited["repetitions"] == "10 rzutów"
    assert edited["estimated_duration_minutes"] == 14
    assert edited["selected_difficulty_variant"] == "harder"
    assert wed_after["drills"] == wed_snapshot


def test_single_drill_swap_compatible_incompatible_and_history_preserved():
    """Verify drill replacement suggests compatible alternatives, blocks partner drills on solo days, and preserves history."""
    from app.models import DrillResultDB

    user_id, headers = _seed_user(
        position="SG",
        locations=[{"name": "Boisko", "equipment": ["Kosz", "Piłka do koszykówki"]}],
    )
    gen_res = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers,
        json={
            "priority_ratings": {"three_point": 10},
            "day_participants": {"Poniedziałek": 1, "Piątek": 1},
            "day_activities": {
                "Poniedziałek": [{"mode": "individual", "start": "17:00", "end": "17:45"}],
                "Piątek": [{"mode": "individual", "start": "17:00", "end": "17:45"}],
            },
        },
    )
    assert gen_res.status_code == 200
    sched = gen_res.json()["development_plan"]["plan"]["weekly_schedule"]
    mon = next(d for d in sched if d["day"] == "Poniedziałek")
    fri = next(d for d in sched if d["day"] == "Piątek")
    orig_drill = mon["drills"][0]

    # Log a historical drill result before swapping
    with Session(engine) as session:
        session.add(
            DrillResultDB(
                user_id=user_id,
                drill_name=orig_drill["name"],
                drill_category=orig_drill["category"],
                drill_sport="koszykówka",
                session_date=date.today(),
                success_count=15,
                total_attempts=20,
                rpe=7,
            )
        )
        session.commit()

    # Alternatives for 1-person day must NEVER include partner/group drills
    alt_res = client.get(
        f"/app/basketball/development-plan/drill-alternatives?activity_id={mon['activity_id']}&drill_index=0&drill_id={orig_drill['drill_id']}",
        headers=headers,
    )
    assert alt_res.status_code == 200
    alt_data = alt_res.json()
    assert len(alt_data["alternatives"]) >= 1
    for alt in alt_data["alternatives"]:
        assert alt["participant_mode"] in {"solo", "solo_or_partner"}
        assert alt["match_reason"]

    # Reject incompatible partner drill on 1-person day
    bad_swap = client.patch(
        "/app/basketball/development-plan/drill",
        headers=headers,
        json={
            "activity_id": mon["activity_id"],
            "drill_index": 0,
            "drill_id": orig_drill["drill_id"],
            "replace_with_drill_id": "bball_catch_shoot_left_right",
        },
    )
    assert bad_swap.status_code == 422

    # Accept compatible solo alternative
    chosen_alt = alt_data["alternatives"][0]["drill_id"]
    good_swap = client.patch(
        "/app/basketball/development-plan/drill",
        headers=headers,
        json={
            "activity_id": mon["activity_id"],
            "drill_index": 0,
            "drill_id": orig_drill["drill_id"],
            "replace_with_drill_id": chosen_alt,
        },
    )
    assert good_swap.status_code == 200
    sched_after = good_swap.json()["development_plan"]["plan"]["weekly_schedule"]
    mon_after = next(d for d in sched_after if d["day"] == "Poniedziałek")
    fri_after = next(d for d in sched_after if d["day"] == "Piątek")
    assert mon_after["drills"][0]["drill_id"] == chosen_alt
    assert mon_after["drills"][0]["replaced_from_drill_id"] == orig_drill["drill_id"]
    assert fri_after["drills"] == fri["drills"]

    # Existing drill history is completely preserved
    with Session(engine) as session:
        from sqlmodel import select
        hist = list(session.exec(select(DrillResultDB).where(DrillResultDB.user_id == user_id)).all())
        assert len(hist) == 1
        assert hist[0].drill_name == orig_drill["name"]


def test_tuesday_team_practice_and_micro_practice_coexist_within_15_min():
    """Tuesday team practice 19:30-20:30 + pre_post_micro (2 people) must both exist without collision and <=15 min."""
    _, headers = _seed_user(
        position="PG",
        team_days=["Wtorek"],
        team_schedule={"windows": {"Wtorek": {"start": "19:30", "end": "20:30"}}},
        locations=[{"name": "Hala", "equipment": ["Kosz", "Piłka do koszykówki"]}],
    )
    # Even if wizard sends only pre_post_micro (e.g. with 19:30-20:30 window), team_practice must be preserved
    gen_res = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers,
        json={
            "day_activities": {
                "Wtorek": [
                    {"mode": "pre_post_micro", "start": "19:30", "end": "20:30", "participants_count": 2},
                ]
            }
        },
    )
    assert gen_res.status_code == 200
    sched = gen_res.json()["development_plan"]["plan"]["weekly_schedule"]
    tuesday = [a for a in sched if a["day"] == "Wtorek"]
    types = {a["activity_type"] for a in tuesday}
    assert "team_practice" in types
    assert "pre_post_practice_micro" in types

    team_act = next(a for a in tuesday if a["activity_type"] == "team_practice")
    micro_act = next(a for a in tuesday if a["activity_type"] == "pre_post_practice_micro")
    assert team_act["time_window"] == {"start": "19:30", "end": "20:30"}
    assert micro_act["participants_count"] == 2
    assert micro_act["duration_minutes"] <= 15
    assert micro_act["time_breakdown"]["target_minutes"] <= 15
    # Micro window must not overlap team_practice 19:30-20:30
    assert micro_act["time_window"] != {"start": "19:30", "end": "20:30"}
    assert micro_act["time_window"]["start"] >= "20:30" or micro_act["time_window"]["end"] <= "19:30"


def test_tuesday_pre_post_micro_without_profile_team_days_infers_team_practice():
    """Real-world diagnostic case: team_days=[], empty team_schedule, single pre_post_micro 19:30-20:30, 2 people."""
    _, headers = _seed_user(
        position="PG",
        team_days=[],
        team_schedule={},
        locations=[{"name": "Hala", "equipment": ["Kosz", "Piłka do koszykówki"]}],
    )
    gen_res = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers,
        json={
            "day_activities": {
                "Wtorek": [
                    {"mode": "pre_post_micro", "start": "19:30", "end": "20:30", "participants_count": 2},
                ]
            }
        },
    )
    assert gen_res.status_code == 200
    sched = gen_res.json()["development_plan"]["plan"]["weekly_schedule"]
    tuesday = [a for a in sched if a["day"] == "Wtorek"]
    types = [a["activity_type"] for a in tuesday]
    assert types.count("team_practice") == 1
    assert types.count("pre_post_practice_micro") == 1

    team_act = next(a for a in tuesday if a["activity_type"] == "team_practice")
    micro_act = next(a for a in tuesday if a["activity_type"] == "pre_post_practice_micro")
    assert team_act["time_window"] == {"start": "19:30", "end": "20:30"}
    assert team_act["duration_minutes"] == 60
    assert micro_act["participants_count"] == 2
    assert micro_act["duration_minutes"] <= 15
    assert micro_act["time_breakdown"]["target_minutes"] <= 15
    assert micro_act["time_window"]["start"] >= "20:30" or micro_act["time_window"]["end"] <= "19:30"
    assert micro_act.get("is_micro_practice") is True


def test_quality_level_team_load_selection_reason_and_trening_sync():
    """Verify level-aware selection, same-day team load cap, time breakdown consistency, and Trening sync after drill edit."""
    user_id, headers = _seed_user(
        position="PG",
        availability={"days": ["Poniedziałek", "Środa"], "session_duration_minutes": 60},
        team_days=["Poniedziałek"],
        team_schedule={"windows": {"Poniedziałek": {"start": "18:00", "end": "19:30"}}},
        locations=[{"name": "Hala", "equipment": ["Kosz", "Piłka do koszykówki"]}],
    )
    with Session(engine) as session:
        u = session.get(UserDB, user_id)
        u.age = 22
        u.training_experience = "beginner"
        session.add(u)
        session.commit()

    gen_res = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers,
        json={
            "priority_ratings": {
                "three_point": 10,
                "ball_handling": 9,
                "finishing": 8,
            },
            "day_activities": {
                "Poniedziałek": [
                    {"mode": "team_practice", "start": "18:00", "end": "19:30"},
                    {"mode": "individual", "start": "16:30", "end": "17:30"},
                ],
                "Środa": [
                    {"mode": "individual", "start": "17:00", "end": "18:00"},
                ],
            },
        },
    )
    assert gen_res.status_code == 200
    dev_plan = gen_res.json()["development_plan"]
    sched = dev_plan["plan"]["weekly_schedule"]

    wed = next(a for a in sched if a["day"] == "Środa")
    assert wed["drills"], "Wednesday should have drills"
    tb = wed["time_breakdown"]
    assert (
        tb["warmup_minutes"] + tb["drills_minutes"] + tb["transitions_minutes"] + tb["cooldown_minutes"]
        == tb["total_estimated_minutes"]
        == wed["duration_minutes"]
    )
    for d in wed["drills"]:
        assert d.get("selection_reason"), "Each drill must include selection_reason"
        assert d.get("target_criteria"), "Each drill must include target_criteria"

    # Edit sets on first Wednesday drill without manually specifying duration -> auto re-estimate & Trening sync
    target_drill = wed["drills"][0]
    patch_res = client.patch(
        "/app/basketball/development-plan/drill",
        headers=headers,
        json={
            "activity_id": wed["activity_id"],
            "drill_index": 0,
            "drill_id": target_drill["drill_id"],
            "sets": "8 serii",
            "repetitions": "10 rzutów",
        },
    )
    assert patch_res.status_code == 200
    patched_wed = next(
        a for a in patch_res.json()["development_plan"]["plan"]["weekly_schedule"]
        if a["activity_id"] == wed["activity_id"]
    )
    edited_drill = patched_wed["drills"][0]
    assert edited_drill["sets"] == "8 serii"
    assert edited_drill["repetitions"] == "10 rzutów"
    assert edited_drill["estimated_duration_minutes"] >= target_drill["estimated_duration_minutes"]

    # Starting the drill in Trening must carry the edited sets/reps/duration into planned_snapshot
    start_res = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers,
        json={
            "drill_id": edited_drill["drill_id"],
            "development_plan_id": dev_plan["id"],
            "scheduled_activity_id": wed["activity_id"],
            "scheduled_day": wed["day"],
            "scheduled_title": wed["title"],
        },
    )
    assert start_res.status_code == 200
    planned_drill = start_res.json()["session"]["planned"]["drill"]
    assert planned_drill["sets"] == "8 serii"
    assert planned_drill["repetitions"] == "10 rzutów"
    assert planned_drill["duration"] == edited_drill["duration"]


def test_strict_time_windows_adjacent_team_practice_and_diagnostic_consistency():
    """Verify strict window cap (never >60 min), same-day team moderation, and diagnostic consistency."""
    _, headers = _seed_user(
        position="PG",
        team_days=[],
        team_schedule={},
        locations=[{"name": "Hala", "equipment": ["Kosz", "Piłka do koszykówki"]}],
    )
    gen_res = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers,
        json={
            "priority_ratings": {
                "free_throw": 8,
                "finishing": 7,
                "ball_handling": 6,
                "midrange": 6,
                "pullup": 6,
                "passing_playmaking": 6,
                "decision_pressure": 6,
                "three_point": 5,
                "defense": 5,
                "athleticism": 5,
            },
            "day_participants": {
                "Poniedziałek": 1,
                "Środa": 4,
            },
            "day_activities": {
                "Poniedziałek": [{"mode": "individual", "start": "17:30", "end": "18:30"}],
                "Środa": [
                    {"mode": "individual", "start": "16:00", "end": "17:00"},
                    {"mode": "team_practice", "start": "18:00", "end": "19:30"},
                ],
            },
        },
    )
    assert gen_res.status_code == 200
    plan = gen_res.json()["development_plan"]["plan"]
    sched = plan["weekly_schedule"]

    # 1. Strict 60-min window protection on Monday (including warmup, transitions, cooldown)
    mon = next(a for a in sched if a["day"] == "Poniedziałek")
    mon_tb = mon["time_breakdown"]
    assert mon["duration_minutes"] <= 60
    assert mon_tb["total_estimated_minutes"] == mon["duration_minutes"] <= 60
    assert (
        mon_tb["warmup_minutes"] + mon_tb["drills_minutes"] + mon_tb["transitions_minutes"] + mon_tb["cooldown_minutes"]
        == mon_tb["total_estimated_minutes"]
    )
    assert len(mon["drills"]) <= 7  # strictly bounded, avoids excessive fragmentation

    # 2. Wednesday individual session before team practice: moderated volume (<= 55 min, <= 5 drills) & <= 60 min
    wed_ind = next(a for a in sched if a["day"] == "Środa" and a["activity_type"] == "individual_basketball")
    wed_tb = wed_ind["time_breakdown"]
    assert wed_ind["duration_minutes"] <= 55
    assert wed_tb["total_estimated_minutes"] == wed_ind["duration_minutes"] <= 60
    assert 3 <= len(wed_ind["drills"]) <= 5
    assert "trening drużynowy" in wed_ind["notes"].casefold()

    # 3. Diagnostic consistency: plan-level team_practice is recognized, no false "Brak wpisanych treningów drużynowych"
    warnings = plan.get("reliability_warnings") or []
    assert not any("Brak wpisanych treningów drużynowych" in w for w in warnings)
    team_src = next(s for s in (plan.get("data_sources") or []) if s["key"] == "team_schedule")
    assert team_src["is_fallback"] is False
    assert "Środa" in team_src["value"]

    export_res = client.get("/app/basketball/development-plan/export?format=json", headers=headers)
    assert export_res.status_code == 200
    rep = export_res.json()
    assert rep["generator_inputs"]["saved_in_plan"]["team_training_days_in_plan"] == ["Środa"]
    assert rep["generator_inputs"]["current_user_profile_context"]["team_training_days"] is None

    # 4. Priority coverage matches scheduled drills
    scheduled_ids = {d["drill_id"] for a in sched for d in (a.get("drills") or [])}
    for cov in rep["generator_diagnostics"]["priority_coverage"]:
        for did in cov["scheduled_drill_ids"]:
            assert did in scheduled_ids


def test_tuesday_inferred_and_wednesday_pre_team_60min_window_and_time_sum():
    """Production regression (2027-01-02): Tuesday micro + Wednesday 16-17 before 17-18 team practice."""
    _, headers = _seed_user(
        position="PG",
        team_days=[],
        team_schedule={},
        locations=[{"name": "Hala", "equipment": ["Kosz", "Piłka do koszykówki"]}],
    )
    gen_res = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers,
        json={
            "priority_ratings": {
                "free_throw": 8,
                "finishing": 7,
                "ball_handling": 6,
                "midrange": 6,
                "pullup": 6,
                "passing_playmaking": 6,
                "decision_pressure": 6,
            },
            "day_participants": {"Wtorek": 2, "Środa": 4},
            "day_activities": {
                "Wtorek": [{"mode": "pre_post_micro", "start": "19:30", "end": "20:30", "participants_count": 2}],
                "Środa": [
                    {"mode": "individual", "start": "16:00", "end": "17:00", "participants_count": 4},
                    {"mode": "team_practice", "start": "17:00", "end": "18:00"},
                ],
            },
        },
    )
    assert gen_res.status_code == 200
    plan = gen_res.json()["development_plan"]["plan"]
    sched = plan["weekly_schedule"]

    # Wednesday individual session: reasonable use of 60-min window before team practice, never >60, not stuck at 28 min
    wed_ind = next(a for a in sched if a["day"] == "Środa" and a["activity_type"] == "individual_basketball")
    wed_tb = wed_ind["time_breakdown"]
    assert 35 <= wed_ind["duration_minutes"] <= 56
    assert wed_tb["drills_minutes"] == sum(d["estimated_duration_minutes"] for d in wed_ind["drills"])
    assert (
        wed_tb["warmup_minutes"] + wed_tb["drills_minutes"] + wed_tb["transitions_minutes"] + wed_tb["cooldown_minutes"]
        == wed_tb["total_estimated_minutes"]
        == wed_ind["duration_minutes"]
    )
    assert len(wed_ind["drills"]) <= 5

    # Both Wtorek and Środa must be recognized in data_sources, reliability_warnings, and diagnostic export
    team_src = next(s for s in (plan.get("data_sources") or []) if s["key"] == "team_schedule")
    assert team_src["is_fallback"] is False
    assert "Wtorek" in team_src["value"] and "Środa" in team_src["value"]

    export_res = client.get("/app/basketball/development-plan/export?format=json", headers=headers)
    assert export_res.status_code == 200
    rep = export_res.json()
    plan_team_days = rep["generator_inputs"]["saved_in_plan"]["team_training_days_in_plan"]
    assert "Wtorek" in plan_team_days and "Środa" in plan_team_days


def test_session_title_matches_content_and_cycle_rotation_diagnostics():
    """Verify dominant-skill session naming, decision_pressure in 4p session, and 6-week cycle rotation diagnostics."""
    _, headers = _seed_user(
        position="PG",
        team_days=[],
        team_schedule={},
        locations=[{"name": "Hala", "equipment": ["Kosz", "Piłka do koszykówki"]}],
    )
    gen_res = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers,
        json={
            "horizon_weeks": 6,
            "priority_ratings": {
                "free_throw": 8,
                "finishing": 7,
                "ball_handling": 6,
                "midrange": 6,
                "pullup": 6,
                "passing_playmaking": 6,
                "decision_pressure": 6,
                "three_point": 5,
                "defense": 5,
                "athleticism": 5,
            },
            "day_participants": {
                "Poniedziałek": 1,
                "Wtorek": 2,
                "Środa": 4,
                "Piątek": 1,
            },
            "day_activities": {
                "Poniedziałek": [{"mode": "individual", "start": "17:30", "end": "18:30", "participants_count": 1}],
                "Wtorek": [{"mode": "pre_post_micro", "start": "19:30", "end": "20:30", "participants_count": 2}],
                "Środa": [
                    {"mode": "individual", "start": "16:00", "end": "17:00", "participants_count": 4},
                    {"mode": "team_practice", "start": "17:00", "end": "18:00"},
                ],
                "Piątek": [{"mode": "individual", "start": "17:30", "end": "18:30", "participants_count": 1}],
                "Sobota": [{"mode": "five_on_five", "start": "11:00", "end": "12:30"}],
            },
        },
    )
    assert gen_res.status_code == 200
    plan = gen_res.json()["development_plan"]["plan"]
    sched = plan["weekly_schedule"]

    # 1. Friday (1 person solo) must NOT have title "Decyzyjność i gra pod presją" if it has 0 decision_pressure drills
    fri = next(a for a in sched if a["day"] == "Piątek")
    fri_cats = {d["category"] for d in fri["drills"]}
    if "Sytuacje meczowe" not in fri_cats:
        assert "Decyzyjność" not in fri["title"]

    # 2. Wednesday (4 people) covers decision_pressure (6/10)
    wed_ind = next(a for a in sched if a["day"] == "Środa" and a["activity_type"] == "individual_basketball")
    assert any(d["category"] == "Sytuacje meczowe" for d in wed_ind["drills"])

    # 3. 6-week cycle_priority_plan rotates medium priorities (e.g. three_point 5/10) without bloating Week 1
    cycle_plan = plan.get("cycle_priority_plan") or []
    assert len(cycle_plan) == 6
    all_cycle_skills = {sk for wk in cycle_plan for sk in wk["focus_skill_keys"]}
    assert "three_point" in all_cycle_skills
    assert "decision_pressure" in all_cycle_skills

    # 4. Diagnostics distinguish actual drill coverage vs future planned focus without drills
    export_res = client.get("/app/basketball/development-plan/export?format=json", headers=headers)
    assert export_res.status_code == 200
    dg = export_res.json()["generator_diagnostics"]
    cov_by_key = {c["skill_key"]: c for c in dg["priority_coverage"]}
    assert cov_by_key["decision_pressure"]["coverage_status"] == "covered"
    assert cov_by_key["decision_pressure"]["covered_in_cycle"] is True
    assert cov_by_key["three_point"]["has_planned_focus_in_cycle"] is True
    if not cov_by_key["three_point"]["covered_in_weekly_schedule"]:
        assert cov_by_key["three_point"]["covered_in_cycle"] is False
        assert cov_by_key["three_point"]["coverage_status"] == "planned_focus_in_cycle"

    expected_high_skipped = sum(
        1 for c in dg["priority_coverage"]
        if c["is_high_priority"] and not c["covered_in_cycle"]
    )
    assert dg["cycle_coverage_summary"]["cycle_weeks"] == 6
    assert dg["cycle_coverage_summary"]["high_priority_skipped_count"] == expected_high_skipped


def test_planned_focus_without_drills_not_marked_covered_in_cycle():
    """High and medium priorities with future focus only (no drills) must have covered_in_cycle=False and count as skipped."""
    _, headers = _seed_user(
        position="PF",
        locations=[{"name": "Hala", "equipment": ["Kosz", "Piłka do koszykówki"]}],
    )
    gen_res = client.post(
        "/app/basketball/development-plan/generate",
        headers=headers,
        json={
            "horizon_weeks": 6,
            "priority_ratings": {
                "finishing": 10,
                "defense": 10,
                "ball_handling": 10,
                "free_throw": 9,
                "midrange": 8,
                "three_point": 5,
                "pullup": 4,
                "passing_playmaking": 4,
                "athleticism": 4,
                "decision_pressure": 4,
            },
            "day_activities": {
                "Poniedziałek": [{"mode": "individual", "start": "17:00", "end": "17:20", "participants_count": 1}],
            },
        },
    )
    assert gen_res.status_code == 200
    export_res = client.get("/app/basketball/development-plan/export?format=json", headers=headers)
    assert export_res.status_code == 200
    dg = export_res.json()["generator_diagnostics"]
    cov_by_key = {c["skill_key"]: c for c in dg["priority_coverage"]}

    # High priority (midrange 8) skipped in 20-min session despite future focus in cycle_priority_plan
    assert cov_by_key["midrange"]["covered_in_weekly_schedule"] is False
    assert cov_by_key["midrange"]["has_planned_focus_in_cycle"] is True
    assert cov_by_key["midrange"]["covered_in_cycle"] is False
    assert cov_by_key["midrange"]["coverage_status"] == "not_covered_budget_or_rotation"
    assert dg["cycle_coverage_summary"]["high_priority_skipped_count"] >= 1

    # Medium priority (three_point 5) with future focus only -> planned_focus_in_cycle, covered_in_cycle=False
    assert cov_by_key["three_point"]["covered_in_weekly_schedule"] is False
    assert cov_by_key["three_point"]["has_planned_focus_in_cycle"] is True
    assert cov_by_key["three_point"]["covered_in_cycle"] is False
    assert cov_by_key["three_point"]["coverage_status"] == "planned_focus_in_cycle"
