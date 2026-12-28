from datetime import date
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from main import app


def _create_user(client: TestClient, prefix: str) -> tuple[str, dict[str, str]]:
    suffix = uuid4().hex[:8]
    response = client.post(
        "/auth/register",
        json={
            "email": f"{prefix}-{suffix}@example.com",
            "password": "SecurePassword123",
            "nickname": f"{prefix}_{suffix}",
            "name": "Player",
            "age": 22,
            "height": 188.0,
            "weight": 82.0,
            "target_weight": 82.0,
        },
    )
    assert response.status_code in (200, 201), response.text
    data = response.json()
    return data.get("user_id", suffix), {"Authorization": f"Bearer {data['access_token']}"}


def test_derived_insights_never_invent_conclusions_and_update_on_add_delete():
    client = TestClient(app)
    _, headers = _create_user(client, "insights")

    # 1. No data -> insufficient_data, no strengths or development_areas
    empty_res = client.get("/app/sport/ratings", headers=headers)
    assert empty_res.status_code == 200
    empty_insights = empty_res.json()["insights"]
    assert empty_insights["status"] == "insufficient_data"
    assert empty_insights["strengths"] == []
    assert empty_insights["development_areas"] == []
    assert len(empty_insights["insufficient_data"]) > 0

    # 2. Insufficient sample (< 20) + uncalibrated jump -> still no invented conclusions
    today_iso = date.today().isoformat()
    small_res = client.post(
        "/app/sport/attempt",
        headers=headers,
        json={
            "date": today_iso,
            "source": "manual",
            "category": "three",
            "made": 1,
            "attempts": 5,
            "client_id": f"small-{uuid4().hex}",
        },
    )
    assert small_res.status_code == 200
    jump_res = client.post(
        "/app/sport/attempt",
        headers=headers,
        json={
            "date": today_iso,
            "source": "test",
            "category": "jump",
            "value": 55.0,
            "unit": "cm",
            "client_id": f"jump-{uuid4().hex}",
        },
    )
    assert jump_res.status_code == 200

    after_small = client.get("/app/sport/ratings", headers=headers).json()["insights"]
    assert after_small["strengths"] == []
    assert after_small["development_areas"] == []

    # 3. Set position PG and log reliable strength (free throws) & priority (three-pointers)
    prof_res = client.put(
        "/app/basketball/profile",
        headers=headers,
        json={"primary_position": "PG", "dominant_hand": "right", "team": "Evolve BC"},
    )
    assert prof_res.status_code == 200

    ft_res = client.post(
        "/app/sport/attempt",
        headers=headers,
        json={
            "date": today_iso,
            "source": "manual",
            "category": "free",
            "made": 23,
            "attempts": 25,
            "client_id": f"ft-{uuid4().hex}",
        },
    )
    assert ft_res.status_code == 200
    ft_id = ft_res.json()["attempt"]["id"]

    three_res = client.post(
        "/app/sport/attempt",
        headers=headers,
        json={
            "date": today_iso,
            "source": "manual",
            "category": "three",
            "made": 4,
            "attempts": 20,
            "client_id": f"three-{uuid4().hex}",
        },
    )
    assert three_res.status_code == 200

    full_insights = client.get("/app/sport/ratings", headers=headers).json()["insights"]
    assert full_insights["status"] == "limited"
    assert full_insights["position_note"] == "Uwzględniono priorytety dla pozycji PG."
    assert [s["category"] for s in full_insights["strengths"]] == ["free"]
    assert "23/25" in full_insights["strengths"][0]["evidence"]
    assert [d["category"] for d in full_insights["development_areas"]] == ["three"]
    assert full_insights["development_areas"][0]["suggested_goal"]["metric_key"] == "sport_skill_rating"
    assert full_insights["development_areas"][0]["suggested_goal"]["skill_category"] == "three"

    # 4. Delete free-throw attempt -> strength disappears immediately
    del_res = client.delete(f"/app/sport/attempt/{ft_id}", headers=headers)
    assert del_res.status_code == 200
    after_delete = client.get("/app/sport/ratings", headers=headers).json()["insights"]
    assert after_delete["strengths"] == []
    assert [d["category"] for d in after_delete["development_areas"]] == ["three"]


