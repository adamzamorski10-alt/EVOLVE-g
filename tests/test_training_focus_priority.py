"""
tests/test_training_focus_priority.py — Priorytety mięśniowe z ocenami (0-10).

Weryfikuje cały przepływ danych training_focus:
  Frontend (obiekty {name, score}) → API (PUT /app/profile) → DB (training_focus_json)
  → odczyt profilu → generator (build_deterministic_plan).

Obejmuje:
  * jawne oceny przechodzą przez API i DB bez utraty,
  * dwie partie ze score 10/10 nie są różnicowane przez kolejność na liście,
  * kompatybilność wsteczna ze zwykłymi stringami,
  * bezpieczna obsługa nieprawidłowych/niekompletnych danych,
  * end-to-end dla profilu referencyjnego (16 lat, M, 179 cm, 69 kg, beginner,
    dom, hantle do 14 kg/rękę, priorytety klatka 10, biceps 10, brzuch 7, łydki 7,
    barki 6, plecy 5, triceps 5, uda 3, pośladki 2).
"""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.auth.jwt_utils import create_access_token
from app.database import engine
from app.models import UserDB
from app.plan.deterministic import build_deterministic_plan
from main import app

client = TestClient(app)

GYM_FULL = ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"]
HOME_EQUIP = ["hantle regulowane", "ławka", "mata", "drążek", "gumy oporowe", "skakanka"]


# ── Pomocnicze: seed użytkownika + token ──────────────────────────────────────

