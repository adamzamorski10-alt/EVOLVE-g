"""Integracyjne testy walidacji sprzętu i świeżości planu (endpoints)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.auth.jwt_utils import create_access_token
from app.database import engine
from main import app
from app.models import UserDB

client = TestClient(app)

PLAN_WITH_BARBELL = {
    "days": [
        {
            "day": "Wtorek",
            "day_type": "workout",
            "workout": {
                "title": "Trening A",
                "focus": "Klatka i plecy",
                "exercises": [
                    {
                        "exercise_key": "conventional_deadlift",
                        "name": "Martwy ciąg klasyczny",
                        "sets": 3,
                        "reps": "5",
                        "weight_kg": 60.0,
                    }
                ],
            },
        }
    ],
    "diet": {},
    "training": {},
    "generated_at": datetime.now(timezone.utc).isoformat(),
    "source": "user_saved",
}

PLAN_WITH_DUMBBELL = {
    "days": [
        {
            "day": "Wtorek",
            "day_type": "workout",
            "workout": {
                "title": "Trening A",
                "focus": "Klatka",
                "exercises": [
                    {
                        "exercise_key": "dumbbell_bench_press",
                        "name": "Wyciskanie hantli leżąc",
                        "sets": 3,
                        "reps": "8-10",
                        "weight_kg": 12.0,
                        "alternatives": [
                            {
                                "exercise_key": "conventional_deadlift",
                                "name": "Martwy ciąg klasyczny",
                                "sets": 3,
                                "reps": "5",
                                "weight_kg": 60.0,
                            }
                        ],
                    }
                ],
            },
        }
    ],
    "diet": {},
    "training": {},
    "generated_at": datetime.now(timezone.utc).isoformat(),
    "source": "user_saved",
}

PLAN_WITHOUT_PROVENANCE = {
    "days": [
        {
            "day": "Wtorek",
            "day_type": "workout",
            "workout": {
                "title": "Trening A",
                "focus": "Klatka",
                "exercises": [
                    {
                        "exercise_key": "dumbbell_bench_press",
                        "name": "Wyciskanie hantli leżąc",
                        "sets": 3,
                        "reps": "8-10",
                        "weight_kg": 12.0,
                    }
                ],
            },
        }
    ],
    # Brak _evolve_core — plan legacy
    "diet": {},
    "training": {},
    "generated_at": datetime.now(timezone.utc).isoformat(),
    "source": "user_saved",
}


def _seed_user(
    *,
    equipment="dumbbells",
    available_equipment=None,
    training_locations=None,
    weekly_plan_json=None,
) -> tuple[str, str]:
    suffix = uuid.uuid4().hex[:10]
    fields = {
        "user_key": f"test-eq:{suffix}",
        "email": f"eq-{suffix}@example.com",
        "nickname": f"eq_{suffix}",
        "name": "Equipment Test User",
        "hashed_password": "x",
        "is_active": True,
        "token_version": 1,
        "role": "free_user",
        "plan": "free",
        "equipment": equipment,
        "age": 28,
        "gender": "mężczyzna",
        "weight": 80.0,
        "height": 180.0,
        "goal": "masa mięśniowa",
        "target_weight": 85.0,
        "frequency": "3",
    }
    if available_equipment is not None:
        fields["available_equipment_json"] = json.dumps(available_equipment)
    if training_locations is not None:
        fields["training_locations_json"] = json.dumps(training_locations)
    if weekly_plan_json is not None:
        fields["weekly_plan_json"] = json.dumps(weekly_plan_json)
    user = UserDB(**fields)
    with Session(engine) as session:
        session.add(user)
        session.commit()
        session.refresh(user)
        token = create_access_token(user.id, user.email or "", user.role)
        return str(user.id), token


def _auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# ── PUT /app/plan/current ──────────────────────────────────────────────


def test_put_plan_rejects_barbell_without_barbell():
    user_id, token = _seed_user(
        equipment="dumbbells",
        available_equipment=["dumbbell", "bench", "bodyweight"],
    )
    before = client.get("/app/plan/current", headers=_auth_headers(token))
    before_plan = before.json()

    resp = client.put(
        "/app/plan/current",
        headers=_auth_headers(token),
        json={"plan": PLAN_WITH_BARBELL},
    )
    assert resp.status_code == 422, resp.text
    body = resp.json()
    detail = body.get("detail", body)
    assert detail.get("code") == "equipment_incompatible"
    assert any(
        "barbell" in str(e.get("missing_equipment", []))
        for e in detail.get("incompatible_exercises", [])
    )

    # Plan nie został nadpisany
    after = client.get("/app/plan/current", headers=_auth_headers(token))
    after_plan = after.json()
    assert after_plan == before_plan, "Plan nie powinien zostać zmieniony po odrzuceniu"


def test_put_plan_accepts_compatible_dumbbell():
    user_id, token = _seed_user(
        equipment="dumbbells",
        available_equipment=["dumbbell", "bench", "bodyweight"],
    )
    resp = client.put(
        "/app/plan/current",
        headers=_auth_headers(token),
        json={"plan": PLAN_WITH_DUMBBELL},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "ok"


def test_friday_exercise_edit_is_persisted_without_changing_other_days():
    _, token = _seed_user(
        equipment="dumbbells",
        available_equipment=["dumbbell", "bench", "bodyweight"],
    )
    plan = {
        "days": [
            {
                "day": "Poniedziałek",
                "day_type": "workout",
                "workout": {
                    "title": "Poniedziałek",
                    "exercises": [{
                        "exercise_key": "dumbbell_bench_press",
                        "name": "Wyciskanie hantli na ławce płaskiej",
                        "sets": 3,
                        "reps": "8-10",
                        "weight_kg": 12,
                        "rest_seconds": 90,
                    }],
                },
            },
            {
                "day": "Piątek",
                "day_type": "workout",
                "workout": {
                    "title": "Piątek",
                    "exercises": [{
                        "exercise_key": "dumbbell_bench_press",
                        "name": "Wyciskanie hantli na ławce płaskiej",
                        "sets": 3,
                        "reps": "8-10",
                        "weight_kg": 12,
                        "rest_seconds": 90,
                    }],
                },
            },
        ],
        "diet": {},
        "training": {},
        "source": "user_saved",
    }
    initial = client.put("/app/plan/current", headers=_auth_headers(token), json={"plan": plan})
    assert initial.status_code == 200, initial.text
    monday_before = initial.json()["plan"]["days"][0]

    edited = json.loads(json.dumps(initial.json()["plan"]))
    friday = next(day for day in edited["days"] if day["day"] == "Piątek")
    friday["workout"]["exercises"][0].update({
        "exercise_key": "incline_dumbbell_press",
        "name": "Wyciskanie hantli na skosie dodatnim",
        "sets": 4,
        "reps": "10-12",
        "weight_kg": 10,
        "rest_seconds": 120,
    })

    saved = client.put("/app/plan/current", headers=_auth_headers(token), json={"plan": edited})
    assert saved.status_code == 200, saved.text
    assert saved.json()["plan"]["days"][1]["workout"]["exercises"][0]["exercise_key"] == "incline_dumbbell_press"

    reopened = client.get("/app/plan/current", headers=_auth_headers(token))
    assert reopened.status_code == 200, reopened.text
    persisted = reopened.json()
    saved_friday = next(day for day in persisted["days"] if day["day"] == "Piątek")
    saved_exercise = saved_friday["workout"]["exercises"][0]
    assert saved_exercise["exercise_key"] == "incline_dumbbell_press"
    assert saved_exercise["sets"] == 4
    assert saved_exercise["reps"] == "10-12"
    assert saved_exercise["weight_kg"] == 10
    assert saved_exercise["rest_seconds"] == 120
    assert persisted["days"][0] == monday_before


def test_put_plan_validates_against_configured_day_equipment():
    _, token = _seed_user(
        equipment="bodyweight",
        available_equipment=["bodyweight"],
        training_locations=[{"id": "home", "name": "Dom", "equipment": ["dumbbell", "bench"]}],
    )
    plan = json.loads(json.dumps(PLAN_WITH_DUMBBELL))
    plan["_planner"] = {"day_equipment_map": {"Wtorek": ["dumbbell", "bench"]}}

    response = client.put("/app/plan/current", headers=_auth_headers(token), json={"plan": plan})

    assert response.status_code == 200, response.text


def test_put_plan_does_not_trust_unconfigured_day_equipment():
    _, token = _seed_user(
        equipment="bodyweight",
        available_equipment=["bodyweight"],
        training_locations=[{"id": "home", "name": "Dom", "equipment": ["bodyweight"]}],
    )
    plan = json.loads(json.dumps(PLAN_WITH_DUMBBELL))
    plan["_planner"] = {"day_equipment_map": {"Wtorek": ["dumbbell", "bench"]}}

    response = client.put("/app/plan/current", headers=_auth_headers(token), json={"plan": plan})

    assert response.status_code == 422, response.text


def test_put_plan_allows_unrelated_edit_with_legacy_equipment_issues_but_keeps_reporting_them():
    plan = {
        "days": [
            {
                "day": "Poniedziałek",
                "day_type": "workout",
                "workout": {"exercises": [
                    {"exercise_key": "negative_pullup", "name": "Podciąganie negatywne na drążku", "sets": 3, "reps": "5"},
                    {"exercise_key": "band_pushdown", "name": "Prostowanie ramion z gumą oporową", "sets": 3, "reps": "12"},
                ]},
            },
            {
                "day": "Piątek",
                "day_type": "workout",
                "workout": {"exercises": [{
                    "exercise_key": "dumbbell_bench_press",
                    "name": "Wyciskanie hantli na ławce płaskiej",
                    "sets": 3,
                    "reps": "8-10",
                    "weight_kg": 10,
                    "rest_seconds": 90,
                }]},
            },
        ],
        "_planner": {"day_equipment_map": {
            "Poniedziałek": ["bodyweight"],
            "Piątek": ["bodyweight", "dumbbell", "bench"],
        }},
        "diet": {},
        "training": {},
    }
    _, token = _seed_user(
        equipment="bodyweight",
        available_equipment=["bodyweight"],
        training_locations=[{
            "id": "home",
            "name": "Dom",
            "equipment": ["dumbbells", "bench"],
        }],
        weekly_plan_json=plan,
    )
    headers = _auth_headers(token)

    before = client.get("/app/plan/current", headers=headers)
    assert before.status_code == 200
    old_issues = before.json()["incompatible_exercises"]
    assert {item["exercise_key"] for item in old_issues} == {"negative_pullup", "band_pushdown"}

    edited = before.json()
    friday = next(day for day in edited["days"] if day["day"] == "Piątek")
    friday["workout"]["exercises"][0].update({
        "exercise_key": "pushups_classic",
        "name": "Pompki klasyczne",
        "weight_kg": 0,
    })
    saved = client.put("/app/plan/current", headers=headers, json={"plan": edited})
    assert saved.status_code == 200, saved.text

    reopened = client.get("/app/plan/current", headers=headers)
    assert reopened.status_code == 200
    body = reopened.json()
    saved_friday = next(day for day in body["days"] if day["day"] == "Piątek")
    assert saved_friday["workout"]["exercises"][0]["exercise_key"] == "pushups_classic"
    saved_monday = next(day for day in body["days"] if day["day"] == "Poniedziałek")
    original_monday = next(day for day in before.json()["days"] if day["day"] == "Poniedziałek")
    assert saved_monday == original_monday
    assert {item["exercise_key"] for item in body["incompatible_exercises"]} == {
        "negative_pullup", "band_pushdown",
    }
    assert body["equipment_compatible"] is False

    # An added exercise with equipment absent from that day is still rejected.
    edited = body
    saved_friday["workout"]["exercises"].append({
        "exercise_key": "conventional_deadlift",
        "name": "Martwy ciąg klasyczny",
        "sets": 3,
        "reps": "5",
        "weight_kg": 40,
    })
    rejected = client.put("/app/plan/current", headers=headers, json={"plan": edited})
    assert rejected.status_code == 422, rejected.text
    assert rejected.json()["detail"]["code"] == "equipment_incompatible"

    still_saved = client.get("/app/plan/current", headers=headers).json()
    saved_friday = next(day for day in still_saved["days"] if day["day"] == "Piątek")
    assert [exercise["exercise_key"] for exercise in saved_friday["workout"]["exercises"]] == ["pushups_classic"]


def test_put_plan_normalizes_location_catalog_equipment_ids():
    plan = {
        "days": [{
            "day": "Piątek",
            "day_type": "workout",
            "workout": {"exercises": [
                {"exercise_key": "negative_pullup", "name": "Podciąganie negatywne na drążku", "sets": 3, "reps": "5"},
                {"exercise_key": "band_pushdown", "name": "Prostowanie ramion z gumą oporową", "sets": 3, "reps": "12"},
            ]},
        }],
        "_planner": {"day_equipment_map": {
            "Piątek": ["pullup_bar", "bands", "bodyweight"],
        }},
        "diet": {},
        "training": {},
    }
    _, token = _seed_user(
        equipment="bodyweight",
        available_equipment=["bodyweight"],
        training_locations=[{
            "id": "home",
            "name": "Dom",
            "equipment": ["pull-up-bar", "resistance-band"],
            "days": ["Piątek"],
        }],
    )

    saved = client.put("/app/plan/current", headers=_auth_headers(token), json={"plan": plan})

    assert saved.status_code == 200, saved.text
    status = client.get("/app/plan/current", headers=_auth_headers(token)).json()
    assert status["equipment_compatible"] is True
    assert status["incompatible_exercises"] == []


def test_exercise_alternatives_match_pattern_muscles_and_day_equipment():
    _, token = _seed_user(
        equipment="bodyweight",
        available_equipment=["bodyweight"],
        weekly_plan_json=PLAN_WITH_DUMBBELL,
    )

    response = client.get(
        "/app/plan/exercises/dumbbell_bench_press/alternatives?day=Wtorek",
        headers=_auth_headers(token),
    )

    assert response.status_code == 200, response.text
    alternatives = response.json()["alternatives"]
    assert alternatives
    assert len(alternatives) <= 5
    assert all(item["movement_pattern"] == "horizontal_push" for item in alternatives)
    assert all("chest" in item["primary_muscles"] or "chest" in item["secondary_muscles"] for item in alternatives)
    assert all(set(item["equipment"]) <= {"bodyweight"} for item in alternatives)


def test_exercise_catalog_uses_canonical_atlas_and_filters_equipment():
    _, token = _seed_user(equipment="bodyweight", available_equipment=["bodyweight"])

    response = client.get(
        "/app/exercises/catalog?day=Wtorek&q=pompki&limit=20",
        headers=_auth_headers(token),
    )

    assert response.status_code == 200, response.text
    exercises = response.json()["exercises"]
    assert exercises
    assert all(item["exercise_key"] and item["movement_pattern"] for item in exercises)
    assert all(set(item["equipment"]) <= {"masa własna"} for item in exercises)


# ── POST /app/plan/swap ───────────────────────────────────────────────


def test_post_swap_rejects_incompatible_alternative():
    user_id, token = _seed_user(
        equipment="dumbbells",
        available_equipment=["dumbbell", "bench", "bodyweight"],
        weekly_plan_json=PLAN_WITH_DUMBBELL,
    )

    # Pobierz plan, aby znaleźć alternatywy
    plan_resp = client.get("/app/plan/current", headers=_auth_headers(token))
    plan = plan_resp.json()

    ex = plan["days"][0]["workout"]["exercises"][0]
    alts = ex.get("alternatives", [])

    # Szukaj alternatywy z sztangą
    barbell_alt = None
    for alt in alts:
        if "sztang" in alt.get("name", "").lower() or "deadlift" in alt.get("name", "").lower():
            barbell_alt = alt
            break

    if barbell_alt:
        alt_index = alts.index(barbell_alt)
        resp = client.post(
            "/app/plan/swap",
            headers=_auth_headers(token),
            json={
                "day_index": 0,
                "section": "exercise",
                "item_index": 0,
                "alternative_index": alt_index,
            },
        )
        assert resp.status_code == 422, resp.text
        body = resp.json()
        detail = body.get("detail", body)
        assert detail.get("code") == "equipment_incompatible"


# ── Stale plan detection ───────────────────────────────────────────────


def test_legacy_plan_without_provenance_is_stale():
    """Plan bez _evolve_core jest traktowany jako nieaktualny (stale)."""
    user_id, token = _seed_user(
        equipment="dumbbells",
        available_equipment=["dumbbell", "bench", "bodyweight"],
        weekly_plan_json=PLAN_WITHOUT_PROVENANCE,
    )

    resp = client.get("/app/plan/current", headers=_auth_headers(token))
    assert resp.status_code == 200
    body = resp.json()
    assert body.get("plan_stale") is True, "Plan bez provenance powinien być stale"


def test_equipment_change_invalidates_plan():
    """Zmiana sprzętu powinna unieważnić istniejący plan (plan_stale=True)."""
    user_id, token = _seed_user(
        equipment="dumbbells",
        available_equipment=["dumbbell", "bench", "bodyweight"],
        weekly_plan_json=PLAN_WITH_DUMBBELL,
    )

    # Zmień sprzęt na samo bodyweight
    with Session(engine) as session:
        user = session.get(UserDB, user_id)
        user.set_list("available_equipment_json", ["bodyweight"])
        user.equipment = "bodyweight"
        session.add(user)
        session.commit()

    resp = client.get("/app/plan/current", headers=_auth_headers(token))
    assert resp.status_code == 200
    body = resp.json()
    assert body.get("plan_stale") is True, "Plan powinien być stale po zmianie sprzętu"


def test_plan_equipment_compatible_status():
    """Plan ze zgodnymi ćwiczeniami ma equipment_compatible=True."""
    user_id, token = _seed_user(
        equipment="dumbbells",
        available_equipment=["dumbbell", "bench", "bodyweight"],
        weekly_plan_json=PLAN_WITH_DUMBBELL,
    )

    resp = client.get("/app/plan/current", headers=_auth_headers(token))
    assert resp.status_code == 200
    body = resp.json()
    assert body.get("equipment_compatible") is True
    assert body.get("incompatible_exercises") == []


def test_plan_equipment_incompatible_status():
    """Plan z niezgodnymi ćwiczeniami ma equipment_compatible=False."""
    user_id, token = _seed_user(
        equipment="dumbbells",
        available_equipment=["dumbbell", "bench", "bodyweight"],
        weekly_plan_json=PLAN_WITH_BARBELL,
    )

    resp = client.get("/app/plan/current", headers=_auth_headers(token))
    assert resp.status_code == 200
    body = resp.json()
    assert body.get("equipment_compatible") is False
    assert len(body.get("incompatible_exercises", [])) > 0
    assert any(
        "barbell" in str(e.get("missing_equipment", []))
        for e in body.get("incompatible_exercises", [])
    )


def test_current_plan_equipment_status_uses_scheduled_location_equipment():
    plan = {
        **PLAN_WITH_DUMBBELL,
        "_planner": {
            "day_equipment_map": {
                "Wtorek": ["dumbbell", "bench", "pullup_bar", "bands", "bodyweight"]
            }
        },
    }
    plan["days"][0]["workout"]["exercises"] = [
        {
            "exercise_key": "negative_pullup",
            "name": "Podciąganie negatywne na drążku",
            "sets": 3,
            "reps": "5",
        },
        {
            "exercise_key": "band_pushdown",
            "name": "Prostowanie ramion z gumą oporową",
            "sets": 3,
            "reps": "12",
        },
    ]
    _, token = _seed_user(
        equipment="dumbbells",
        available_equipment=["dumbbell", "bench", "bodyweight"],
        training_locations=[{
            "id": "home",
            "name": "Dom",
            "equipment": ["pull-up-bar", "resistance-band", "dumbbells", "bench"],
        }],
        weekly_plan_json=plan,
    )

    response = client.get("/app/plan/current", headers=_auth_headers(token))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["equipment_compatible"] is True
    assert body["incompatible_exercises"] == []
