from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from main import app
from app.sports.drills import _BASKETBALL_DRILLS, basketball_categories


client = TestClient(app)


def _headers() -> dict[str, str]:
    suffix = uuid.uuid4().hex[:8]
    response = client.post(
        "/auth/register",
        json={
            "email": f"sport-drills-{suffix}@example.com",
            "password": "SecurePassword123",
            "nickname": f"sportdrill_{suffix}",
            "name": "Sport Drill Test",
            "age": 28,
            "height": 181.0,
            "weight": 80.0,
            "target_weight": 78.0,
            "gender": "mężczyzna",
            "goal": "performance",
            "frequency": "3-4 razy w tygodniu",
            "diet": "Balanced",
        },
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_drill_search_and_target_bonus():
    headers = _headers()

    search = client.get("/app/drills/search?q=rzut&sport=koszykówka&category=Rzuty wolne", headers=headers)
    assert search.status_code == 200
    catalog = search.json()["catalog_drills"]
    assert any(item["name"] == "Rzuty wolne - seria z rutyną" for item in catalog)

    logged = client.post(
        "/app/drill-result",
        headers=headers,
        json={
            "drill_name": "Rzuty wolne - seria z rutyną",
            "drill_sport": "koszykówka",
            "drill_category": "rzuty",
            "target_pct": 80,
            "success_count": 80,
            "total_attempts": 100,
            "rpe": 7,
        },
    )
    assert logged.status_code == 200
    payload = logged.json()
    assert payload["accuracy_pct"] == 80
    assert payload["target_reached"] is True
    assert payload["xp_earned"] == 35
    assert payload["drill"]["target_pct"] == 80

    history_search = client.get("/app/drills/search?q=rzut", headers=headers)
    assert history_search.status_code == 200
    assert history_search.json()["user_drills"][0]["total_sessions"] == 1


def test_basketball_drill_catalog_filters_and_stable_ids():
    headers = _headers()

    catalog = client.get(
        "/app/drills/catalog?sport=koszykówka&category=Ball handling&level=beginner",
        headers=headers,
    )
    assert catalog.status_code == 200
    payload = catalog.json()
    assert payload["sport"] == "koszykówka"
    assert len(payload["categories"]) >= 10
    assert any(drill["id"] == "bball_stationary_crossover" for drill in payload["drills"])

    detail = client.get(
        "/app/drills/catalog/bball_stationary_crossover",
        headers=headers,
    )
    assert detail.status_code == 200
    drill = detail.json()
    assert drill["name"] == "Crossover w miejscu"
    assert drill["measurement"] == "czas + liczba błędów"
    assert drill["progression"]
    assert len(drill["execution"]) >= 4

    missing = client.get(
        "/app/drills/catalog/not-a-real-drill",
        headers=headers,
    )
    assert missing.status_code == 404


def test_basketball_catalog_completeness_and_distribution():
    assert 50 <= len(_BASKETBALL_DRILLS) <= 70

    ids = [drill["id"] for drill in _BASKETBALL_DRILLS]
    assert len(ids) == len(set(ids))
    assert set(drill["level"] for drill in _BASKETBALL_DRILLS) == {
        "beginner",
        "intermediate",
        "advanced",
    }

    required = {
        "id", "name", "sport", "category", "skills", "goal",
        "execution", "equipment", "location", "level", "duration",
        "sets", "repetitions", "measurement", "common_mistakes",
        "easier_variant", "harder_variant", "variants", "progression",
    }
    for drill in _BASKETBALL_DRILLS:
        missing = required - drill.keys()
        assert not missing, f"{drill['id']} missing {sorted(missing)}"
        assert drill["sport"] == "koszykówka"
        assert len(drill["execution"]) >= 3
        assert drill["common_mistakes"]
        assert drill["easier_variant"].strip()
        assert drill["harder_variant"].strip()
        assert drill["progression"].strip()
        assert drill["variants"]

    assert len(basketball_categories()) >= 15


def test_basketball_catalog_api_has_full_detail():
    headers = _headers()
    catalog = client.get(
        "/app/drills/catalog?sport=koszykówka&q=layup",
        headers=headers,
    )
    assert catalog.status_code == 200
    drills = catalog.json()["drills"]
    assert drills

    for item in drills[:3]:
        detail = client.get(
            f"/app/drills/catalog/{item['id']}",
            headers=headers,
        )
        assert detail.status_code == 200
        payload = detail.json()
        assert payload["goal"]
        assert len(payload["execution"]) >= 3
        assert payload["equipment"]
        assert payload["location"]
        assert payload["measurement"]
        assert payload["progression"]


def test_drill_result_can_be_deleted_only_by_owner():
    headers = _headers()
    logged = client.post(
        "/app/drill-result",
        headers=headers,
        json={
            "drill_name": "Test usuwania",
            "drill_sport": "koszykówka",
            "drill_category": "rzuty",
            "success_count": 5,
            "total_attempts": 10,
            "rpe": 5,
        },
    )
    assert logged.status_code == 200
    result_id = logged.json()["drill"]["id"]

    deleted = client.delete(f"/app/drill-result/{result_id}", headers=headers)
    assert deleted.status_code == 200
    assert client.delete(f"/app/drill-result/{result_id}", headers=headers).status_code == 404