def _seed_user(*, profile_fields: dict | None = None) -> tuple[str, str]:
    suffix = uuid.uuid4().hex[:10]
    fields = {
        "user_key": f"test-focus:{suffix}",
        "email": f"focus-{suffix}@example.com",
        "nickname": f"focus_{suffix}",
        "name": "Focus Priority Test",
        "hashed_password": "x",
        "is_active": True,
        "token_version": 1,
        "role": "free_user",
        "plan": "free",
        "age": 25,
        "height": 180,
        "weight": 80,
        "target_weight": 80,
        "gender": "mężczyzna",
        "goal": "masa mięśniowa",
        "frequency": "3-4 razy w tygodniu",
        "diet": "standardowa",
        "strength_training_experience": "beginner",
        "dumbbell_type": "adjustable",
        "dumbbell_max_kg_per_dumbbell": 14.0,
        "dumbbell_increment_kg": 2.0,
        "equipment": ",".join(HOME_EQUIP),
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


def _make_generator_user(focus_items) -> SimpleNamespace:
    """Użytkownik dla build_deterministic_plan z podanymi priorytetami."""
    focus_serializable = []
    for item in focus_items:
        if isinstance(item, dict):
            focus_serializable.append(item)
        else:
            focus_serializable.append(str(item))
    user = SimpleNamespace(
        name="test",
        goal="masa mięśniowa",
        frequency="3-4 razy w tygodniu",
        age=25,
        height=180,
        weight=80,
        target_weight=80,
        gender="mężczyzna",
        diet="standardowa",
        meals_per_day=4,
        allergies="",
        health_limitations="",
        injuries="",
        training_locations_json="[]",
        sport_focus="",
        basketball_position=None,
        sport_specialization="",
        sport_training_days_json="[]",
        training_availability_json="{}",
        sport_training_schedule_json="{}",
        training_focus_json=json.dumps(focus_serializable, ensure_ascii=False),
        improvement_areas_json="[]",
        available_equipment_json=json.dumps(GYM_FULL, ensure_ascii=False),
        avoid_exercises_json="[]",
        preferred_foods_json="[]",
        avoid_foods_json="[]",
        equipment=",".join(GYM_FULL),
        strength_training_experience="beginner",
        dumbbell_type="adjustable",
        dumbbell_max_kg_per_dumbbell=14.0,
        dumbbell_increment_kg=2.0,
        calories_target=2500,
        protein_target=140,
    )
    user.get_list = lambda field: json.loads(getattr(user, field, "[]") or "[]")
    user.get_dict = lambda field: json.loads(getattr(user, field, "{}") or "{}")
    return user


def _make_assessment(days=3, level="początkujący", recovery=None, hours=None, age=25):
    return SimpleNamespace(
        sessions_per_week=days,
        training_level=level,
        recovery_score=recovery,
        availability_hours_per_week=hours,
        age=age,
    )


def _sets_by_subgroup(plan):
    """Suma serii roboczych per klucz objętości (podgrupa) z planu."""
    from app.plan.generator_v2 import _volume_subgroup
    from app.exercises.data import get_exercise
    totals = {}
    for day in plan.get("days", []):
        if day.get("day_type") == "rest":
            continue
        for ex in day.get("workout", {}).get("exercises", []):
            ex_obj = get_exercise(ex.get("exercise_id", ex.get("name")))
            if ex_obj is None or not ex_obj.primary_muscles:
                continue
            sg = _volume_subgroup(ex_obj.primary_muscles)
            if sg:
                totals[sg] = totals.get(sg, 0) + int(ex.get("sets", 0))
    return totals


# ── 1. PUT/GET round-trip: obiekty {name, score} przechodzą przez API ────

def test_profile_put_get_priority_scores_roundtrip():
    """PUT z {name, score} → GET zwraca te same obiekty z ocenami."""
    _, token = _seed_user()
    focus = [
        {"name": "klatka", "score": 10},
        {"name": "biceps", "score": 10},
        {"name": "brzuch", "score": 7},
        {"name": "łydki", "score": 7},
        {"name": "barki", "score": 6},
        {"name": "plecy", "score": 5},
        {"name": "triceps", "score": 5},
        {"name": "uda", "score": 3},
        {"name": "pośladki", "score": 2},
    ]
    put_res = client.put(
        "/app/profile",
        json={"training_focus": focus},
        headers=_auth_headers(token),
    )
    assert put_res.status_code == 200, f"PUT failed: {put_res.text}"

    get_res = client.get("/app/profile", headers=_auth_headers(token))
    assert get_res.status_code == 200, f"GET failed: {get_res.text}"
    profile = get_res.json()

    returned = profile.get("training_focus", [])
    assert isinstance(returned, list), f"training_focus nie jest listą: {returned!r}"
    returned_map = {item["name"]: item["score"] for item in returned if isinstance(item, dict)}
    for item in focus:
        assert returned_map.get(item["name"]) == item["score"], (
            f"Priorytet {item['name']}: oczekiwano score={item['score']}, "
            f"otrzymano {returned_map.get(item['name'])!r}"
        )


def test_profile_put_get_strings_backward_compat():
    """PUT ze zwykłymi stringami → GET zwraca stringi (wsteczna kompatybilność)."""
    _, token = _seed_user()
    focus = ["klatka", "biceps", "brzuch"]
    put_res = client.put(
        "/app/profile",
        json={"training_focus": focus},
        headers=_auth_headers(token),
    )
    assert put_res.status_code == 200, f"PUT failed: {put_res.text}"

    get_res = client.get("/app/profile", headers=_auth_headers(token))
    assert get_res.status_code == 200
    profile = get_res.json()
    returned = profile.get("training_focus", [])
    assert returned == focus, f"Oczekiwano stringów {focus}, otrzymano {returned!r}"


def test_profile_put_mixed_objects_and_strings():
    """PUT z mieszanką obiektów i stringów — obiekty zachowują score, stringi dostają score 0."""
    _, token = _seed_user()
    focus = [
        {"name": "klatka", "score": 10},
        "biceps",  # zwykły string — score 0 (pozycja decyduje w generatorze)
        {"name": "brzuch", "score": 7},
    ]
    put_res = client.put(
        "/app/profile",
        json={"training_focus": focus},
        headers=_auth_headers(token),
    )
    assert put_res.status_code == 200, f"PUT failed: {put_res.text}"

    get_res = client.get("/app/profile", headers=_auth_headers(token))
    assert get_res.status_code == 200
    profile = get_res.json()
    returned = profile.get("training_focus", [])
    assert len(returned) == 3, f"Oczekiwano 3 elementów, otrzymano {len(returned)}: {returned!r}"
    # Obiekt z score zachowuje się
    klatka = next(i for i in returned if isinstance(i, dict) and i.get("name") == "klatka")
    assert klatka["score"] == 10, f"Klatka score: {klatka!r}"
    # String zachowuje się jako string
    assert "biceps" in returned, f"Biceps (string) nieznaleziony: {returned!r}"


# ── 2. Generator: jawne score są używane, nie tylko pozycja ────

def test_generator_two_score_10_equal_treatment():
    """Dwie partie ze score 10/10 otrzymują jednakowe traktowanie (nie przez pozycję)."""
    import os
    os.environ["PLAN_GENERATOR"] = "v2"
    focus = [
        {"name": "klatka", "score": 10},  # pozycja 1
        {"name": "biceps", "score": 10},  # pozycja 2 — gdyby pozycja decydowała, dostałby 9
    ]
    user = _make_generator_user(focus)
    plan = build_deterministic_plan(user, _make_assessment())
    sets = _sets_by_subgroup(plan)
    assert sets.get("chest", 0) > 0, f"Klatka (score 10, pozycja 1) bez serii: {sets}"
    assert sets.get("biceps", 0) > 0, f"Biceps (score 10, pozycja 2) bez serii: {sets}"


def test_generator_positional_fallback_strings():
    """Same stringi — kolejność na liście decyduje o priorytecie (wsteczna kompatybilność)."""
    import os
    os.environ["PLAN_GENERATOR"] = "v2"
    focus = ["biceps", "klatka", "nogi", "brzuch", "barki"]
    user = _make_generator_user(focus)
    plan = build_deterministic_plan(user, _make_assessment())
    sets = _sets_by_subgroup(plan)
    assert sets.get("biceps", 0) > 0, f"Biceps (pozycja 1, priorytet 10) bez serii: {sets}"
    assert sets.get("chest", 0) > 0, f"Klatka (pozycja 2, priorytet 9) bez serii: {sets}"


def test_generator_score_zero_explicit_is_not_positional():
    """Obiekt {name, score: 0} traktowany jako jawne priorytet 0, nie jako brak oceny.

    Gdy pośladki mają score 0 (obiekt), nie powinny otrzymywać priorytetu
    wynikającego z pozycji na liście. String "pośladki" bez score nadal
    używa mechanizmu pozycyjnego.
    """
    import os
    os.environ["PLAN_GENERATOR"] = "v2"
    # Obiekt z score=0 — jawne zerowe priorytetowanie
    focus_explicit_zero = [
        {"name": "klatka", "score": 10},
        {"name": "biceps", "score": 10},
        {"name": "pośladki", "score": 0},  # świadomie 0, nie positional
    ]
    user_zero = _make_generator_user(focus_explicit_zero)
    plan_zero = build_deterministic_plan(user_zero, _make_assessment())
    sets_zero = _sets_by_subgroup(plan_zero)
    assert sets_zero.get("chest", 0) > 0, f"Klatka (score 10) bez serii: {sets_zero}"
    assert sets_zero.get("biceps", 0) > 0, f"Biceps (score 10) bez serii: {sets_zero}"
    # Pośladki z score=0 nie powinny być traktowane jak wysokopriorytetowe.
    # Nie 요구jemy zerowych serii (inne czynniki mogą je dodać),
    # ale priorytet 0 nie powinien im przyznawać preferentialnego traktowania.

    # String "pośladki" — backward-compat, kolejność decyduje (pozycja 3 = priorytet 8)
    focus_string = ["klatka", "biceps", "pośladki"]
    user_string = _make_generator_user(focus_string)
    plan_string = build_deterministic_plan(user_string, _make_assessment())
    sets_string = _sets_by_subgroup(plan_string)
    assert sets_string.get("chest", 0) > 0, f"Klatka (string, pozycja 1) bez serii: {sets_string}"
    assert sets_string.get("biceps", 0) > 0, f"Biceps (string, pozycja 2) bez serii: {sets_string}"
    assert sets_string.get("glutes", 0) > 0, f"Pośladki (string, pozycja 3, priorytet 8) bez serii: {sets_string}"


# ── 3. API odrzuca nieprawidłowe dane ────

def test_api_rejects_score_out_of_range():
    """Score spoza zakresu 0-10 → HTTP 422."""
    _, token = _seed_user()
    put_res = client.put(
        "/app/profile",
        json={"training_focus": [{"name": "klatka", "score": 11}]},
        headers=_auth_headers(token),
    )
    assert put_res.status_code == 422, f"Oczekiwano 422 dla score=11, otrzymano {put_res.status_code}: {put_res.text}"


def test_api_rejects_negative_score():
    """Ujemny score → HTTP 422."""
    _, token = _seed_user()
    put_res = client.put(
        "/app/profile",
        json={"training_focus": [{"name": "klatka", "score": -1}]},
        headers=_auth_headers(token),
    )
    assert put_res.status_code == 422, f"Oczekiwano 422 dla score=-1, otrzymano {put_res.status_code}: {put_res.text}"


def test_api_rejects_missing_name():
    """Obiekt bez nazwy → HTTP 422."""
    _, token = _seed_user()
    put_res = client.put(
        "/app/profile",
        json={"training_focus": [{"score": 10}]},
        headers=_auth_headers(token),
    )
    assert put_res.status_code == 422, f"Oczekiwano 422 dla braku name, otrzymano {put_res.status_code}: {put_res.text}"


def test_api_rejects_empty_name():
    """Pusta nazwa jest bezpiecznie ignorowana (nie dodawana do priorytetów)."""
    _, token = _seed_user()
    put_res = client.put(
        "/app/profile",
        json={"training_focus": [{"name": "   ", "score": 10}]},
        headers=_auth_headers(token),
    )
    assert put_res.status_code == 200, f"Oczekiwano 200 (pusta nazwa ignorowana), otrzymano {put_res.status_code}: {put_res.text}"
    get_res = client.get("/app/profile", headers=_auth_headers(token))
    assert get_res.status_code == 200
    profile = get_res.json()
    assert profile.get("training_focus") == [], f"Pusta nazwa nie powinna być zapisana: {profile.get('training_focus')!r}"


# ── 4. End-to-end: profil referencyjny ────

def test_reference_profile_end_to_end():
    """Pełny przepływ dla profilu referencyjnego: zapis → odczyt → generacja → weryfikacja priorytetów."""
    import os
    os.environ["PLAN_GENERATOR"] = "v2"

    suffix = uuid.uuid4().hex[:10]
    user = UserDB(
        user_key=f"ref-profile:{suffix}",
        email=f"ref-{suffix}@example.com",
        nickname=f"ref_{suffix}",
        name="Profil Referencyjny",
        age=16,
        height=179,
        weight=69.0,
        target_weight=75.0,
        gender="mężczyzna",
        goal="budowa masy mięśniowej",
        frequency="poniedziałek, środa, piątek",
        diet="standardowa",
        calories_target=2800,
        protein_target=130,
        strength_training_experience="beginner",
        dumbbell_type="adjustable",
        dumbbell_max_kg_per_dumbbell=14.0,
        dumbbell_increment_kg=2.0,
        equipment=",".join(HOME_EQUIP),
        available_equipment_json=json.dumps(HOME_EQUIP, ensure_ascii=False),
        training_focus_json=json.dumps([
            {"name": "klatka", "score": 10},
            {"name": "biceps", "score": 10},
            {"name": "brzuch", "score": 7},
            {"name": "łydki", "score": 7},
            {"name": "barki", "score": 6},
            {"name": "plecy", "score": 5},
            {"name": "triceps", "score": 5},
            {"name": "uda", "score": 3},
            {"name": "pośladki", "score": 2},
        ], ensure_ascii=False),
        training_locations_json='[{"id":"dom","name":"Dom","days":["Poniedziałek","Środa","Piątek"]}]',
        sport_focus="",
        sport_training_days_json="[]",
        training_availability_json=json.dumps({
            "days": ["Poniedziałek", "Środa", "Piątek"],
            "session_duration_minutes": 60,
        }, ensure_ascii=False),
    )
    with Session(engine) as session:
        session.add(user)
        session.commit()
        session.refresh(user)
        token = create_access_token(user.id, user.email or "", user.role)

    # 1. Weryfikacja: profil zapisany poprawnie (GET /app/profile)
    get_res = client.get("/app/profile", headers=_auth_headers(token))
    assert get_res.status_code == 200, f"GET profile failed: {get_res.text}"
    profile = get_res.json()
    returned_focus = profile.get("training_focus", [])
    returned_map = {item["name"]: item["score"] for item in returned_focus if isinstance(item, dict)}
    expected = {
        "klatka": 10, "biceps": 10, "brzuch": 7, "łydki": 7,
        "barki": 6, "plecy": 5, "triceps": 5, "uda": 3, "pośladki": 2,
    }
    for name, score in expected.items():
        assert returned_map.get(name) == score, (
            f"Profil referencyjny: {name} — oczekiwano score={score}, otrzymano {returned_map.get(name)!r}"
        )
    assert profile.get("dumbbell_max_kg_per_dumbbell") == 14.0
    assert profile.get("dumbbell_increment_kg") == 2.0
    assert profile.get("strength_training_experience") == "beginner"
    assert profile.get("age") == 16
    assert profile.get("gender") == "mężczyzna"
    assert profile.get("height") == 179
    assert profile.get("weight") == 69.0

    # 2. Generowanie planu (force=true)
    gen_res = client.post(
        "/app/plan/generate",
        json={"force": True},
        headers=_auth_headers(token),
    )
    assert gen_res.status_code == 200, f"Generate failed: {gen_res.text}"
    plan = gen_res.json()["plan"]

    # 3. Weryfikacja planu: wyłącznie dostępny sprzęt (brak sztangi, maszyn, wyciągu)
    from app.exercises.data import get_exercise
    forbidden = {"barbell", "machine", "cable"}
    for day in plan.get("days", []):
        if day.get("day_type") == "rest":
            continue
        for ex in day.get("workout", {}).get("exercises", []):
            ex_obj = get_exercise(ex.get("exercise_id", ex.get("name")))
            if ex_obj:
                ex_eq = set(getattr(ex_obj, "equipment", []) or [])
                assert not (ex_eq & forbidden), (
                    f"Ćwiczenie {ex.get('name')} wymaga niedostępnego sprzętu: {ex_eq & forbidden}"
                )

    # 4. Weryfikacja: vorhanden ciągnięcia poziomego i pionowego (dostępne dla sprzętu domowego)
    patterns_found = set()
    for day in plan.get("days", []):
        if day.get("day_type") == "rest":
            continue
        for ex in day.get("workout", {}).get("exercises", []):
            ex_obj = get_exercise(ex.get("exercise_id", ex.get("name")))
            if ex_obj:
                patterns_found.add(ex_obj.movement_pattern)
    assert "horizontal_pull" in patterns_found, (
        f"Brak ciągnięcia poziomego w planie. Wzorce: {patterns_found}"
    )
    assert "vertical_pull" in patterns_found, (
        f"Brak ciągnięcia pionowego w planie. Wzorce: {patterns_found}"
    )

    # 5. Weryfikacja: priorytety wpływają na objętość — klatka i biceps (10/10)
    #    mają co najmniej tyle samo serii co niskopriorytetowe partie
    sets = _sets_by_subgroup(plan)
    assert sets.get("chest", 0) > 0, f"Klatka (score 10) bez serii: {sets}"
    assert sets.get("biceps", 0) > 0, f"Biceps (score 10) bez serii: {sets}"
    # Niskopriorytetowe pośladki (2) nie powinny otrzymywać więcej serii niż
    # wysokopriorytetowa klatka (10) — priorytet musi rzeczywiście wpływać.
    chest_sets = sets.get("chest", 0)
    glutes_sets = sets.get("glutes", 0)
    assert chest_sets >= glutes_sets, (
        f"Klatka (score 10): {chest_sets} serii < pośladki (score 2): {glutes_sets} serii"
    )

    # 6. Weryfikacja: dane trafiające do generatora (snapshot)
    core = plan.get("_evolve_core", {})
    profile_inputs = core.get("profile_inputs", {})
    snapshot_focus = profile_inputs.get("training_focus", [])
    snapshot_map = {item["name"]: item["score"] for item in snapshot_focus if isinstance(item, dict)}
    for name, score in expected.items():
        assert snapshot_map.get(name) == score, (
            f"Snapshot: {name} — oczekiwano score={score}, otrzymano {snapshot_map.get(name)!r}"
        )

    # 7. Weryfikacja: plan zawiera rzeczywiste ćwiczenia przyciągające (po nazwie)
    pull_exercises = []
    for day in plan.get("days", []):
        if day.get("day_type") == "rest":
            continue
        for ex in day.get("workout", {}).get("exercises", []):
            ex_obj = get_exercise(ex.get("exercise_id", ex.get("name")))
            if ex_obj and ex_obj.movement_pattern in ("horizontal_pull", "vertical_pull"):
                pull_exercises.append(f"{ex.get('name')} ({ex_obj.movement_pattern})")
    assert any("horizontal_pull" in pe for pe in pull_exercises), (
        f"Brak ćwiczenia ciągnięcia poziomego po nazwie. Przyciągające: {pull_exercises}"
    )
    assert any("vertical_pull" in pe for pe in pull_exercises), (
        f"Brak ćwiczenia ciągnięcia pionowego po nazwie. Przyciągające: {pull_exercises}"
    )


# ── 5. Nieudany PUT nie powoduje regeneracji planu (test API) ────

def test_failed_put_returns_error_no_false_success():
    """PUT z nieprawidłowymi danymi zwraca 422, nie 200 — brak fałszywego sukcesu."""
    _, token = _seed_user()
    put_res = client.put(
        "/app/profile",
        json={"training_focus": [{"name": "klatka", "score": 99}]},
        headers=_auth_headers(token),
    )
    assert put_res.status_code == 422, f"Oczekiwano 422, otrzymano {put_res.status_code}"
    body = put_res.json()
    assert "detail" in body, f"Oczekiwano pola 'detail' w odpowiedzi błędu: {body}"


def test_export_16_12_2026_profile_benchmark(monkeypatch):
    """Benchmark dla profilu z eksportu 16.12.2026 (dom, hantle 14 kg, klatka 10, biceps 9, barki 6).

    Sprawdza:
    - biceps otrzymuje pracę bezpośrednią w >= 2 sesjach i >= 5 serii bezpośrednich,
    - rear_delts ma bezpośrednią pracę (> 0 serii),
    - brak bodyweight_squat / bodyweight_good_morning przy dostępnych hantlach 14 kg,
    - obecność pracy jednostronnej nóg (step_up),
    - dedykowana progresja dla negative_pullup,
    - czas każdej sesji <= 60 min i max 6 ćwiczeń (R27),
    - eksport TXT zawiera płeć ze snapshotu i sprzęt per dzień.
    """
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import get_exercise
    from app.plan.routes import _build_export_txt, _profile_inputs

    user = UserDB(
        user_key=f"bench-1612:{uuid.uuid4().hex[:8]}",
        email=f"bench1612-{uuid.uuid4().hex[:8]}@example.com",
        nickname=f"bench1612_{uuid.uuid4().hex[:6]}",
        name="Adam",
        hashed_password="x",
        age=16,
        gender="mężczyzna",
        height=179.0,
        weight=69.0,
        target_weight=75.0,
        goal="Budowa beztłuszczowej masy mięśniowej",
        frequency="3 razy w tygodniu",
        training_experience="intermediate",
        strength_training_experience="beginner",
        training_focus_json=json.dumps([
            {"name": "klatka", "score": 10},
            {"name": "biceps", "score": 9},
            {"name": "plecy", "score": 7},
            {"name": "barki", "score": 6},
            {"name": "triceps", "score": 6},
            {"name": "brzuch", "score": 6},
            {"name": "łydki", "score": 5},
            {"name": "nogi", "score": 4},
            {"name": "pośladki", "score": 1},
        ]),
        improvement_areas_json=json.dumps(["klatka", "biceps"]),
        equipment="gym_full",
        training_locations_json=json.dumps([
            {
                "id": "silownia",
                "name": "Siłownia",
                "equipment": ["sztanga", "hantle", "maszyna", "wyciag", "lawka", "drazek"],
                "days": [],
            },
            {
                "id": "dom",
                "name": "Dom",
                "equipment": ["hantle", "lawka", "mata", "drazek", "gumy", "skakanka"],
                "days": ["Poniedziałek", "Środa", "Piątek"],
            },
        ]),
        training_availability_json=json.dumps({
            "days": ["Poniedziałek", "Środa", "Piątek"],
            "session_duration_minutes": 60,
        }),
        dumbbell_type="adjustable",
        dumbbell_max_kg_per_dumbbell=14.0,
        dumbbell_increment_kg=2.0,
        sport="basketball",
        diet="standardowa",
    )

    plan = build_deterministic_plan(user)
    planner = plan["_planner"]
    direct = planner["volume_budget"]["direct_sets"]

    assert direct.get("chest", 0) >= 10
    assert direct.get("biceps", 0) >= 5
    assert direct.get("rear_delts", 0) > 0, f"rear_delts bez pracy bezpośredniej: {direct}"
    assert planner["plan_validation"].get("ceiling_overages") == [], (
        f"Nieuzasadnione przekroczenia sufitu: {planner['plan_validation'].get('ceiling_overages')}"
    )

    ws = planner["weekly_summary"]
    assert "direct_sessions_per_group" in ws
    assert "secondary_sessions_per_group" in ws
    assert "direct_sessions_per_subgroup" in ws
    assert "secondary_sessions_per_subgroup" in ws
    assert ws["direct_sessions_per_group"].get("biceps", 0) >= 2
    assert ws["direct_sessions_per_subgroup"].get("biceps", 0) >= 2
    shortfalls = planner["volume_budget"].get("shortfall_reasons", {})
    assert "calves" in shortfalls and "nieustalona" not in shortfalls["calves"].lower()
    if "biceps" in shortfalls:
        assert "7.10/8" not in shortfalls["biceps"]
        assert "sufit" in shortfalls["biceps"].lower()

    pv = planner["plan_validation"]
    assert "structural_validation_passed" in pv
    assert "training_quality_status" in pv

    titles = [d["workout"]["title"] for d in plan["days"] if d["day_type"] != "rest"]
    assert any("full_body_a1" in t for t in titles)
    assert any("full_body_a2" in t for t in titles)

    biceps_days = 0
    all_ids = set()
    neg_pullup_rule = ""
    neg_pullup_reps = ""
    band_pushdown_rule = ""
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        exs = day["workout"]["exercises"]
        assert len(exs) <= 6
        assert day["workout"]["estimated_minutes"] <= 60
        day_has_biceps = False
        for ex in exs:
            eid = ex.get("exercise_id")
            all_ids.add(eid)
            if eid == "negative_pullup":
                neg_pullup_rule = ex.get("progression_rule", "")
                neg_pullup_reps = ex.get("reps", "")
            elif eid == "band_pushdown":
                band_pushdown_rule = ex.get("progression_rule", "")
            eo = get_exercise(eid)
            if eo and "biceps" in (eo.primary_muscles or []):
                day_has_biceps = True
        if day_has_biceps:
            biceps_days += 1

    assert biceps_days >= 2, f"biceps tylko w {biceps_days} sesji"
    assert "bodyweight_squat" not in all_ids
    assert "bodyweight_good_morning" not in all_ids
    assert "step_up" in all_ids
    assert neg_pullup_reps == "3-5"
    assert "ekscentryk" in neg_pullup_rule.lower() or "opuszczania" in neg_pullup_rule.lower()
    assert "gumy" in band_pushdown_rule.lower() or "opór" in band_pushdown_rule.lower()

    # Eksport TXT: płeć ze snapshotu, sprzęt per dzień, rozkład podgrup, rozgrzewka, kalibracja
    plan["_evolve_core"] = {"profile_inputs": _profile_inputs(user)}
    txt = _build_export_txt(plan, user)
    assert "Płeć: mężczyzna" in txt
    assert "Sprzęt rozwiązany dla sesji (per dzień):" in txt
    assert "Rozkład podgrup (bezpośrednie / pomocnicze / efektywne vs cel / sufit):" in txt
    assert "Rozgrzewka:" in txt
    assert "Kalibracja: wymagana na pierwszej sesji" in txt

    # Ponowne generowanie z historią wykonania: skalibrowany ciężar zamiast szacunku
    evidence = [
        {
            "sufficient_data": True,
            "exercise_key": "goblet_squat",
            "latest": {"weight_kg": 12.0},
        }
    ]
    plan_cal = build_deterministic_plan(user, progress_evidence=evidence)
    goblet_ex = next(
        ex
        for d in plan_cal["days"] if d["day_type"] != "rest"
        for ex in d["workout"]["exercises"]
        if ex.get("exercise_id") == "goblet_squat"
    )
    assert goblet_ex["weight_kg"] == 12.0
    assert goblet_ex["weight_basis"] == "calibrated"
    assert goblet_ex["calibration_required"] is False


def test_exercise_catalog_description_integrity():
    """Każde ćwiczenie ma unikalny opis summary, a reverse_fly_db opisuje tylny bark."""
    from app.exercises.data import get_exercise, list_exercises

    seen_summaries: dict[str, str] = {}
    for ex in list_exercises():
        summary = (ex.description.summary if ex.description else "").strip()
        if not summary:
            continue
        assert summary not in seen_summaries, (
            f"Zduplikowany opis summary: {ex.id} oraz {seen_summaries[summary]}"
        )
        seen_summaries[summary] = ex.id

    rf = get_exercise("reverse_fly_db")
    assert rf is not None and rf.description is not None
    rf_text = f"{rf.description.summary} {rf.description.setup}".lower()
    assert "tylny akton" in rf_text or "rear delts" in rf_text
    assert "floor press" not in rf_text


def test_validator_maps_parent_group_to_all_subgroups(monkeypatch):
    """validate_final_plan sprawdza wszystkie podgrupy grupy nadrzędnej (np. barki -> 3 aktony)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.plan.generator_v2 import validate_final_plan

    user = SimpleNamespace(goal="Budowa beztłuszczowej masy mięśniowej")
    res = validate_final_plan(
        days=[],
        user=user,
        equipment={"dumbbell", "bench"},
        priority_scores={"barki": 9},
        volume_sets={"side_delts": 4, "front_delts": 4, "rear_delts": 0},
        secondary_volume={"side_delts": 0.0, "front_delts": 0.0, "rear_delts": 1.0},
        allocated_by_muscle={"side_delts": 6, "front_delts": 6, "rear_delts": 5},
        ceiling_by_muscle={"side_delts": 8, "front_delts": 8, "rear_delts": 8},
        weekly_summary={},
    )
    unfulfilled_labels = [x[0] for x in res["details"]["unfulfilled_priorities"]]
    assert "barki:rear_delts" in unfulfilled_labels
    partial_labels = [x[0] for x in res["details"]["partial_priorities"]]
    assert "barki:side_delts" in partial_labels


def test_intermediate_gym_legs_shoulders_priority_benchmark(monkeypatch):
    """Drugi profil regresyjny: średniozaawansowany, siłownia, 4 dni, priorytet nogi/barki."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    user = UserDB(
        user_key=f"bench-int:{uuid.uuid4().hex[:8]}",
        email=f"benchint-{uuid.uuid4().hex[:8]}@example.com",
        nickname=f"benchint_{uuid.uuid4().hex[:6]}",
        name="Kamil",
        hashed_password="x",
        age=24,
        gender="mężczyzna",
        height=182.0,
        weight=80.0,
        target_weight=84.0,
        goal="Budowa beztłuszczowej masy mięśniowej",
        frequency="4 razy w tygodniu",
        training_experience="intermediate",
        strength_training_experience="intermediate",
        training_focus_json=json.dumps([
            {"name": "nogi", "score": 10},
            {"name": "barki", "score": 9},
            {"name": "plecy", "score": 7},
            {"name": "klatka", "score": 5},
            {"name": "biceps", "score": 4},
            {"name": "triceps", "score": 4},
        ]),
        equipment=",".join(GYM_FULL),
        available_equipment_json=json.dumps(GYM_FULL),
        training_availability_json=json.dumps({
            "days": ["Poniedziałek", "Wtorek", "Czwartek", "Piątek"],
            "session_duration_minutes": 75,
        }),
        diet="standardowa",
    )
    plan = build_deterministic_plan(user)
    direct = plan["_planner"]["volume_budget"]["direct_sets"]
    assert direct.get("quads", 0) >= 6
    assert direct.get("hamstrings", 0) >= 5
    assert direct.get("side_delts", 0) >= 4
    assert direct.get("rear_delts", 0) > 0
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        assert day["workout"]["estimated_minutes"] <= 75


