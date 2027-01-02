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
    assert len(drills) == 82
    ids = [d["id"] for d in drills]
    names = [d["name"].strip().lower() for d in drills]
    assert len(ids) == len(set(ids)), "Duplicate drill IDs in catalog"
    assert len(names) == len(set(names)), "Duplicate drill names in catalog"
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
        "bball_closeout_slide": "repetitions_timed",
        "bball_jump_stop_pivot": "repetitions",
        "bball_lane_agility": "timed",
        "bball_vertical_reach": "vertical_jump",
        "bball_live_finishing_read": "shooting_with_decisions",
    }
    expected_custom_extended = {
        "bball_shootoff_backboard": "shooting_sides",
        "bball_three_make_ten": "target_attempts",
        "bball_free_makes_before_miss": "streak",
        "bball_ball_handler_oneball": "distance_handling",
        "bball_reverse_contact": "shooting_with_turnovers",
        "bball_bounce_read": "passing_with_decisions",
        "bball_decision_three": "decisions",
        "bball_defense_slide_reaction": "defense_reaction",
        "bball_jump_range": "vertical_jump_stability",
    }
    by_id = {drill["id"]: drill for drill in drills}
    for drill_id, expected_type in {**expected_primary_15, **expected_custom_extended}.items():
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


def test_custom_metrics_json_storage_validation_and_legacy_compatibility():
    user_id, headers = _seed_user("Custom Metrics")

    # 1. Shooting sides (left/right separate)
    s1 = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers,
        json={"drill_id": "bball_shootoff_backboard"},
    )
    assert s1.status_code == 200
    sid1 = s1.json()["session"]["id"]

    # Contradictory left_made > left_attempts rejected
    bad_sides = client.post(
        f"/app/training/sessions/{sid1}/basketball-results",
        headers=headers,
        json={
            "drill_id": "bball_shootoff_backboard",
            "client_id": "sides-bad",
            "metrics": {"left_made": 6, "left_attempts": 5, "right_made": 4, "right_attempts": 5},
        },
    )
    assert bad_sides.status_code == 422

    ok_sides = client.post(
        f"/app/training/sessions/{sid1}/basketball-results",
        headers=headers,
        json={
            "drill_id": "bball_shootoff_backboard",
            "client_id": "sides-ok",
            "metrics": {"left_made": 4, "left_attempts": 5, "right_made": 3, "right_attempts": 5},
        },
    )
    assert ok_sides.status_code == 200, ok_sides.text
    assert ok_sides.json()["result"]["metrics"] == {
        "left_made": 4,
        "left_attempts": 5,
        "right_made": 3,
        "right_attempts": 5,
    }
    assert client.post(
        f"/app/training/sessions/{sid1}/complete", headers=headers, json={"final_rpe": 6, "notes": ""}
    ).status_code == 200

    # 2. Vertical jump with landing stability (range 1-5)
    s2 = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers,
        json={"drill_id": "bball_jump_range"},
    )
    assert s2.status_code == 200
    sid2 = s2.json()["session"]["id"]

    bad_stab = client.post(
        f"/app/training/sessions/{sid2}/basketball-results",
        headers=headers,
        json={
            "drill_id": "bball_jump_range",
            "client_id": "vj-stab-bad",
            "metrics": {"value": 58.0, "landing_stability": 9},
        },
    )
    assert bad_stab.status_code == 422

    ok_stab = client.post(
        f"/app/training/sessions/{sid2}/basketball-results",
        headers=headers,
        json={
            "drill_id": "bball_jump_range",
            "client_id": "vj-stab-ok",
            "metrics": {"value": 58.0, "landing_stability": 4},
        },
    )
    assert ok_stab.status_code == 200
    assert ok_stab.json()["result"]["value"] == 58.0
    assert ok_stab.json()["result"]["unit"] == "cm"
    assert ok_stab.json()["result"]["metrics"]["landing_stability"] == 4

    # 3. Legacy SportAttemptDB row without metrics_json serializes cleanly
    with Session(engine) as db:
        legacy_row = SportAttemptDB(
            user_id=user_id,
            category="Rzuty za 3 punkty",
            made=10,
            attempts=15,
            client_id="legacy-no-metrics-json",
        )
        db.add(legacy_row)
        db.commit()
        db.refresh(legacy_row)
        assert legacy_row.to_dict()["metrics"] == {}

    # 4. UI formatter wired in index.html
    html_text = Path("index.html").read_text(encoding="utf-8")
    assert "_formatBasketballAttemptSummary" in html_text


