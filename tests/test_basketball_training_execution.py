from __future__ import annotations

import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.auth.jwt_utils import create_access_token
from app.database import engine
from app.models import ExerciseResultDB, SportAttemptDB, TrainingSessionDB, UserDB
from app.sports.drills import get_basketball_drill, list_basketball_drills
from main import app


client = TestClient(app)


def _seed_user(name: str = "Alex Example") -> tuple[str, dict[str, str]]:
    user_id = str(uuid.uuid4())
    with Session(engine) as session:
        user = UserDB(
            id=user_id,
            user_key=f"test-bball-exec:{user_id}",
            email=f"{user_id}@example.com",
            hashed_password="not-used",
            is_active=True,
            token_version=1,
            name=name,
            age=16,
            gender="M",
            height=180,
            weight=72,
            sport="koszykówka",
            basketball_position="PG",
        )
        session.add(user)
        session.commit()
    token = create_access_token(
        user_id=user_id, email=f"{user_id}@example.com", role="free_user", token_version=1
    )
    return user_id, {"Authorization": f"Bearer {token}"}


def test_canonical_drills_have_explicit_result_types_and_schemas():
    drills = list_basketball_drills()
    assert len(drills) == 61
    expected_primary_15 = {
        "bball_three_point_five_spots": "shooting",
        "bball_free_throw_routine": "shooting",
        "bball_midrange_pullup": "shooting",
        "bball_catch_shoot_corner": "shooting",
        "bball_floater_contact": "shooting",
        "bball_stationary_crossover": "ball_handling",
        "bball_hesitation_cone": "ball_handling",
        "bball_mikan_finish": "shooting",
        "bball_eurostep_finish": "shooting",
        "bball_outlet_pass_decision": "passing",
        "bball_closeout_slide": "timed",
        "bball_jump_stop_pivot": "repetitions",
        "bball_lane_agility": "timed",
        "bball_vertical_reach": "vertical_jump",
        "bball_live_finishing_read": "shooting",
    }
    by_id = {drill["id"]: drill for drill in drills}
    for drill_id, expected_type in expected_primary_15.items():
        assert by_id[drill_id]["result_type"] == expected_type
        assert by_id[drill_id]["result_schema"]["result_type"] == expected_type

    for drill in drills:
        assert drill["id"]
        schema = drill["result_schema"]
        assert schema["result_type"] == drill["result_type"]
        assert isinstance(schema["fields"], list) and len(schema["fields"]) >= 1
        for field in schema["fields"]:
            assert {"name", "label", "type", "unit", "required"}.issubset(field.keys())


