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
    for removed_id in ("bpStrengths", "bpDevelopmentAreas", "bpShortGoal", "bpLongGoal"):
        assert removed_id not in html
    for required_id in (
        "basketballProfileInsightsCard",
        "basketballProfileGoalsCard",
        "sportOverviewGoalsList",
        "loadSportGoalsList",
        "createGoalFromInsight",
    ):
        assert required_id in html
