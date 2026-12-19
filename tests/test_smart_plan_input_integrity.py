"""
tests/test_smart_plan_input_integrity.py — integralność danych wejściowych generatora.

Odtwarza rzeczywisty payload wysyłany przez EVOLVE Smart Plan (index.html,
_funkcja _generateSmartPlanFromBackend) przez API i potwierdza, że:
- priorytety mięśniowe zapisywane jako obiekty {name, score} zachowują nazwy i oceny;
- dostępny sprzęt, parametry hantli i lokalizacje nie giną po zapisie;
- błędny zapis profilu / dostępności blokuje dalsze działanie (backend odrzuca);
- gender wchodzi w skład snapshotu wejść generatora (_profile_inputs) i fingerprintu,
  więc zmiana płci unieważnia istniejący plan (plan_stale);
- height NIE jest częścią danych wejściowych generatora (używane wyłącznie w BMR/
  żywieniu), więc nie wchodzi w fingerprint profilu planu.

Używa FastAPI TestClient + baza SQLite w pamięci, analogicznie do
tests/test_profile_persistence.py.
"""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.auth.jwt_utils import create_access_token
from app.database import engine
from app.models import UserDB
from main import app

client = TestClient(app)

# Rzeczywisty zestaw sprzętu dichiarowany przez użytkownika Smart Plan
# (odpowiada etykietom z interfejsu i mapowanym przez _equipment_aliases).
SMART_EQUIPMENT = ["hantle", "ławka", "gumy oporowe", "mata", "drążek", "wyciąg"]

# Rzeczywiste priorytety mięśniowe w formacie {name, score} wysyłanym przez Smart Plan.
SMART_FOCUS = [
    {"name": "klatka", "score": 9},
    {"name": "biceps", "score": 9},
    {"name": "barki", "score": 6},
    {"name": "plecy", "score": 7},
    {"name": "nogi", "score": 6},
]

SMART_LOCATIONS = [
    {
        "id": "dom",
        "name": "Dom",
        "equipment": ["hantle", "ławka", "gumy oporowe", "wyciąg", "drążek", "mata"],
        "days": ["Wtorek", "Piątek", "Niedziela"],
    }
]


def _seed_user(*, profile_fields: dict | None = None) -> tuple[str, str]:
    """Tworzy UserDB bezpośrednio w bazie i zwraca (user_id, access_token)."""
    suffix = uuid.uuid4().hex[:10]
    fields = {
        "user_key": f"smart-integrity:{suffix}",
        "email": f"smart-integrity-{suffix}@example.com",
        "nickname": f"smart_integrity_{suffix}",
        "name": "Smart Integrity Test",
        "hashed_password": "x",
        "is_active": True,
        "token_version": 1,
        "role": "free_user",
        "plan": "free",
        "name": "Smart Integrity Test",
        "age": 16,
        "weight": 69.0,
        "target_weight": 75.0,
        "gender": "mężczyzna",
        "goal": "budowa masy mięśniowej",
        "frequency": "3 razy w tygodniu",
        "diet": "standardowa",
        "strength_training_experience": "beginner",
    }
    if profile_fields:
        fields.update(profile_fields)
    user = UserDB(**fields)
    with Session(engine) as session:
        session.add(user)
        session.commit()
        session.refresh(user)
        token = create_access_token(user.id, user.email or "", user.role)
        return str(user.id), token


def _auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _smart_profile_payload() -> dict:
    """Rzeczywisty payload PUT /app/profile wysyłany przez Smart Plan."""
    return {
        "frequency": "3 razy w tygodniu",
        "training_focus": SMART_FOCUS,
        "improvement_areas": ["klatka", "biceps"],
        "available_equipment": SMART_EQUIPMENT,
        "dumbbell_max_kg_per_dumbbell": 24.0,
        "dumbbell_increment_kg": 2.5,
        "sport_focus": "koszykówka",
        "training_locations": SMART_LOCATIONS,
    }


def _smart_availability_payload() -> dict:
    """Rzeczywisty payload PUT /app/plan/availability wysyłany przez Smart Plan."""
    return {
        "days": ["Wtorek", "Piątek", "Niedziela"],
        "windows": {},
        "session_duration_minutes": 60,
    }


