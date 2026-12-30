from __future__ import annotations

import uuid
from copy import deepcopy
from datetime import date, datetime

from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session

from app.auth.jwt_utils import create_access_token
from app.database import engine
from app.models import TrainingSessionDB, TrainingSetResultDB, UserDB
from main import app


client = TestClient(app)


def _seed_home_user(
    *,
    weekly_plan_json: str | None = None,
    corrupt_json_fields: bool = False,
) -> tuple[str, dict[str, str]]:
    user_id = str(uuid.uuid4())
    with Session(engine) as session:
        user = UserDB(
            id=user_id,
            user_key=f"plan-reg:{user_id}",
            email=f"{user_id}@example.com",
            hashed_password="not-used",
            is_active=True,
            token_version=1,
            name="Adam",
            age=16,
            gender="M",
            height=179,
            weight=69,
            target_weight=75,
            goal="masa",
            diet="zbilansowana",
            frequency="4 razy w tygodniu",
            training_location="dom",
            weekly_plan_json=weekly_plan_json,
            available_equipment_json=(
                "broken-json" if corrupt_json_fields else '["hantle","lawka","mata","gumy"]'
            ),
            sports_json="null" if corrupt_json_fields else "[]",
            training_focus_json="{}" if corrupt_json_fields else "[]",
            training_locations_json=(
                "not-a-list"
                if corrupt_json_fields
                else '[{"id":"dom","name":"Dom","icon":"🏠","equipment":["hantle","lawka","mata","drazek","gumy","skakanka"],"days":["Poniedziałek","Środa","Piątek","Sobota"]}]'
            ),
        )
        session.add(user)
        session.commit()

    token = create_access_token(
        user_id=user_id,
        email=f"{user_id}@example.com",
        role="free_user",
        token_version=1,
    )
    return user_id, {"Authorization": f"Bearer {token}"}


def _repro_payload(*, preview: bool, leg_key: str = "uda") -> dict:
    return {
        "force": True,
        "preview": preview,
        "plan_scope": "strength",
        "plan_name": "Plan Inteligentny EVOLVE",
        "profile_overrides": {
            "frequency": "4 razy w tygodniu",
            "training_focus": [
                {"name": "klatka", "score": 9},
                {"name": "biceps", "score": 9},
                {"name": "plecy", "score": 7},
                {"name": leg_key, "score": 7},
                {"name": "barki", "score": 6},
                {"name": "brzuch", "score": 6},
                {"name": "łydki", "score": 6},
                {"name": "triceps", "score": 5},
                {"name": "pośladki", "score": 3},
            ],
            "improvement_areas": ["klatka", "biceps"],
            "available_equipment": ["hantle", "lawka", "mata", "gumy"],
            "training_locations": [
                {
                    "id": "dom",
                    "name": "Dom",
                    "icon": "🏠",
                    "equipment": ["hantle", "lawka", "mata", "drazek", "gumy", "skakanka"],
                    "days": ["Poniedziałek", "Środa", "Piątek", "Sobota"],
                }
            ],
        },
        "availability": {
            "days": ["Poniedziałek", "Środa", "Piątek", "Sobota"],
            "windows": {},
            "session_duration_minutes": 60,
        },
    }


def test_smart_plan_4_days_home_60min_preview_and_activate():
    """Reproduce exact user scenario: 4 days (Mon/Wed/Fri/Sat), Dom, 60m, all priorities."""
    user_id, headers = _seed_home_user()

    # 1. Preview without activation must succeed and NOT persist weekly_plan_json
    preview_res = client.post(
        "/app/plan/generate",
        headers=headers,
        json=_repro_payload(preview=True, leg_key="uda"),
    )
    assert preview_res.status_code == 200, preview_res.text
    preview_body = preview_res.json()
    assert preview_body["preview"] is True
    training_days = [d for d in preview_body["plan"]["days"] if d.get("day_type") != "rest"]
    assert {d["day"] for d in training_days} == {"Poniedziałek", "Środa", "Piątek", "Sobota"}

    with Session(engine) as session:
        user = session.get(UserDB, user_id)
        assert user is not None
        assert user.weekly_plan_json is None

    # 2. Save & activate (preview=False) must persist plan and return 200
    activate_res = client.post(
        "/app/plan/generate",
        headers=headers,
        json=_repro_payload(preview=False, leg_key="nogi"),
    )
    assert activate_res.status_code == 200, activate_res.text
    activate_body = activate_res.json()
    assert activate_body["preview"] is False
    assert activate_body["plan"]["plan_name"] == "Plan Inteligentny EVOLVE"

    with Session(engine) as session:
        user = session.get(UserDB, user_id)
        assert user is not None
        assert user.weekly_plan_json is not None
        saved_plan = user.get_dict("weekly_plan_json")
        saved_training_days = [d for d in saved_plan["days"] if d.get("day_type") != "rest"]
        assert {d["day"] for d in saved_training_days} == {"Poniedziałek", "Środa", "Piątek", "Sobota"}


def test_smart_plan_corrupt_json_fields_and_diagnostics_failure_do_not_500(monkeypatch):
    """Corrupt list JSON on UserDB and diagnostics trace failure must not cause HTTP 500."""
    user_id, headers = _seed_home_user(corrupt_json_fields=True)

    import app.plan.routes as plan_routes

    def _boom(*args, **kwargs):
        raise RuntimeError("simulated diagnostics failure")

    monkeypatch.setattr(plan_routes, "build_generation_trace", _boom)

    res = client.post(
        "/app/plan/generate",
        headers=headers,
        json=_repro_payload(preview=False),
    )
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "ok"