def test_basketball_result_summary_formatter_labels():
    import json
    import re
    import shutil
    import subprocess

    html_text = Path("index.html").read_text(encoding="utf-8")
    match = re.search(
        r"window\._formatBasketballAttemptSummary = function \(r\) \{.*?\n    \};",
        html_text,
        re.DOTALL,
    )
    assert match is not None, "_formatBasketballAttemptSummary not found in index.html"
    fn_src = match.group(0)

    import shutil
    import subprocess
    node_bin = shutil.which("node")
    assert node_bin is not None, "node is required to test JS formatter"

    cases = [
        (
            {"result_type": "passing", "made": 14, "attempts": 16, "rpe": 6},
            "14/16 celnych podań · RPE 6",
        ),
        (
            {
                "result_type": "passing_with_decisions",
                "made": 12,
                "attempts": 15,
                "metrics": {"correct_decisions": 10, "decision_attempts": 12},
            },
            "12/15 celnych podań · Decyzje: 10/12",
        ),
        (
            {"result_type": "defense_reaction", "made": 12, "errors": 1},
            "Poprawne reakcje/obroty: 12 · 1 błędów",
        ),
        (
            {"result_type": "defense_reaction", "made": 9, "attempts": 10, "errors": 0},
            "9/10 poprawnych reakcji/obrotów · 0 błędów",
        ),
        (
            {"result_type": "shooting", "made": 18, "attempts": 25},
            "18/25 trafień",
        ),
        (
            {"result_type": "repetitions_timed", "made": 8, "attempts": 10, "time_seconds": 18.4},
            "8/10 powt. · 18.4 s",
        ),
        (
            {"result_type": "vertical_jump_stability", "value": 60, "unit": "cm", "metrics": {"landing_stability": 4}},
            "60 cm · Stabilność: 4/5",
        ),
        (
            {"result_type": "target_attempts", "attempts": 16, "metrics": {"attempts": 16}},
            "Próby do 10 trafień: 16",
        ),
        (
            {"result_type": "streak", "metrics": {"best_streak": 14}},
            "Najdłuższa seria: 14",
        ),
        (
            {"result_type": "decisions", "made": 8, "attempts": 12, "metrics": {"correct_decisions": 9}},
            "Decyzje: 9/12 · Wykonania: 8",
        ),
        (
            {
                "result_type": "shooting_sides",
                "metrics": {"left_made": 4, "left_attempts": 5, "right_made": 3, "right_attempts": 5},
            },
            "L: 4/5 · P: 3/5",
        ),
        (None, "Zapisano wynik"),
    ]

    script = (
        "const window = {};\n"
        + fn_src
        + "\nconst cases = "
        + json.dumps(cases, ensure_ascii=False)
        + ";\n"
        "for (const [input, expected] of cases) {\n"
        "  const actual = window._formatBasketballAttemptSummary(input);\n"
        "  if (actual !== expected) {\n"
        "    console.error(JSON.stringify({ input, expected, actual }));\n"
        "    process.exit(1);\n"
        "  }\n"
        "}\n"
        "console.log('OK', cases.length);\n"
    )
    proc = subprocess.run([node_bin, "-e", script], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"JS formatter mismatch: {proc.stdout} {proc.stderr}"
    assert f"OK {len(cases)}" in proc.stdout


def test_basketball_session_lifecycle_active_resume_cancel_and_plan_link():
    """Verify active basketball session discovery, resume, empty-session cancel, data-loss guard, and dev-plan link."""
    _, headers = _seed_user("Lifecycle")
    drills = list_basketball_drills()
    drill_a = next(d for d in drills if d["result_type"] == "ball_handling")
    drill_b = next(d for d in drills if d["result_type"] == "shooting")

    # 1. Initially no active basketball session
    empty_active = client.get("/app/training/sessions/basketball/active", headers=headers)
    assert empty_active.status_code == 200
    assert empty_active.json() == {"has_active": False, "session": None}

    # 2. Start drill A (e.g. user closes modal without logging) -> active endpoint exposes it
    start_a = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers,
        json={"drill_id": drill_a["id"]},
    )
    assert start_a.status_code == 200
    sess_a_id = start_a.json()["session"]["id"]

    active_res = client.get("/app/training/sessions/basketball/active", headers=headers)
    assert active_res.status_code == 200
    assert active_res.json()["has_active"] is True
    assert active_res.json()["session"]["id"] == sess_a_id
    assert active_res.json()["session"]["drill_results"] == []

    # Starting another drill B while A is active is blocked, but resuming A works
    blocked_b = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers,
        json={"drill_id": drill_b["id"]},
    )
    assert blocked_b.status_code == 409

    resumed_a = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers,
        json={"drill_id": drill_a["id"]},
    )
    assert resumed_a.status_code == 200
    assert resumed_a.json()["status"] == "resumed"
    assert resumed_a.json()["session"]["id"] == sess_a_id

    # 3. Cancel empty session A -> succeeds and allows starting drill B linked to development plan
    cancel_a = client.post(f"/app/training/sessions/{sess_a_id}/cancel", headers=headers)
    assert cancel_a.status_code == 200
    assert cancel_a.json()["status"] == "cancelled"

    assert client.get("/app/training/sessions/basketball/active", headers=headers).json()["has_active"] is False

    plan_res = client.post("/app/basketball/development-plan/generate", headers=headers, json={})
    assert plan_res.status_code == 200
    dev_plan = plan_res.json()["development_plan"]
    planned_item = next(it for it in dev_plan["plan"]["weekly_schedule"] if it.get("drills"))
    planned_drill = planned_item["drills"][0]

    start_b = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers,
        json={
            "drill_id": planned_drill["drill_id"],
            "development_plan_id": dev_plan["id"],
            "scheduled_activity_id": planned_item["activity_id"],
            "scheduled_day": planned_item["day"],
            "scheduled_title": planned_item["title"],
        },
    )
    assert start_b.status_code == 200
    sess_b_id = start_b.json()["session"]["id"]

    # Log a valid result on session B -> cancel must now be blocked (409) to preserve data
    b_drill = next(d for d in drills if d["id"] == planned_drill["drill_id"])
    b_fields = (b_drill.get("result_schema") or {}).get("fields") or []
    metrics_b = {}
    for f in b_fields:
        if f["name"] == "attempts":
            metrics_b["attempts"] = 20
        elif f["name"] == "made":
            metrics_b["made"] = 14
        elif f.get("type") == "int":
            metrics_b[f["name"]] = int(f.get("min") or 5)
        elif f.get("type") == "float":
            metrics_b[f["name"]] = float(f.get("min") or 12.0)
    if not metrics_b:
        metrics_b = {"duration_seconds": 120}

    logged_b = client.post(
        f"/app/training/sessions/{sess_b_id}/basketball-results",
        headers=headers,
        json={"drill_id": planned_drill["drill_id"], "client_id": "life-b-1", "metrics": metrics_b},
    )
    assert logged_b.status_code == 200

    cancel_blocked = client.post(f"/app/training/sessions/{sess_b_id}/cancel", headers=headers)
    assert cancel_blocked.status_code == 409

    # Completing B preserves results, clears active banner, and updates development plan execution
    comp_b = client.post(
        f"/app/training/sessions/{sess_b_id}/complete",
        headers=headers,
        json={"final_rpe": 7, "notes": "Ukończono po wznowieniu"},
    )
    assert comp_b.status_code == 200
    assert client.get("/app/training/sessions/basketball/active", headers=headers).json()["has_active"] is False

    after_plan = client.get("/app/basketball/development-plan", headers=headers).json()["development_plan"]
    assert planned_item["activity_id"] in after_plan["execution"]["completed_activity_ids"]
    assert after_plan["execution"]["completed_sessions"] == 1