def test_smart_plan_payload_round_trip_and_generation():
    """Rzeczywisty payload Smart Plan przechodzi przez API i generuje plan."""
    _, token = _seed_user()

    # 1. PUT /app/profile — zapis profilu Smart Plan
    put_res = client.put(
        "/app/profile", json=_smart_profile_payload(), headers=_auth_headers(token)
    )
    assert put_res.status_code == 200, f"PUT /app/profile failed: {put_res.text}"
    assert put_res.json()["status"] == "ok"

    # 2. PUT /app/plan/availability — zapis dostępności
    avail_res = client.put(
        "/app/plan/availability",
        json=_smart_availability_payload(),
        headers=_auth_headers(token),
    )
    assert avail_res.status_code == 200, f"PUT /app/plan/availability failed: {avail_res.text}"
    body = avail_res.json()
    assert body["days"] == ["Wtorek", "Piątek", "Niedziela"]
    assert body["session_duration_minutes"] == 60

    # 3. GET /app/profile — priorytety zachowują nazwy i oceny
    get_res = client.get("/app/profile", headers=_auth_headers(token))
    assert get_res.status_code == 200
    profile = get_res.json()

    saved_focus = profile.get("training_focus")
    assert isinstance(saved_focus, list), f"training_focus nie jest listą: {saved_focus!r}"
    by_name = {item["name"]: item["score"] for item in saved_focus if isinstance(item, dict)}
    assert by_name.get("klatka") == 9, f"Priorytet klatka stracił ocenę: {by_name!r}"
    assert by_name.get("biceps") == 9, f"Priorytet biceps stracił ocenę: {by_name!r}"
    assert by_name.get("barki") == 6, f"Priorytet barki stracił ocenę: {by_name!r}"
    assert by_name.get("plecy") == 7, f"Priorytet plecy stracił ocenę: {by_name!r}"

    # Sprzęt i parametry hantli nie giną.
    assert profile.get("available_equipment") == SMART_EQUIPMENT, (
        f"available_equipment zmieniony: {profile.get('available_equipment')!r}"
    )
    assert profile.get("dumbbell_max_kg_per_dumbbell") == 24.0
    assert profile.get("dumbbell_increment_kg") == 2.5
    assert profile.get("gender") == "mężczyzna"
    assert profile.get("training_locations") == SMART_LOCATIONS, (
        f"training_locations zmienione: {profile.get('training_locations')!r}"
    )

    # 4. POST /app/plan/generate — generator odczytuje dane i buduje plan.
    gen_res = client.post(
        "/app/plan/generate", json={"force": True}, headers=_auth_headers(token)
    )
    # Przy przygotowanym profilu testowym (pełny sprzęt, w tym sprzęt ciągający)
    # generator musi wygenerować prawidłowy plan — test wymaga HTTP 200.
    assert gen_res.status_code == 200, f"Generator odrzucił plan: {gen_res.text}"
    data = gen_res.json()
    assert data["status"] == "ok"
    plan = data.get("plan") or {}
    assert isinstance(plan.get("days"), list) and len(plan["days"]) > 0, (
        f"Plan nie zawiera dni treningowych: {plan!r}"
    )

    # Provenance zawiera snapshot wejść profilu (w tym gender po poprawce).
    core = plan.get("_evolve_core")
    assert isinstance(core, dict), "Plan nie zawiera _evolve_core provenance"
    profile_inputs = core.get("profile_inputs")
    assert isinstance(profile_inputs, dict), "Brak snapshotu profile_inputs w provenance"
    assert profile_inputs.get("gender") == "mężczyzna", (
        f"gender nie został zapisany w profile_inputs: {profile_inputs.get('gender')!r}"
    )
    assert profile_inputs.get("training_focus") == SMART_FOCUS, (
        f"training_focus nie został zapisany w profile_inputs: {profile_inputs.get('training_focus')!r}"
    )


def test_gender_change_marks_existing_plan_stale():
    """Zmiana istotnego parametru profilu (gender) oznacza istniejący plan jako nieaktualny."""
    _, token = _seed_user()

    client.put("/app/profile", json=_smart_profile_payload(), headers=_auth_headers(token))
    client.put(
        "/app/plan/availability",
        json=_smart_availability_payload(),
        headers=_auth_headers(token),
    )
    gen_res = client.post(
        "/app/plan/generate", json={"force": True}, headers=_auth_headers(token)
    )
    # Przy przygotowanym profilu testowym generator musi wygenerować prawidłowy plan.
    assert gen_res.status_code == 200, f"Generator odrzucił plan: {gen_res.text}"

    # Plan jest aktualny zaraz po wygenerowaniu.
    current = client.get("/app/plan/current", headers=_auth_headers(token))
    assert current.status_code == 200, current.text
    assert current.json().get("plan_stale") is False, (
        f"Plan powinien być aktualny po wygenerowaniu: {current.json()!r}"
    )

    # Zmiana płci (wpływa na estymację ciężaru) — plan musi stać się nieaktualny.
    put_res = client.put(
        "/app/profile",
        json={"gender": "kobieta"},
        headers=_auth_headers(token),
    )
    assert put_res.status_code == 200, f"PUT gender failed: {put_res.text}"

    current = client.get("/app/plan/current", headers=_auth_headers(token))
    assert current.status_code == 200, current.text
    assert current.json().get("plan_stale") is True, (
        f"Zmiana gender powinna oznaczyć plan jako nieaktualny: {current.json()!r}"
    )