def test_basketball_session_lifecycle_typed_results_idempotency_and_history():
    user_id, headers = _seed_user()
    _, other_headers = _seed_user("Other Player")

    # 1. Start shooting drill session
    drill_id = "bball_three_point_five_spots"
    drill = get_basketball_drill(drill_id)
    assert drill is not None and drill["result_type"] == "shooting"

    started = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers,
        json={"drill_id": drill_id},
    )
    assert started.status_code == 200, started.text
    start_body = started.json()
    assert start_body["status"] == "started"
    session_id = start_body["session"]["id"]
    assert start_body["session"]["session_type"] == "basketball"
    assert start_body["session"]["planned"]["drill"]["id"] == drill_id

    # Resuming same drill returns existing active session
    resumed = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers,
        json={"drill_id": drill_id},
    )
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "resumed"
    assert resumed.json()["session"]["id"] == session_id

    # Cannot complete empty basketball session
    empty_complete = client.post(
        f"/app/training/sessions/{session_id}/complete",
        headers=headers,
        json={"final_rpe": 7, "notes": ""},
    )
    assert empty_complete.status_code == 422

    # Invalid made > attempts rejected
    invalid = client.post(
        f"/app/training/sessions/{session_id}/basketball-results",
        headers=headers,
        json={
            "drill_id": drill_id,
            "client_id": "shot-invalid-1",
            "made": 30,
            "attempts": 25,
        },
    )
    assert invalid.status_code == 422

    # Log shooting result with idempotent client_id
    payload = {
        "drill_id": drill_id,
        "client_id": "shot-1",
        "made": 18,
        "attempts": 25,
        "rpe": 7,
        "notes": "Stabilny rytm z narożników",
    }
    logged = client.post(
        f"/app/training/sessions/{session_id}/basketball-results",
        headers=headers,
        json=payload,
    )
    assert logged.status_code == 200, logged.text
    assert logged.json()["idempotent"] is False
    assert logged.json()["result"]["made"] == 18
    assert logged.json()["result"]["attempts"] == 25

    # Repeat same client_id -> idempotent, no duplicate
    retried = client.post(
        f"/app/training/sessions/{session_id}/basketball-results",
        headers=headers,
        json=payload,
    )
    assert retried.status_code == 200
    assert retried.json()["idempotent"] is True

    # Other user cannot access or mutate session
    assert client.get(f"/app/training/sessions/{session_id}", headers=other_headers).status_code == 404
    assert client.post(
        f"/app/training/sessions/{session_id}/basketball-results",
        headers=other_headers,
        json={**payload, "client_id": "other-user-attempt"},
    ).status_code == 404
    assert client.post(
        f"/app/training/sessions/{session_id}/complete",
        headers=other_headers,
        json={"final_rpe": 6, "notes": ""},
    ).status_code == 404

    # Complete session
    completed = client.post(
        f"/app/training/sessions/{session_id}/complete",
        headers=headers,
        json={"final_rpe": 7, "notes": "Dobra sesja rzutowa"},
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "completed"
    assert len(completed.json()["session"]["drill_results"]) == 1

    # Verify no strength ExerciseResultDB was created and only 1 SportAttemptDB row exists
    with Session(engine) as db:
        attempts = db.exec(
            select(SportAttemptDB).where(SportAttemptDB.session_id == session_id)
        ).all()
        assert len(attempts) == 1
        assert attempts[0].user_id == user_id
        assert attempts[0].drill_id == drill_id
        strength_results = db.exec(
            select(ExerciseResultDB).where(ExerciseResultDB.source_session_id == session_id)
        ).all()
        assert strength_results == []

    # History shows basketball session for owner and not for other user
    history = client.get("/app/training/sessions/history", headers=headers)
    assert history.status_code == 200
    sessions = history.json()["sessions"]
    assert len(sessions) >= 1
    bball_hist = next(item for item in sessions if item["session_id"] == session_id)
    assert bball_hist["session_type"] == "basketball"
    assert drill["name"] in bball_hist["exercises"]
    assert bball_hist["completed_sets"] == 1
    assert len(bball_hist["drill_results"]) == 1

    detail = client.get(f"/app/training/sessions/history/{session_id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["session_type"] == "basketball"
    assert detail.json()["drill_results"][0]["made"] == 18

    assert client.get("/app/training/sessions/history", headers=other_headers).json()["sessions"] == []


def test_basketball_ball_handling_and_incomplete_timed_results():
    _, headers = _seed_user("Handler")
    bh_drill = next(d for d in list_basketball_drills() if d["result_type"] == "ball_handling")

    started = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers,
        json={"drill_id": bh_drill["id"]},
    )
    assert started.status_code == 200, started.text
    session_id = started.json()["session"]["id"]

    # Log time_seconds without errors (incomplete result preserved without inventing 0)
    logged = client.post(
        f"/app/training/sessions/{session_id}/basketball-results",
        headers=headers,
        json={
            "drill_id": bh_drill["id"],
            "client_id": "bh-1",
            "time_seconds": 24.5,
            "rpe": 6,
            "notes": "Kontrola lewą ręką",
        },
    )
    assert logged.status_code == 200, logged.text
    res = logged.json()["result"]
    assert res["result_type"] == "ball_handling"
    assert res["time_seconds"] == 24.5
    assert res["errors"] is None
    assert res["made"] is None

    completed = client.post(
        f"/app/training/sessions/{session_id}/complete",
        headers=headers,
        json={"final_rpe": 6, "notes": ""},
    )
    assert completed.status_code == 200
    assert completed.json()["status"] == "completed"


def test_basketball_execution_ui_wiring_in_index_html():
    html_text = Path("index.html").read_text(encoding="utf-8")
    assert 'data-basketball-action="start"' in html_text
    assert "window.evolveStartBasketballDrill" in html_text
    assert "/app/training/sessions/basketball/start" in html_text
    assert "/basketball-results" in html_text
    assert "evolveBasketballExecutionModal" in html_text
    assert "dData.session_type === 'basketball'" in html_text
    assert "data-bball-field=" in html_text
    assert "schemaFields.map" in html_text


def test_basketball_schema_validation_rejects_mismatched_and_missing_required_metrics():
    _, headers = _seed_user("Validator")

    # 1. Passing drill (bball_outlet_pass_decision)
    start_pass = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers,
        json={"drill_id": "bball_outlet_pass_decision"},
    )
    assert start_pass.status_code == 200
    pass_sid = start_pass.json()["session"]["id"]

    # Reject time_seconds on passing drill
    bad_metric = client.post(
        f"/app/training/sessions/{pass_sid}/basketball-results",
        headers=headers,
        json={"drill_id": "bball_outlet_pass_decision", "client_id": "p-bad", "time_seconds": 12.0},
    )
    assert bad_metric.status_code == 422

    # Valid passing log + complete
    ok_pass = client.post(
        f"/app/training/sessions/{pass_sid}/basketball-results",
        headers=headers,
        json={"drill_id": "bball_outlet_pass_decision", "client_id": "p-ok", "made": 14, "attempts": 16},
    )
    assert ok_pass.status_code == 200
    assert ok_pass.json()["result"]["result_type"] == "passing"
    assert client.post(
        f"/app/training/sessions/{pass_sid}/complete", headers=headers, json={"final_rpe": 6, "notes": ""}
    ).status_code == 200

    # 2. Vertical jump drill (bball_vertical_reach)
    start_vj = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers,
        json={"drill_id": "bball_vertical_reach"},
    )
    assert start_vj.status_code == 200
    vj_sid = start_vj.json()["session"]["id"]

    # Reject shooting fields on vertical_jump drill
    bad_vj = client.post(
        f"/app/training/sessions/{vj_sid}/basketball-results",
        headers=headers,
        json={"drill_id": "bball_vertical_reach", "client_id": "vj-bad", "made": 5, "attempts": 10},
    )
    assert bad_vj.status_code == 422

    # Valid vertical_jump log -> unit defaults to "cm"
    ok_vj = client.post(
        f"/app/training/sessions/{vj_sid}/basketball-results",
        headers=headers,
        json={"drill_id": "bball_vertical_reach", "client_id": "vj-ok", "value": 63.5},
    )
    assert ok_vj.status_code == 200
    assert ok_vj.json()["result"]["result_type"] == "vertical_jump"
    assert ok_vj.json()["result"]["value"] == 63.5
    assert ok_vj.json()["result"]["unit"] == "cm"
    assert ok_vj.json()["result"]["errors"] is None
