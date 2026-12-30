from __future__ import annotations

import uuid
from copy import deepcopy

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.auth.jwt_utils import create_access_token
from app.database import engine
from app.models import UserDB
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