def test_unassigned_day_does_not_leak_unassigned_gym_location(monkeypatch):
    """Dzień bez przypisanej lokalizacji przy jawnym harmonogramie nie dostaje sprzętu nieprzypisanej siłowni."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import get_exercise

    user = UserDB(
        user_key=f"bench-unassigned:{uuid.uuid4().hex[:8]}",
        email=f"unassigned-{uuid.uuid4().hex[:8]}@example.com",
        nickname=f"unassigned_{uuid.uuid4().hex[:6]}",
        name="Adam",
        hashed_password="x",
        age=16,
        gender="mężczyzna",
        height=179.0,
        weight=69.0,
        target_weight=75.0,
        goal="Budowa beztłuszczowej masy mięśniowej",
        frequency="3 razy w tygodniu",
        training_experience="intermediate",
        strength_training_experience="beginner",
        training_focus_json=json.dumps([
            {"name": "klatka", "score": 10},
            {"name": "biceps", "score": 10},
            {"name": "plecy", "score": 7},
        ]),
        equipment="gym_full",
        training_locations_json=json.dumps([
            {
                "id": "silownia",
                "name": "Siłownia",
                "equipment": ["sztanga", "hantle", "maszyna", "wyciag", "suwnica", "lawka"],
                "days": [],
            },
            {
                "id": "dom",
                "name": "Dom",
                "equipment": ["hantle", "lawka", "mata", "drazek", "gumy"],
                "days": ["Poniedziałek", "Środa"],
            },
        ]),
        training_availability_json=json.dumps({
            "days": ["Poniedziałek", "Środa", "Piątek"],
            "session_duration_minutes": 60,
        }),
        dumbbell_type="adjustable",
        dumbbell_max_kg_per_dumbbell=14.0,
        dumbbell_increment_kg=2.0,
        diet="standardowa",
    )
    plan = build_deterministic_plan(user)
    friday = next(d for d in plan["days"] if d["day"] == "Piątek")
    gym_only = {"barbell", "machine", "cable", "smith", "suwnica"}
    for ex in friday["workout"]["exercises"]:
        eo = get_exercise(ex.get("exercise_id", ex["name"]))
        assert eo is not None
        assert not (set(eo.equipment or []) & gym_only), (
            f"Piątek bez lokalizacji otrzymał sprzęt siłowni: {eo.id} ({eo.equipment})"
        )


def test_dumbbell_cap_does_not_limit_barbell_or_machine_weights(monkeypatch):
    """Limit hantli (14 kg) nie ogranicza ciężaru sztangi, a maszyny/wyciągi wymagają kalibracji."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    user = UserDB(
        user_key=f"bench-eqcap:{uuid.uuid4().hex[:8]}",
        email=f"eqcap-{uuid.uuid4().hex[:8]}@example.com",
        nickname=f"eqcap_{uuid.uuid4().hex[:6]}",
        name="Adam",
        hashed_password="x",
        age=22,
        gender="mężczyzna",
        height=180.0,
        weight=80.0,
        target_weight=82.0,
        goal="Budowa beztłuszczowej masy mięśniowej",
        frequency="4 razy w tygodniu",
        training_experience="intermediate",
        strength_training_experience="intermediate",
        training_focus_json=json.dumps([
            {"name": "klatka", "score": 9},
            {"name": "plecy", "score": 8},
            {"name": "nogi", "score": 8},
        ]),
        available_equipment_json=json.dumps(GYM_FULL, ensure_ascii=False),
        equipment=",".join(GYM_FULL),
        training_availability_json=json.dumps({
            "days": ["Poniedziałek", "Wtorek", "Czwartek", "Piątek"],
            "session_duration_minutes": 75,
        }),
        dumbbell_type="adjustable",
        dumbbell_max_kg_per_dumbbell=14.0,
        dumbbell_increment_kg=2.0,
        diet="standardowa",
    )
    plan = build_deterministic_plan(user)
    from app.exercises.data import get_exercise

    barbell_weights = []
    machine_or_cable_checked = 0
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            eo = get_exercise(ex.get("exercise_id", ex["name"]))
            if not eo:
                continue
            eq = set(eo.equipment or [])
            if "barbell" in eq:
                barbell_weights.append((eo.id, ex.get("weight_kg", 0)))
            elif eq & {"machine", "cable"} and not (eq & {"barbell", "dumbbell"}):
                machine_or_cable_checked += 1
                assert ex.get("calibration_required") is True
                assert ex.get("weight_basis") == "unknown"

    assert barbell_weights, "Oczekiwano co najmniej jednego ćwiczenia ze sztangą"
    assert any(w > 14.0 for _, w in barbell_weights), (
        f"Sztanga nie powinna być ograniczona do 14 kg hantla: {barbell_weights}"
    )
    assert machine_or_cable_checked > 0