def test_ball_handling_reps_errors_time_and_no_artificial_accuracy():
    """Ball handling supports reps+errors+time, and never fabricates 0% or 0-attempt denominators."""
    _, headers = _seed_user("CrossoverMetrics")
    crossover = next(d for d in list_basketball_drills() if d["id"] == "bball_stationary_crossover")
    assert crossover["result_type"] == "ball_handling"
    field_names = [f["name"] for f in crossover["result_schema"]["fields"]]
    assert field_names == ["attempts", "errors", "time_seconds"]

    # Case 1: Crossover logged with 24.5s and 2 errors (no attempts) -> no artificial 0% in analytics or UI
    s1 = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers,
        json={"drill_id": crossover["id"]},
    ).json()["session"]["id"]
    r1 = client.post(
        f"/app/training/sessions/{s1}/basketball-results",
        headers=headers,
        json={
            "drill_id": crossover["id"],
            "client_id": "cross-time-err",
            "metrics": {"time_seconds": 24.5, "errors": 2},
        },
    )
    assert r1.status_code == 200
    assert r1.json()["result"]["time_seconds"] == 24.5
    assert r1.json()["result"]["errors"] == 2
    assert r1.json()["result"]["attempts"] is None
    client.post(f"/app/training/sessions/{s1}/complete", headers=headers, json={"final_rpe": 6, "notes": ""})

    # Case 2: Ball handling logged with reps + errors + time
    s2 = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers,
        json={"drill_id": crossover["id"]},
    ).json()["session"]["id"]
    r2 = client.post(
        f"/app/training/sessions/{s2}/basketball-results",
        headers=headers,
        json={
            "drill_id": crossover["id"],
            "client_id": "cross-reps-err-time",
            "metrics": {"attempts": 30, "errors": 2, "time_seconds": 21.0},
        },
    )
    assert r2.status_code == 200
    assert r2.json()["result"]["attempts"] == 30
    assert r2.json()["result"]["errors"] == 2
    assert r2.json()["result"]["time_seconds"] == 21.0
    client.post(f"/app/training/sessions/{s2}/complete", headers=headers, json={"final_rpe": 6, "notes": ""})

    analytics = client.get("/app/basketball/analytics", headers=headers).json()
    drills_list = analytics["drills"].get("drills", []) if isinstance(analytics["drills"], dict) else analytics["drills"]
    cross_group = next(d for d in drills_list if d["drill_id"] == crossover["id"])
    for hist_item in cross_group["history"]:
        assert hist_item["accuracy_pct"] is None

    # Verify JS formatter and history/logs rendering never show "0%" or "/ 0" for time+errors ball handling
    html = Path("index.html").read_text(encoding="utf-8")
    assert "evolveRenderActiveBasketballBanner" in html
    assert "/app/training/sessions/basketball/active" in html
    assert "/cancel" in html
    assert "brak podstawy do %" in html

    import shutil
    import subprocess
    node_bin = shutil.which("node")
    if node_bin:
        start_marker = "window._formatBasketballAttemptSummary = function (r) {"
        start = html.index(start_marker)
        end = html.index("    window.evolveFetchActiveBasketballSession", start)
        fn_src = html[start:end].strip()
        script = (
            "const window = {};\n"
            + fn_src
            + "\nconst s = window._formatBasketballAttemptSummary({result_type:'ball_handling', time_seconds:24.5, errors:2});"
            + "\nif (s.includes('0%') || s.includes('/0') || !s.includes('24.5 s') || !s.includes('2 błędów')) { console.error(s); process.exit(1); }"
            + "\nconst s2 = window._formatBasketballAttemptSummary({result_type:'ball_handling', attempts:30, errors:2, time_seconds:21.0});"
            + "\nif (!s2.includes('30 powt.') || !s2.includes('21 s') || !s2.includes('2 błędów')) { console.error(s2); process.exit(1); }"
            + "\nconsole.log('OK');\n"
        )
        proc = subprocess.run([node_bin, "-e", script], capture_output=True, text=True, check=False)
        assert proc.returncode == 0, f"JS formatter failed: {proc.stdout} {proc.stderr}"