def test_smart_plan_validation_error_preserves_previous_plan():
    """Validation/generation failure must return 4xx and never overwrite existing active plan."""
    previous_plan = '{"plan_name":"Poprzedni Plan","days":[{"day":"Poniedziałek","day_type":"moderate","workout":{"exercises":[{"name":"Pompki","sets":3,"reps":"10"}]}}]}'
    user_id, headers = _seed_home_user(weekly_plan_json=previous_plan)

    # Invalid weekday triggers 422 validation error
    bad_day_payload = deepcopy(_repro_payload(preview=False))
    bad_day_payload["availability"]["days"] = ["NieistniejącyDzień"]
    res_422 = client.post("/app/plan/generate", headers=headers, json=bad_day_payload)
    assert res_422.status_code == 422

    # Equipment set lacking vertical_push exercises triggers 400 plan_validation error
    bad_equip_payload = deepcopy(_repro_payload(preview=False))
    bad_equip_payload["profile_overrides"]["available_equipment"] = ["gumy", "mata"]
    bad_equip_payload["profile_overrides"]["training_locations"][0]["equipment"] = ["gumy", "mata"]
    res_400 = client.post("/app/plan/generate", headers=headers, json=bad_equip_payload)
    assert res_400.status_code == 400

    with Session(engine) as session:
        user = session.get(UserDB, user_id)
        assert user is not None
        assert user.weekly_plan_json == previous_plan


def test_smart_plan_with_completed_session_today_serializes_started_at_iso8601():
    """Reproduce production 500: completed session inside rolling window has datetime started_at/completed_at."""
    user_id, headers = _seed_home_user()
    today = datetime.now().date()
    started = datetime(today.year, today.month, today.day, 10, 15, 30)
    completed = datetime(today.year, today.month, today.day, 11, 5, 45)

    with Session(engine) as session:
        ts = TrainingSessionDB(
            id=f"sess_{uuid.uuid4().hex[:8]}",
            user_id=user_id,
            session_date=today,
            status="completed",
            started_at=started,
            completed_at=completed,
            final_rpe=8,
            planned_snapshot_json='{"exercises":[{"exercise_key":"incline_dumbbell_press","name":"Wyciskanie hantli","sets":3,"reps":"8-12"}]}',
        )
        session.add(ts)
        session.add(
            TrainingSetResultDB(
                user_id=user_id,
                session_id=ts.id,
                exercise_key="incline_dumbbell_press",
                exercise_name="Wyciskanie hantli",
                set_number=1,
                actual_reps=10,
                actual_weight_kg=12.0,
                actual_rpe=8.0,
                completed=True,
            )
        )
        session.commit()

    # 1. Preview without activation must succeed and expose ISO 8601 started_at
    preview_res = client.post(
        "/app/plan/generate",
        headers=headers,
        json=_repro_payload(preview=True),
    )
    assert preview_res.status_code == 200, preview_res.text
    preview_completed = preview_res.json()["plan"]["rolling_plan"]["completed_sessions"]
    assert len(preview_completed) == 1
    assert preview_completed[0]["started_at"] == started.isoformat()
    assert preview_completed[0]["completed_at"] == completed.isoformat()

    with Session(engine) as session:
        user = session.get(UserDB, user_id)
        assert user is not None
        assert user.weekly_plan_json is None

    # 2. Activation (preview=False) must persist weekly_plan_json without TypeError/500
    activate_res = client.post(
        "/app/plan/generate",
        headers=headers,
        json=_repro_payload(preview=False),
    )
    assert activate_res.status_code == 200, activate_res.text

    # 3. Re-read via GET /app/plan/current and DB and verify started_at round-trip
    current_res = client.get("/app/plan/current", headers=headers)
    assert current_res.status_code == 200, current_res.text
    current_completed = current_res.json()["rolling_plan"]["completed_sessions"]
    assert len(current_completed) == 1
    assert datetime.fromisoformat(current_completed[0]["started_at"]) == started
    assert datetime.fromisoformat(current_completed[0]["completed_at"]) == completed
    assert date.fromisoformat(current_completed[0]["session_date"]) == today


def test_smart_plan_db_commit_error_preserves_previous_plan(monkeypatch):
    """If DB commit fails during activation, previous weekly_plan_json must remain intact."""
    previous_plan = '{"plan_name":"Zachowany Plan","days":[{"day":"Poniedziałek","day_type":"moderate","workout":{"exercises":[{"name":"Pompki","sets":3,"reps":"10"}]}}]}'
    user_id, headers = _seed_home_user(weekly_plan_json=previous_plan)

    original_commit = Session.commit

    def _failing_commit(self, *args, **kwargs):
        # Fail only on the final user commit that writes weekly_plan_json
        for obj in getattr(self, "dirty", ()):
            if isinstance(obj, UserDB):
                raise SQLAlchemyError("simulated DB failure")
        return original_commit(self, *args, **kwargs)

    monkeypatch.setattr(Session, "commit", _failing_commit)

    res = client.post(
        "/app/plan/generate",
        headers=headers,
        json=_repro_payload(preview=False),
    )
    assert res.status_code == 500
    assert res.json()["detail"] == "Database error - please try again later"

    monkeypatch.undo()
    with Session(engine) as session:
        user = session.get(UserDB, user_id)
        assert user is not None
        assert user.weekly_plan_json == previous_plan