def test_invalid_profile_payload_is_rejected():
    """Błędny zapis profilu jest odrzucany przez backend (brak cichego fallbacku)."""
    _, token = _seed_user()

    bad = dict(_smart_profile_payload())
    bad["dumbbell_max_kg_per_dumbbell"] = -5.0  # spoza dozwolonego zakresu ge=0
    put_res = client.put(
        "/app/profile", json=bad, headers=_auth_headers(token)
    )
    assert put_res.status_code in (400, 422), f"Błędny payload powinien zostać odrzucony: {put_res.text}"


def test_invalid_availability_payload_is_rejected():
    """Błędny zapis dostępności jest odrzucany przez backend."""
    _, token = _seed_user()

    bad = dict(_smart_availability_payload())
    bad["days"] = []  # wymagany co najmniej jeden dzień
    put_res = client.put(
        "/app/plan/availability", json=bad, headers=_auth_headers(token)
    )
    assert put_res.status_code in (400, 422), f"Błędna dostępność powinna zostać odrzucona: {put_res.text}"


def test_smart_plan_preview_does_not_replace_active_plan():
    """Preview is isolated; explicit activation persists its settings and plan."""
    _, token = _seed_user()
    headers = _auth_headers(token)

    existing_plan = {
        "days": [
            {
                "day": "Wtorek",
                "day_type": "rest",
                "workout": {"title": "Plan aktywny", "exercises": []},
            }
        ]
    }
    save_res = client.put("/app/plan/current", json={"plan": existing_plan}, headers=headers)
    assert save_res.status_code == 200, save_res.text

    preview_res = client.post(
        "/app/plan/generate",
        json={
            "force": True,
            "preview": True,
            "profile_overrides": _smart_profile_payload(),
            "availability": _smart_availability_payload(),
        },
        headers=headers,
    )
    assert preview_res.status_code == 200, preview_res.text
    preview = preview_res.json()
    assert preview["preview"] is True
    assert preview["plan"].get("days")

    current_res = client.get("/app/plan/current", headers=headers)
    assert current_res.status_code == 200, current_res.text
    current = current_res.json()
    assert current["days"][0]["workout"]["title"] == "Plan aktywny"

    profile_before_activation = client.get("/app/profile", headers=headers).json()
    nutrition_targets_before_activation = (
        profile_before_activation.get("calories_target"),
        profile_before_activation.get("protein_target"),
    )
    assert profile_before_activation.get("available_equipment") == []
    assert profile_before_activation.get("training_locations") == []
    availability_before_activation = client.get("/app/plan/availability", headers=headers).json()
    assert availability_before_activation == {}

    activate_res = client.post(
        "/app/plan/generate",
        json={
            "force": True,
            "preview": False,
            "plan_name": "Mój plan siłowy",
            "profile_overrides": _smart_profile_payload(),
            "availability": _smart_availability_payload(),
        },
        headers=headers,
    )
    assert activate_res.status_code == 200, activate_res.text
    assert activate_res.json()["preview"] is False

    profile_after_activation = client.get("/app/profile", headers=headers).json()
    assert profile_after_activation["training_focus"] == SMART_FOCUS
    assert profile_after_activation["available_equipment"] == SMART_EQUIPMENT
    assert profile_after_activation["training_locations"] == SMART_LOCATIONS
    assert (
        profile_after_activation.get("calories_target"),
        profile_after_activation.get("protein_target"),
    ) == nutrition_targets_before_activation
    availability_after_activation = client.get("/app/plan/availability", headers=headers).json()
    assert availability_after_activation["days"] == _smart_availability_payload()["days"]
    current_after_activation = client.get("/app/plan/current", headers=headers).json()
    assert current_after_activation["days"][0]["workout"]["title"] != "Plan aktywny"
    assert current_after_activation["plan_name"] == "Mój plan siłowy"


def test_strength_smart_scope_keeps_basketball_profile_but_generates_no_sport_sessions():
    user_id, token = _seed_user(profile_fields={
        "sport_focus": "koszykówka",
        "sport_specialization": "rzuty",
        "basketball_position": "PG",
        "sport_training_days_json": '["Wtorek"]',
    })

    response = client.post(
        "/app/plan/generate",
        json={
            "force": True,
            "preview": True,
            "plan_scope": "strength",
            "profile_overrides": _smart_profile_payload(),
            "availability": _smart_availability_payload(),
        },
        headers=_auth_headers(token),
    )

    assert response.status_code == 200, response.text
    days = response.json()["plan"]["days"]
    assert all(day.get("day_type") != "sport" for day in days)
    assert all(
        not exercise.get("isDrill") and not exercise.get("_sport")
        for day in days
        for exercise in day.get("workout", {}).get("exercises", [])
    )
    with Session(engine) as session:
        saved_user = session.get(UserDB, user_id)
        assert saved_user.sport_focus == "koszykówka"
        assert saved_user.sport_specialization == "rzuty"
        assert saved_user.basketball_position == "PG"
        assert saved_user.get_list("sport_training_days_json") == ["Wtorek"]