def test_basketball_goals_crud_assessment_progress_and_isolation():
    client = TestClient(app)
    _, headers_a = _create_user(client, "goala")
    _, headers_b = _create_user(client, "goalb")
    today_iso = date.today().isoformat()

    # Invalid target (> 100) for sport_skill_rating is rejected
    bad_goal = client.post(
        "/app/goals",
        headers=headers_a,
        json={
            "goal_type": "basketball",
            "title": "Niemożliwy cel",
            "metric_key": "sport_skill_rating",
            "target_value": 150,
            "metadata": {"skill_category": "three"},
        },
    )
    assert bad_goal.status_code == 422

    # Create valid basketball goal linked to Part 1 three-point rating
    create_res = client.post(
        "/app/goals",
        headers=headers_a,
        json={
            "goal_type": "basketball",
            "title": "Poprawić rzut za 3",
            "metric_key": "sport_skill_rating",
            "baseline_value": 30.0,
            "target_value": 75.0,
            "target_date": today_iso,
            "metadata": {"skill_category": "three", "origin": "insight"},
        },
    )
    assert create_res.status_code == 200
    goal_id = create_res.json()["id"]

    # Before 20 attempts, progress has no invented current_value
    prog_empty = client.get(f"/app/goals/{goal_id}/progress", headers=headers_a)
    assert prog_empty.status_code == 200
    assert prog_empty.json()["current_value"] is None

    # Log 25 three-point attempts (10/25 = 40% -> contextual rating > 75)
    attempt_res = client.post(
        "/app/sport/attempt",
        headers=headers_a,
        json={
            "date": today_iso,
            "source": "manual",
            "category": "three",
            "made": 10,
            "attempts": 25,
            "client_id": f"three-goal-{uuid4().hex}",
        },
    )
    assert attempt_res.status_code == 200

    prog_after = client.get(f"/app/goals/{goal_id}/progress", headers=headers_a)
    assert prog_after.status_code == 200
    assert prog_after.json()["current_value"] is not None
    assert prog_after.json()["progress_pct"] > 0

    # Edit goal title and target
    patch_res = client.patch(
        f"/app/goals/{goal_id}",
        headers=headers_a,
        json={"title": "Rzut za 3 — 80 pkt", "target_value": 80.0},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["title"] == "Rzut za 3 — 80 pkt"

    # User B cannot access, edit, delete, or view progress of User A's goal
    assert client.get(f"/app/goals/{goal_id}", headers=headers_b).status_code == 404
    assert client.get(f"/app/goals/{goal_id}/progress", headers=headers_b).status_code == 404
    assert client.patch(f"/app/goals/{goal_id}", headers=headers_b, json={"title": "Hack"}).status_code == 404
    assert client.delete(f"/app/goals/{goal_id}", headers=headers_b).status_code == 404
    assert client.get("/app/goals", headers=headers_b).json()["count"] == 0

    # Complete and delete (archive) goal
    complete_res = client.patch(f"/app/goals/{goal_id}", headers=headers_a, json={"status": "completed"})
    assert complete_res.status_code == 200
    assert complete_res.json()["status"] == "completed"

    del_res = client.delete(f"/app/goals/{goal_id}", headers=headers_a)
    assert del_res.status_code == 200
    assert del_res.json()["archived"] is True
    active_list = client.get("/app/goals?status=active", headers=headers_a).json()["goals"]
    assert all(g["id"] != goal_id for g in active_list)


def test_profile_and_sport_ui_use_canonical_insights_and_goals():
    html = Path("index.html").read_text(encoding="utf-8")
    for removed_id in ("bpStrengths", "bpDevelopmentAreas", "bpShortGoal", "bpLongGoal", "bpInformation"):
        assert removed_id not in html
    for required_id in (
        "basketballProfileInsightsCard",
        "basketballProfileGoalsCard",
        "sportOverviewGoalsList",
        "loadSportGoalsList",
        "createGoalFromInsight",
        "sportOverviewReadinessCard",
        "deleteSelectedSportLogs",
        "deleteAllSportLogs",
        "sportGoalModeSelect",
        "sportGoalDrillCategorySelect",
        "openSportLogDetailModal",
        "grid-cols-2 md:grid-cols-3 xl:grid-cols-4",
        "showTab('goals')",
        "panel-sport-cele",
        "sportGoalsFullContainer",
        "formatSportCategoryPl",
        "formatSportZonePl",
        "computeWeightedComparableStats",
    ):
        assert required_id in html
    assert "Wykonane drille" in html
    assert "if (tabId === 'goals')" in html
    assert "switchPlanTab('sport', 'cele')" in html


def test_sport_goals_navigation_polish_labels_and_weighted_accuracy_in_js():
    import subprocess

    js = r"""
const fs = require('fs');
const vm = require('vm');
const html = fs.readFileSync('index.html', 'utf8').replace(/\r\n/g, '\n');

function extractSlice(startMarker, endMarker) {
  const s = html.indexOf(startMarker);
  const e = html.indexOf(endMarker, s);
  if (s === -1 || e === -1) throw new Error('Missing marker: ' + startMarker);
  return html.slice(s, e);
}

const sandbox = { console, Math, Number, String, Array, Object };
const slice = extractSlice('    var _SPORT_CATEGORY_LABELS_PL = {', '    window.openSportLogDetailModal = function');
vm.createContext(sandbox);
vm.runInContext(slice, sandbox);

if (sandbox.formatSportCategoryPl('free') !== 'Rzuty wolne') throw new Error('Expected Rzuty wolne');
if (sandbox.formatSportZonePl('ft') !== 'Linia rzutów wolnych') throw new Error('Expected Linia rzutów wolnych');
if (sandbox.formatSportZonePl('') !== 'Nie podano') throw new Error('Expected Nie podano');

// Weighted accuracy: 14/20 (70%) + 3/5 (60%) = 17/25 = 68% (not arithmetic mean 65%)
const stats = sandbox.computeWeightedComparableStats(
  [
    { id: '1', success_count: 14, total_attempts: 20, accuracy_pct: 70 },
    { id: '2', success_count: 3, total_attempts: 5, accuracy_pct: 60 },
  ],
  { id: '2', success_count: 3, total_attempts: 5, accuracy_pct: 60 }
);
if (!stats || stats.totalMade !== 17 || stats.totalAttempts !== 25 || stats.weightedPct !== 68) {
  throw new Error('Expected 17/25 = 68%, got ' + JSON.stringify(stats));
}
if (stats.delta !== -10) throw new Error('Expected delta -10 vs 70%, got ' + stats.delta);
console.log('NAV_AND_STATS_OK');
"""
    proc = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"Node test failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}"
    assert "NAV_AND_STATS_OK" in proc.stdout


def test_assessment_aggregation_three_free_throw_runs_51_of_60_and_delete_recomputes():
    client = TestClient(app)
    _, headers = _create_user(client, "ftagg")
    today_iso = date.today().isoformat()

    created_ids = []
    for made in (13, 18, 20):
        res = client.post(
            "/app/sport/attempts",
            headers=headers,
            json={
                "attempts": [
                    {
                        "date": today_iso,
                        "source": "test",
                        "test_run_id": f"run_{made}_{uuid4().hex[:6]}",
                        "category": "free",
                        "zone": "ft",
                        "made": made,
                        "attempts": 20,
                        "drill_name": "Rzuty osobiste",
                        "client_id": f"ft_{made}_{uuid4().hex[:8]}",
                    }
                ]
            },
        )
        assert res.status_code == 200
        created_ids.append(res.json()["attempts"][0]["id"])

    ratings = client.get("/app/sport/ratings", headers=headers).json()
    ft_detail = ratings["details"]["free"]
    assert ft_detail["made"] == 51
    assert ft_detail["attempts"] == 60
    assert ft_detail["raw_pct"] == 85.0
    assert "51/60 (85.0%)" in ratings["insights"]["strengths"][0]["evidence"]

    # Delete the 13/20 assessment -> remaining should be 38/40 = 95.0%
    del_res = client.delete(f"/app/sport/attempt/{created_ids[0]}", headers=headers)
    assert del_res.status_code == 200

    ratings_after = client.get("/app/sport/ratings", headers=headers).json()
    ft_after = ratings_after["details"]["free"]
    assert ft_after["made"] == 38
    assert ft_after["attempts"] == 40
    assert ft_after["raw_pct"] == 95.0


def test_completed_drill_session_appears_in_sport_history_and_bulk_delete_is_user_scoped():
    client = TestClient(app)
    _, headers_a = _create_user(client, "drilla")
    _, headers_b = _create_user(client, "drillb")

    # Create a goal that must NOT be deleted when logs are cleared
    goal_res = client.post(
        "/app/goals",
        headers=headers_a,
        json={"goal_type": "basketball", "title": "Zachowaj ten cel"},
    )
    assert goal_res.status_code == 200
    goal_id = goal_res.json()["id"]

    # Start and complete a basketball drill session
    start_res = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers_a,
        json={"drill_id": "bball_free_throw_routine"},
    )
    assert start_res.status_code == 200
    session_id = start_res.json()["session"]["id"]

    log_res = client.post(
        f"/app/training/sessions/{session_id}/basketball-results",
        headers=headers_a,
        json={
            "drill_id": "bball_free_throw_routine",
            "client_id": f"bball_{uuid4().hex[:8]}",
            "metrics": {"made": 16, "attempts": 20},
            "rpe": 6,
            "notes": "Po treningu",
        },
    )
    assert log_res.status_code == 200
    attempt_id = log_res.json()["result"]["id"]

    complete_res = client.post(
        f"/app/training/sessions/{session_id}/complete",
        headers=headers_a,
        json={"final_rpe": 6, "notes": "Ukończono"},
    )
    assert complete_res.status_code == 200

    # Verify it appears in Sport attempts history
    attempts = client.get("/app/sport/attempts", headers=headers_a).json()["attempts"]
    assert any(a["id"] == attempt_id and a["source"] == "training_basketball" for a in attempts)

    # User B cannot bulk-delete User A's attempt
    b_del = client.post(
        "/app/sport/logs/bulk-delete",
        headers=headers_b,
        json={"ids": [attempt_id], "delete_all": False},
    )
    assert b_del.status_code == 200
    assert b_del.json()["deleted_count"] == 0
    assert len(client.get("/app/sport/attempts", headers=headers_a).json()["attempts"]) == 1

    # User A deletes all Sport logs; goal must remain intact
    a_del = client.post(
        "/app/sport/logs/bulk-delete",
        headers=headers_a,
        json={"delete_all": True},
    )
    assert a_del.status_code == 200
    assert a_del.json()["deleted_count"] >= 1
    assert client.get("/app/sport/attempts", headers=headers_a).json()["attempts"] == []
    assert client.get(f"/app/goals/{goal_id}", headers=headers_a).status_code == 200