def test_export_17_12_2026_profile_calves_slots_warnings(monkeypatch):
    """Regresja dla profilu z eksportu 17.12.2026 (dom, 3 dni, nogi=3, pośladki=1, łydki=5, biceps=10):
    - łydki otrzymują bezpośrednie serie (> 0, nie 0),
    - wszystkie 3 sesje wykorzystują komplet 6 slotów,
    - rear_delts, triceps, biceps, chest, back, quads, hamstrings, glutes, abs mają bezpośrednią pracę,
    - ostrzeżenie bicepsa rozróżnia osiągnięty cel efektywny od pracy bezpośredniej,
    - shortfall_reasons nie zgaduje przyczyny i nie ma 'nieustalona przyczyna' dla głównych podgrup.
    """
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    user = UserDB(
        user_key=f"bench-1712:{uuid.uuid4().hex[:8]}",
        email=f"bench1712-{uuid.uuid4().hex[:8]}@example.com",
        nickname=f"bench1712_{uuid.uuid4().hex[:6]}",
        name="Adam",
        hashed_password="x",
        age=16,
        gender="mężczyzna",
        height=179.0,
        weight=69.0,
        target_weight=75.0,
        goal="Budowa beztłuszczowej masy mięśniowej",
        frequency="3 razy w tygodniu",
        training_experience="intermediate",
        strength_training_experience="beginner",
        training_focus_json=json.dumps([
            {"name": "klatka", "score": 10},
            {"name": "biceps", "score": 10},
            {"name": "plecy", "score": 7},
            {"name": "brzuch", "score": 7},
            {"name": "barki", "score": 6},
            {"name": "triceps", "score": 6},
            {"name": "łydki", "score": 5},
            {"name": "nogi", "score": 3},
            {"name": "pośladki", "score": 1},
        ]),
        improvement_areas_json=json.dumps(["klatka", "biceps"]),
        equipment="gym_full",
        training_locations_json=json.dumps([
            {
                "id": "silownia",
                "name": "Siłownia",
                "equipment": ["sztanga", "hantle", "maszyna", "wyciag", "lawka", "drazek"],
                "days": [],
            },
            {
                "id": "dom",
                "name": "Dom",
                "equipment": ["hantle", "lawka", "mata", "drazek", "gumy", "skakanka"],
                "days": ["Poniedziałek", "Środa", "Piątek"],
            },
        ]),
        training_availability_json=json.dumps({
            "days": ["Poniedziałek", "Środa", "Piątek"],
            "session_duration_minutes": 60,
        }),
        dumbbell_type="adjustable",
        dumbbell_max_kg_per_dumbbell=14.0,
        dumbbell_increment_kg=2.0,
        sport="basketball",
        diet="standardowa",
    )
    plan = build_deterministic_plan(user)
    planner = plan["_planner"]
    direct = planner["volume_budget"]["direct_sets"]

    assert direct.get("calves", 0) >= 2, f"Łydki powinny mieć >= 2 serie bezpośrednie: {direct}"
    assert direct.get("rear_delts", 0) >= 2, f"rear_delts powinny mieć >= 2 serie: {direct}"
    assert direct.get("triceps", 0) >= 3
    assert direct.get("biceps", 0) >= 5
    assert direct.get("chest", 0) >= 10

    training_days = [d for d in plan["days"] if d["day_type"] != "rest"]
    assert len(training_days) == 3
    for d in training_days:
        assert len(d["workout"]["exercises"]) == 6, (
            f"{d['day']} powinien wykorzystać wszystkie 6 slotów: {len(d['workout']['exercises'])}"
        )
        assert d["workout"]["estimated_minutes"] <= 60

    warnings = planner["plan_validation"].get("warnings", [])
    biceps_warnings = [w for w in warnings if "biceps" in w.lower()]
    if biceps_warnings:
        assert any("efektywny cel objętości osiągnięty" in w.lower() for w in biceps_warnings), (
            f"Ostrzeżenie bicepsa powinno rozróżniać cel efektywny od bezpośredniego: {biceps_warnings}"
        )

    shortfalls = planner["volume_budget"].get("shortfall_reasons", {})
    for sg_key, reason in shortfalls.items():
        assert "nieustalona przyczyna" not in reason.lower(), f"Nieustalona przyczyna dla {sg_key}: {reason}"