def test_new_drills_and_per_drill_measurement_spots():
    drills = list_basketball_drills()
    by_id = {d["id"]: d for d in drills}

    expected_new_ids = [
        "bball_midrange_catch_shoot_five_spots",
        "bball_three_pullup",
        "bball_pullup_change_direction",
        "bball_midrange_stepback_fade",
        "bball_game_shot_change_direction_spin",
        "bball_screen_curl_flare_shoot",
        "bball_spin_finish",
        "bball_pump_fake_step_through",
        "bball_one_step_layup",
        "bball_reverse_mikan",
        "bball_two_foot_reverse_finish",
        "bball_gather_simulated_contact_finish",
        "bball_right_corner_drive_spin_finish",
        "bball_left_wing_rip_layup",
        "bball_stationary_pound_dribble",
        "bball_low_high_dribble",
        "bball_moving_crossover",
        "bball_stationary_twin_cross",
        "bball_hop_and_dribble",
        "bball_twin_between_the_legs",
        "bball_moving_behind_between_combo",
    ]
    for did in expected_new_ids:
        assert did in by_id, f"Missing new drill {did}"
        d = by_id[did]
        assert d["participant_uncertainty"] is False
        assert d["goal"]
        assert len(d["execution"]) >= 3
        assert d["easier_variant"]
        assert d["harder_variant"]
        assert d["progression"]

    assert [s["spot_id"] for s in by_id["bball_midrange_catch_shoot_five_spots"]["result_schema"]["spots"]] == [
        "left_corner", "left_45", "center", "right_45", "right_corner"
    ]
    assert [s["spot_id"] for s in by_id["bball_catch_shoot_corner"]["result_schema"]["spots"]] == [
        "left_corner", "right_corner"
    ]
    assert [s["spot_id"] for s in by_id["bball_three_point_five_spots"]["result_schema"]["spots"]] == [
        "left_corner", "left_wing", "top", "right_wing", "right_corner"
    ]
    assert [s["spot_id"] for s in by_id["bball_three_pullup"]["result_schema"]["spots"]] == [
        "left_wing", "top", "right_wing"
    ]
    assert by_id["bball_free_throw_routine"]["result_schema"]["spots"] == []