def test_all_three_basketball_goal_types_progress_and_edit_preservation():
    client = TestClient(app)
    _, headers = _create_user(client, "g3types")
    today_iso = date.today().isoformat()

    # 1. Raw accuracy (%) goal
    pct_goal = client.post(
        "/app/goals",
        headers=headers,
        json={
            "goal_type": "basketball",
            "title": "Skuteczność wolnych 85%",
            "metric_key": "sport_raw_pct",
            "baseline_value": 60.0,
            "target_value": 85.0,
            "metadata": {"skill_category": "free", "origin": "manual"},
        },
    ).json()

    # 2. Drill repetition cumulative goal
    reps_goal = client.post(
        "/app/goals",
        headers=headers,
        json={
            "goal_type": "basketball",
            "title": "100 rzutów osobistych",
            "metric_key": "sport_drill_reps",
            "baseline_value": 0.0,
            "target_value": 100.0,
            "target_date": today_iso,
            "metadata": {"drill_id": "free_throws_20", "drill_name": "Rzuty osobiste", "origin": "manual"},
        },
    ).json()

    # Log 2 separate drill attempts (20 + 25 = 45 reps, 36/45 = 80%)
    for made, att in ((16, 20), (20, 25)):
        res = client.post(
            "/app/sport/attempt",
            headers=headers,
            json={
                "date": today_iso,
                "source": "manual",
                "category": "free",
                "made": made,
                "attempts": att,
                "drill_name": "Rzuty osobiste",
                "client_id": f"rep_{att}_{uuid4().hex[:6]}",
            },
        )
        assert res.status_code == 200

    pct_prog = client.get(f"/app/goals/{pct_goal['id']}/progress", headers=headers).json()
    assert pct_prog["current_value"] == 80.0
    assert pct_prog["metric"]["key"] == "sport_raw_pct"

    reps_prog = client.get(f"/app/goals/{reps_goal['id']}/progress", headers=headers).json()
    assert reps_prog["current_value"] == 45.0
    assert reps_prog["progress_pct"] == 45.0

    # Editing goal preserves metric configuration
    edited = client.patch(
        f"/app/goals/{reps_goal['id']}",
        headers=headers,
        json={"target_value": 90.0},
    ).json()
    assert edited["metric_key"] == "sport_drill_reps"
    assert edited["metadata"]["drill_id"] == "free_throws_20"