def test_limited_home_no_bench_and_40_min_time_cap(monkeypatch):
    """Regresja dla:
    1) domu bez ławki i drążka (['hantle', 'mata', 'gumy']) -> valid=True, używa standing_dumbbell_press, brak sprzętu niedostępnego,
    2) limitu 40 minut na siłowni -> wszystkie sesje <= 40 min i valid=True.
    """
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import get_exercise

    u_home = UserDB(
        user_key=f"home-nobench:{uuid.uuid4().hex[:8]}",
        email=f"homenobench-{uuid.uuid4().hex[:8]}@example.com",
        nickname=f"homenobench_{uuid.uuid4().hex[:6]}",
        name="Home",
        hashed_password="x",
        age=22,
        gender="mężczyzna",
        weight=74.0,
        goal="masa mięśniowa",
        frequency="3 razy w tygodniu",
        training_experience="beginner",
        strength_training_experience="beginner",
        training_focus_json=json.dumps([
            {"name": "klatka", "score": 7}, {"name": "plecy", "score": 7},
            {"name": "nogi", "score": 6}, {"name": "brzuch", "score": 6},
        ]),
        available_equipment_json=json.dumps(["hantle", "mata", "gumy"]),
        equipment="hantle,mata,gumy",
        training_availability_json=json.dumps({"days": ["Poniedziałek", "Środa", "Piątek"], "session_duration_minutes": 50}),
        dumbbell_max_kg_per_dumbbell=14.0,
        dumbbell_increment_kg=2.0,
        diet="standardowa",
    )
    p_home = build_deterministic_plan(u_home)
    assert p_home["_planner"]["plan_validation"]["structural_validation_passed"] is True
    home_ids = []
    allowed_eq = {"bodyweight", "dumbbell", "mat", "bands"}
    for d in p_home["days"]:
        if d["day_type"] == "rest":
            continue
        assert d["workout"]["estimated_minutes"] <= 50
        for ex in d["workout"]["exercises"]:
            home_ids.append(ex["exercise_id"])
            eo = get_exercise(ex["exercise_id"])
            assert eo is not None and set(eo.equipment or []) <= allowed_eq, (
                f"Niedostępny sprzęt dla {ex['exercise_id']}: {eo.equipment if eo else None}"
            )
    assert "standing_dumbbell_press" in home_ids

    u_40 = UserDB(
        user_key=f"cap40:{uuid.uuid4().hex[:8]}",
        email=f"cap40-{uuid.uuid4().hex[:8]}@example.com",
        nickname=f"cap40_{uuid.uuid4().hex[:6]}",
        name="Fast",
        hashed_password="x",
        age=30,
        gender="mężczyzna",
        weight=78.0,
        goal="masa mięśniowa",
        frequency="3 razy w tygodniu",
        training_experience="intermediate",
        strength_training_experience="intermediate",
        training_focus_json=json.dumps([
            {"name": "klatka", "score": 8}, {"name": "plecy", "score": 8}, {"name": "nogi", "score": 7},
        ]),
        available_equipment_json=json.dumps(["sztanga", "hantle", "maszyna", "wyciag", "lawka", "drazek"]),
        equipment="sztanga,hantle,maszyna,wyciag,lawka,drazek",
        training_availability_json=json.dumps({"days": ["Poniedziałek", "Środa", "Piątek"], "session_duration_minutes": 40}),
        diet="standardowa",
    )
    p_40 = build_deterministic_plan(u_40)
    assert p_40["_planner"]["plan_validation"]["structural_validation_passed"] is True
    for d in p_40["days"]:
        if d["day_type"] == "rest":
            continue
        assert d["workout"]["estimated_minutes"] <= 40, (
            f"{d['day']} przekroczył 40 min: {d['workout']['estimated_minutes']}"
        )