def test_optional_spot_breakdown_persistence_validation_history_and_isolation():
    user_a, headers_a = _seed_user("Shooter A")
    _, headers_b = _seed_user("Shooter B")

    # 1. Spot-enabled drill: overall-only result still works
    s_overall = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers_a,
        json={"drill_id": "bball_midrange_catch_shoot_five_spots"},
    ).json()["session"]["id"]

    res_overall = client.post(
        f"/app/training/sessions/{s_overall}/basketball-results",
        headers=headers_a,
        json={
            "drill_id": "bball_midrange_catch_shoot_five_spots",
            "client_id": "mid5-overall-only",
            "metrics": {"made": 17, "attempts": 25},
        },
    )
    assert res_overall.status_code == 200, res_overall.text
    assert res_overall.json()["result"]["made"] == 17
    assert res_overall.json()["result"]["attempts"] == 25
    assert "spots" not in res_overall.json()["result"]["metrics"]

    # 2. Validation blocks impossible spot results & sum mismatches
    bad_spot_made = client.post(
        f"/app/training/sessions/{s_overall}/basketball-results",
        headers=headers_a,
        json={
            "drill_id": "bball_midrange_catch_shoot_five_spots",
            "client_id": "mid5-bad-spot-made",
            "metrics": {"made": 6, "attempts": 5},
            "spots": [{"spot_id": "left_corner", "made": 6, "attempts": 5}],
        },
    )
    assert bad_spot_made.status_code == 422

    bad_sum = client.post(
        f"/app/training/sessions/{s_overall}/basketball-results",
        headers=headers_a,
        json={
            "drill_id": "bball_midrange_catch_shoot_five_spots",
            "client_id": "mid5-bad-sum",
            "metrics": {"made": 10, "attempts": 10},
            "spots": [
                {"spot_id": "left_corner", "made": 3, "attempts": 5},
                {"spot_id": "right_corner", "made": 4, "attempts": 5},
            ],
        },
    )
    assert bad_sum.status_code == 422

    bad_unknown_spot = client.post(
        f"/app/training/sessions/{s_overall}/basketball-results",
        headers=headers_a,
        json={
            "drill_id": "bball_midrange_catch_shoot_five_spots",
            "client_id": "mid5-bad-unknown",
            "spots": [{"spot_id": "half_court", "made": 1, "attempts": 2}],
        },
    )
    assert bad_unknown_spot.status_code == 422

    # 3. Valid detailed spot breakdown persists and matches totals
    res_spots = client.post(
        f"/app/training/sessions/{s_overall}/basketball-results",
        headers=headers_a,
        json={
            "drill_id": "bball_midrange_catch_shoot_five_spots",
            "client_id": "mid5-with-spots",
            "metrics": {"made": 18, "attempts": 25},
            "spots": [
                {"spot_id": "left_corner", "made": 4, "attempts": 5},
                {"spot_id": "left_45", "made": 3, "attempts": 5},
                {"spot_id": "center", "made": 5, "attempts": 5},
                {"spot_id": "right_45", "made": 3, "attempts": 5},
                {"spot_id": "right_corner", "made": 3, "attempts": 5},
            ],
            "rpe": 7,
            "notes": "Stabilny rytm",
        },
    )
    assert res_spots.status_code == 200, res_spots.text
    saved = res_spots.json()["result"]
    assert saved["made"] == 18
    assert saved["attempts"] == 25
    assert len(saved["metrics"]["spots"]) == 5
    assert saved["metrics"]["spots"][2]["spot_id"] == "center"
    assert saved["metrics"]["spots"][2]["made"] == 5

    # Complete session and verify history + sport attempts + analytics
    done = client.post(
        f"/app/training/sessions/{s_overall}/complete",
        headers=headers_a,
        json={"final_rpe": 7, "notes": "Dobra sesja"},
    )
    assert done.status_code == 200

    hist = client.get(f"/app/training/sessions/history/{s_overall}", headers=headers_a)
    assert hist.status_code == 200
    hist_results = hist.json()["drill_results"]
    assert len(hist_results) == 2
    assert len(hist_results[1]["metrics"]["spots"]) == 5

    attempts_a = client.get("/app/sport/attempts", headers=headers_a).json()["attempts"]
    assert any(a.get("client_id") == "mid5-with-spots" and len(a["metrics"]["spots"]) == 5 for a in attempts_a)

    analytics_a = client.get("/app/basketball/analytics", headers=headers_a).json()
    drills_list = analytics_a["drills"]["drills"]
    mid5_group = next(d for d in drills_list if d["drill_id"] == "bball_midrange_catch_shoot_five_spots")
    center_spot = next(s for s in mid5_group["spot_totals"] if s["spot_id"] == "center")
    assert center_spot["made"] == 5 and center_spot["attempts"] == 5 and center_spot["pct"] == 100.0

    # 4. User B isolation
    assert client.get(f"/app/training/sessions/history/{s_overall}", headers=headers_b).status_code == 404
    assert client.get("/app/sport/attempts", headers=headers_b).json()["attempts"] == []

    # 5. Free throws drill rejects spot breakdown
    s_ft = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers_a,
        json={"drill_id": "bball_free_throw_routine"},
    ).json()["session"]["id"]
    bad_ft_spots = client.post(
        f"/app/training/sessions/{s_ft}/basketball-results",
        headers=headers_a,
        json={
            "drill_id": "bball_free_throw_routine",
            "client_id": "ft-with-spots",
            "metrics": {"made": 8, "attempts": 10},
            "spots": [{"spot_id": "center", "made": 8, "attempts": 10}],
        },
    )
    assert bad_ft_spots.status_code == 422

    # 6. Legacy SportAttemptDB without spots still works cleanly
    with Session(engine) as db:
        db.add(SportAttemptDB(
            user_id=user_a,
            drill_id="bball_catch_shoot_corner",
            result_type="shooting",
            category="Catch and shoot",
            made=12,
            attempts=20,
            metrics_json=None,
            drill_name="Catch and shoot za 3 z narożników",
            client_id="legacy-no-spots-row",
        ))
        db.commit()
    attempts_after_legacy = client.get("/app/sport/attempts", headers=headers_a).json()["attempts"]
    legacy_item = next(a for a in attempts_after_legacy if a["client_id"] == "legacy-no-spots-row")
    assert legacy_item["made"] == 12
    assert legacy_item["metrics"] == {}