def test_category_repetition_goal_aggregates_variants_excludes_unfinished_and_updates_on_delete():
    client = TestClient(app)
    _, headers = _create_user(client, "catreps")
    today_iso = date.today().isoformat()

    # Create category-based repetition goal for "Rzuty za 3 punkty"
    cat_goal = client.post(
        "/app/goals",
        headers=headers,
        json={
            "goal_type": "basketball",
            "title": "100 rzutów za 3",
            "metric_key": "sport_drill_reps",
            "baseline_value": 0.0,
            "target_value": 100.0,
            "target_date": today_iso,
            "metadata": {"drill_category": "Rzuty za 3 punkty", "origin": "manual"},
        },
    ).json()

    # 1. Completed session for bball_three_point_five_spots (25 attempts) -> counted
    s1 = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers,
        json={"drill_id": "bball_three_point_five_spots"},
    ).json()["session"]["id"]
    r1 = client.post(
        f"/app/training/sessions/{s1}/basketball-results",
        headers=headers,
        json={
            "drill_id": "bball_three_point_five_spots",
            "client_id": f"cat_s1_{uuid4().hex[:6]}",
            "metrics": {"made": 15, "attempts": 25},
        },
    ).json()["result"]["id"]
    assert client.post(f"/app/training/sessions/{s1}/complete", headers=headers, json={}).status_code == 200

    # 2. Completed session for another variant in the same category (bball_three_corner_continuous, 24 attempts) -> counted
    s2 = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers,
        json={"drill_id": "bball_three_corner_continuous"},
    ).json()["session"]["id"]
    assert client.post(
        f"/app/training/sessions/{s2}/basketball-results",
        headers=headers,
        json={
            "drill_id": "bball_three_corner_continuous",
            "client_id": f"cat_s2_{uuid4().hex[:6]}",
            "metrics": {"made": 14, "attempts": 24},
        },
    ).status_code == 200
    assert client.post(f"/app/training/sessions/{s2}/complete", headers=headers, json={}).status_code == 200

    # 3. Unfinished (active) session for bball_three_shoot_move (18 attempts) -> MUST NOT be counted
    s3 = client.post(
        "/app/training/sessions/basketball/start",
        headers=headers,
        json={"drill_id": "bball_three_shoot_move"},
    ).json()["session"]["id"]
    assert client.post(
        f"/app/training/sessions/{s3}/basketball-results",
        headers=headers,
        json={
            "drill_id": "bball_three_shoot_move",
            "client_id": f"cat_s3_{uuid4().hex[:6]}",
            "metrics": {"made": 10, "attempts": 18},
        },
    ).status_code == 200

    # 4. Manual attempt with category='three' (10 attempts) -> counted; unrelated/unknown category ('Rzut') even with '3' in name -> NOT counted
    assert client.post(
        "/app/sport/attempt",
        headers=headers,
        json={
            "date": today_iso,
            "source": "manual",
            "category": "three",
            "made": 6,
            "attempts": 10,
            "drill_name": "Seria za 3",
            "client_id": f"cat_m1_{uuid4().hex[:6]}",
        },
    ).status_code == 200
    assert client.post(
        "/app/sport/attempt",
        headers=headers,
        json={
            "date": today_iso,
            "source": "manual",
            "category": "shot",
            "made": 5,
            "attempts": 10,
            "drill_name": "Test 3 z ogólną kategorią",
            "client_id": f"cat_m2_{uuid4().hex[:6]}",
        },
    ).status_code == 200

    # Expected total: 25 + 24 + 10 = 59
    prog = client.get(f"/app/goals/{cat_goal['id']}/progress", headers=headers).json()
    assert prog["current_value"] == 59.0
    assert prog["progress_pct"] == 59.0

    # Delete s1 attempt -> remaining: 24 + 10 = 34
    assert client.delete(f"/app/sport/attempt/{r1}", headers=headers).status_code == 200
    prog_after = client.get(f"/app/goals/{cat_goal['id']}/progress", headers=headers).json()
    assert prog_after["current_value"] == 34.0
    assert prog_after["progress_pct"] == 34.0
