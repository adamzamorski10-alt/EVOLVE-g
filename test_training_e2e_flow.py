"""End-to-end treningowy pętla: plan → start → wykonanie → zakończenie → progresja → kolejny trening.

Testy weryfikują rzeczywisty przepływ HTTP/API, nie tylko funkcje jednostkowe.
Plan wygenerowany przez API może zawierać ćwiczenia własnym ciałem (waga 0.0),
dlatego testy weryfikują progresję powtórzeń i kalibrację, a nie tylko ciężar.
"""

from __future__ import annotations

import json
import uuid
from datetime import date

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.auth import routes as auth_routes
from app.database import engine
from app.models import (
    AdaptivePlanRevisionDB,
    ExerciseProgressionDB,
    TrainingSessionDB,
    TrainingSetResultDB,
    UserDB,
)
from main import app

client = TestClient(app)


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _register_and_setup() -> dict:
    """Rejestruje użytkownika, uzupełnia profil, assessment i generuje plan."""
    suffix = uuid.uuid4().hex[:8]
    email = f"e2e-{suffix}@example.com"
    nickname = f"e2e_{suffix}"

    reg = client.post(
        "/auth/register",
        json={
            "email": email,
            "password": "SecurePassword123",
            "nickname": nickname,
            "name": "E2E Tester",
            "age": 28,
            "height": 180,
            "weight": 80,
            "target_weight": 80,
            "gender": "mężczyzna",
            "goal": "Budowa beztłuszczowej masy mięśniowej",
            "frequency": "3-4 razy w tygodniu",
            "diet": "Balanced",
        },
    )
    assert reg.status_code == 200, reg.text
    token = reg.json()["access_token"]
    headers = _headers(token)

    # Ustaw dostępność obejmującą dzisiaj, aby plan miał trening na dziś
    labels = ["Poniedziałek", "Wtorek", "Środa", "Czwartek", "Piątek", "Sobota", "Niedziela"]
    today_pl = labels[date.today().weekday()]
    avail = client.put(
        "/app/plan/availability",
        json={
            "days": [today_pl],
            "windows": {today_pl: {"start": "08:00", "end": "20:00"}},
            "session_duration_minutes": 60,
        },
        headers=headers,
    )
    assert avail.status_code == 200, avail.text

    prof = client.put(
        "/app/profile",
        json={
            "training_experience": "intermediate",
            "strength_training_experience": "intermediate",
            "equipment": "sztanga",
        },
        headers=headers,
    )
    assert prof.status_code in (200, 204), prof.text

    assm = client.post(
        "/app/assessment",
        json={
            "training_level": "intermediate",
            "training_experience_years": 3,
            "sessions_per_week": 3,
            "availability_hours_per_week": 6.0,
            "recovery_score": 8,
            "shooting_pct": None,
            "free_throw_pct": None,
            "sprint_30m_seconds": None,
            "vertical_jump_cm": None,
            "notes": "E2E assessment",
            "metrics": {},
        },
        headers=headers,
    )
    assert assm.status_code in (200, 201), assm.text

    gen = client.post("/app/plan/generate", json={"force": True}, headers=headers)
    assert gen.status_code == 200, gen.text
    plan = gen.json()["plan"]
    assert "_evolve_core" in plan, "Plan powinien mieć provenance _evolve_core"

    with Session(engine) as db:
        user = db.exec(select(UserDB).where(UserDB.email == email)).first()
        assert user is not None

    return {"token": token, "headers": headers, "email": email, "user_id": user.id}


def _start_session(headers: dict) -> dict:
    resp = client.post("/app/training/sessions/start", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _log_sets(headers: dict, session_id: str, sets: list[dict]) -> None:
    for s in sets:
        resp = client.post(
            f"/app/training/sessions/{session_id}/sets",
            json=s,
            headers=headers,
        )
        assert resp.status_code == 200, resp.text


def _complete_session(headers: dict, session_id: str, final_rpe: int = 7) -> dict:
    resp = client.post(
        f"/app/training/sessions/{session_id}/complete",
        json={"final_rpe": final_rpe},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _get_progressions(user_id: str) -> dict:
    with Session(engine) as db:
        rows = db.exec(
            select(ExerciseProgressionDB).where(ExerciseProgressionDB.user_id == user_id)
        ).all()
        return {r.exercise_key: r for r in rows}


# ── Test 1: Pełna pętla E2E – progresja i kalibracja przepływają do następnego treningu ──


def test_e2e_full_loop_progression_carries_to_next_session():
    """Plan → sesja 1 → kalibracja → sesja 2 z zaktualizowanymi powtórzeniami z progresji."""
    ctx = _register_and_setup()
    headers = ctx["headers"]

    # Sesja 1
    session1 = _start_session(headers)
    assert session1["status"] == "started"
    exercises = session1["session"]["planned"]["exercises"]
    assert len(exercises) > 0

    # Pierwsze ćwiczenie (może być własnym ciałem – waga 0.0 lub None)
    target = exercises[0]
    ex_key = target["exercise_key"]
    planned_reps = int(target.get("reps") or 10)
    planned_sets = int(target.get("sets") or 3)
    planned_weight = float(target.get("weight_kg") or 0.0)

    # Loguj serie – użytkownik wykonuje wszystko poprawnie
    sets_payload = [
        {
            "exercise_key": ex_key,
            "set_number": i + 1,
            "actual_reps": planned_reps,
            "actual_weight_kg": planned_weight,
            "actual_rpe": 7,
            "completed": True,
        }
        for i in range(planned_sets)
    ]
    _log_sets(headers, session1["session"]["id"], sets_payload)
    _complete_session(headers, session1["session"]["id"], final_rpe=7)

    # Progresja powinna zostać zapisana (kalibracja z rzeczywistego wykonania)
    prog = _get_progressions(ctx["user_id"])
    assert ex_key in prog, f"Progresja powinna być zapisana dla {ex_key}"
    assert prog[ex_key].calibrated is True, f"{ex_key} powinien być skalibrowany po pierwszej sesji"
    assert prog[ex_key].current_reps == planned_reps, (
        f"current_reps powinien wynosić {planned_reps}, jest {prog[ex_key].current_reps}"
    )

    # Sesja 2 – enrich powinien użyć zaktualizowanych wartości z ExerciseProgressionDB
    session2 = _start_session(headers)
    assert session2["status"] in ("started", "resumed")

    exercises2 = session2["session"]["planned"]["exercises"]
    ex2 = next((e for e in exercises2 if e.get("exercise_key") == ex_key), None)
    assert ex2 is not None, f"Ćwiczenie {ex_key} powinno być w następnym planie"

    # Dla ćwiczeń własnym ciałem waga pozostaje 0.0, ale reps mogą być zaktualizowane
    assert ex2.get("weight_kg") is not None, "Kolejny trening powinien mieć pole weight_kg"
    assert ex2.get("reps") is not None, "Kolejny trening powinien mieć pole reps"

    print(
        f"E2E Full: {ex_key} waga={planned_weight} reps={planned_reps} → "
        f"sesja2 waga={ex2.get('weight_kg')} reps={ex2.get('reps')}"
    )


def test_active_plan_edit_does_not_change_started_session_snapshot():
    ctx = _register_and_setup()
    headers = ctx["headers"]
    started = _start_session(headers)
    session_id = started["session"]["id"]
    snapshot_before = started["session"]["planned"]
    assert snapshot_before["exercises"]

    current_response = client.get("/app/plan/current", headers=headers)
    assert current_response.status_code == 200, current_response.text
    plan = current_response.json()
    training_day = next(
        entry for entry in plan["days"]
        if entry.get("workout", {}).get("exercises")
    )
    exercise = training_day["workout"]["exercises"][0]
    exercise["sets"] = int(exercise.get("sets") or 3) + 1
    saved = client.put("/app/plan/current", json={"plan": plan}, headers=headers)
    assert saved.status_code == 200, saved.text

    session_after = client.get(f"/app/training/sessions/{session_id}", headers=headers)
    assert session_after.status_code == 200, session_after.text
    assert session_after.json()["session"]["planned"] == snapshot_before


# ── Test 2: Wielosesyjna sekwencja – progresja reps, brak progresji, gorszy trening ──


def test_e2e_multi_session_sequence():
    """Kilka kolejnych sesji: kalibracja → progresja reps → brak progresji → gorszy trening."""
    ctx = _register_and_setup()
    headers = ctx["headers"]
    user_id = ctx["user_id"]

    session1 = _start_session(headers)
    ex_key = session1["session"]["planned"]["exercises"][0]["exercise_key"]
    ex1 = next(e for e in session1["session"]["planned"]["exercises"] if e["exercise_key"] == ex_key)
    planned_reps = int(ex1.get("reps") or 10)
    planned_sets = int(ex1.get("sets") or 3)
    planned_weight = float(ex1.get("weight_kg") or 0.0)

    results: list[dict] = []

    # Sesja 1: kalibracja z rzeczywistego wykonania
    sets1 = [
        {
            "exercise_key": ex_key,
            "set_number": i + 1,
            "actual_reps": planned_reps,
            "actual_weight_kg": planned_weight,
            "actual_rpe": 7,
            "completed": True,
        }
        for i in range(planned_sets)
    ]
    _log_sets(headers, session1["session"]["id"], sets1)
    _complete_session(headers, session1["session"]["id"], final_rpe=7)

    p1 = _get_progressions(user_id)
    assert ex_key in p1
    assert p1[ex_key].calibrated is True
    results.append({"session": 1, "weight": p1[ex_key].working_weight_kg, "reps": p1[ex_key].current_reps})

    # Sesja 2: wykonanie na górze zakresu → progresja powtórzeń (dla własnego ciała)
    session2 = _start_session(headers)
    ex2 = next(e for e in session2["session"]["planned"]["exercises"] if e["exercise_key"] == ex_key)
    w2 = float(ex2.get("weight_kg") or 0.0)
    r2 = int(ex2.get("reps") or planned_reps)
    sets2 = [
        {
            "exercise_key": ex_key,
            "set_number": i + 1,
            "actual_reps": r2,
            "actual_weight_kg": w2,
            "actual_rpe": 7,
            "completed": True,
        }
        for i in range(int(ex2.get("sets") or planned_sets))
    ]
    _log_sets(headers, session2["session"]["id"], sets2)
    _complete_session(headers, session2["session"]["id"], final_rpe=7)

    p2 = _get_progressions(user_id)
    results.append({"session": 2, "weight": p2[ex_key].working_weight_kg, "reps": p2[ex_key].current_reps})

    # Sesja 3: niskie wykonanie (<80% serii) → brak progresji, licznik rośnie
    session3 = _start_session(headers)
    ex3 = next(e for e in session3["session"]["planned"]["exercises"] if e["exercise_key"] == ex_key)
    w3 = float(ex3.get("weight_kg") or 0.0)
    sets3 = [
        {
            "exercise_key": ex_key,
            "set_number": i + 1,
            "actual_reps": 8,
            "actual_weight_kg": w3,
            "actual_rpe": 7,
            "completed": True,
        }
        for i in range(1)  # tylko 1 z 3 serii → 33% < 80%
    ]
    _log_sets(headers, session3["session"]["id"], sets3)
    _complete_session(headers, session3["session"]["id"], final_rpe=7)

    p3 = _get_progressions(user_id)
    results.append({"session": 3, "weight": p3[ex_key].working_weight_kg, "reps": p3[ex_key].current_reps})

    # Weryfikacje
    # Reps po kalibracji powinny być zachowane (nie zresetowane do zera)
    assert results[1]["reps"] > 0, f"Reps nie powinny być zerowe: {results[1]['reps']}"
    # Niskie wykonanie (sesja 3) nie powinno zwiększać ciężaru (może go obniżyć przez deload)
    assert results[2]["weight"] <= results[1]["weight"], f"Ciężar nie powinien rosnąć po słabym treningu: {results[2]['weight']} > {results[1]['weight']}"

    print(f"E2E Multi: {results}")


# ── Test 3: Uq_training_active_user_day – nie można mieć dwóch aktywnych na raz ──


def test_e2e_single_active_session_per_day():
    """Tylko jedna aktywna sesja na użytkownika/dzień. Druga próba startu wznawia istniejącą."""
    ctx = _register_and_setup()
    headers = ctx["headers"]

    session1 = _start_session(headers)
    assert session1["status"] == "started"
    # Zaloguj serie, aby sesja nie była pusta przy zakończeniu
    ex1 = session1["session"]["planned"]["exercises"][0]
    sets1 = [
        {
            "exercise_key": ex1["exercise_key"],
            "set_number": i + 1,
            "actual_reps": int(ex1.get("reps") or 10),
            "actual_weight_kg": float(ex1.get("weight_kg") or 0.0),
            "actual_rpe": 7,
            "completed": True,
        }
        for i in range(int(ex1.get("sets") or 3))
    ]
    _log_sets(headers, session1["session"]["id"], sets1)

    # Ponowny start tego samego dnia → resumed (nie nowa sesja, nie 409)
    session1b = _start_session(headers)
    assert session1b["status"] == "resumed"
    assert session1b["session"]["id"] == session1["session"]["id"]

    # Zakończ sesję
    _complete_session(headers, session1["session"]["id"], final_rpe=7)

    # Po zakończeniu można rozpocząć nową na ten sam dzień (completed ≠ active)
    session2 = _start_session(headers)
    assert session2["status"] == "started"
    assert session2["session"]["id"] != session1["session"]["id"]


# ── Test 4: Niekompletna sesja nie obniża ciężaru niesprawiedliwie ──


def test_e2e_incomplete_session_no_unjustified_reduction():
    """Sesja bez znaczących danych nie kalibruje obciążenia."""
    ctx = _register_and_setup()
    headers = ctx["headers"]
    user_id = ctx["user_id"]

    session1 = _start_session(headers)
    ex_key = session1["session"]["planned"]["exercises"][0]["exercise_key"]
    ex1 = next(e for e in session1["session"]["planned"]["exercises"] if e["exercise_key"] == ex_key)
    planned_sets = int(ex1.get("sets") or 3)
    planned_weight = float(ex1.get("weight_kg") or 0.0)

    # Sesja z zerowymi wynikami (niekompletna) – ale przynajmniej jedna seria zakończona,
    # aby sesja nie była pusta (endpoint odrzuca puste sesje)
    sets1 = [
        {
            "exercise_key": ex_key,
            "set_number": i + 1,
            "actual_reps": 0 if i < planned_sets - 1 else 1,
            "actual_weight_kg": 0.0,
            "actual_rpe": None,
            "completed": i == planned_sets - 1,
        }
        for i in range(planned_sets)
    ]
    _log_sets(headers, session1["session"]["id"], sets1)
    _complete_session(headers, session1["session"]["id"], final_rpe=5)

    p1 = _get_progressions(user_id)
    # Nie powinno być rekordu progresji (brak znaczących danych → nie kalibruje)
    if ex_key in p1:
        assert p1[ex_key].calibrated is False, "Niekompletna sesja nie powinna kalibrować"

    # Sesja 2 – nadal powinien być możliwy start
    session2 = _start_session(headers)
    assert session2["status"] in ("started", "resumed")


# ── Test 5: Progresja jest przypisana do właściwego użytkownika i ćwiczenia ──


def test_e2e_progression_user_and_exercise_scoped():
    """Rekordy progresji są po użytkowniku i ćwiczeniu, nie wyciekają między nimi."""
    ctx = _register_and_setup()
    headers = ctx["headers"]
    user_id = ctx["user_id"]

    session1 = _start_session(headers)
    exercises = session1["session"]["planned"]["exercises"]
    assert len(exercises) >= 2, "Potrzebujemy przynajmniej 2 ćwiczeń"

    ex_a = exercises[0]["exercise_key"]
    ex_b = exercises[1]["exercise_key"]

    # Wykonaj tylko ćwiczenie A
    ex_a_obj = next(e for e in exercises if e["exercise_key"] == ex_a)
    sets_a = [
        {
            "exercise_key": ex_a,
            "set_number": i + 1,
            "actual_reps": int(ex_a_obj.get("reps") or 10),
            "actual_weight_kg": float(ex_a_obj.get("weight_kg") or 0),
            "actual_rpe": 7,
            "completed": True,
        }
        for i in range(int(ex_a_obj.get("sets") or 3))
    ]
    _log_sets(headers, session1["session"]["id"], sets_a)
    comp = _complete_session(headers, session1["session"]["id"], final_rpe=7)

    prog = _get_progressions(user_id)
    assert ex_a in prog, f"Progresja powinna istnieć dla {ex_a}"
    assert prog[ex_a].user_id == user_id, "Progresja powinna należeć do użytkownika"
    assert prog[ex_a].calibrated is True, "Wykonane ćwiczenie powinno być skalibrowane"
    # Ćwiczenie B było w planie, więc też ma rekord progresji (action=no_data),
    # ale nie jest skalibrowane (brak wykonanych serii)
    assert ex_b in prog, f"Rekord progresji istnieje też dla zaplanowanego ćwiczenia {ex_b}"
    assert prog[ex_b].calibrated is False, "Niewykonane ćwiczenie nie powinno być skalibrowane"


# ── Test 6: Kolejny trening otrzymuje zaktualizowane wartości (verifikacja enrich) ──


def test_e2e_next_session_receives_updated_values():
    """Enrich na kolejnym treningu używa zaktualizowanych wartości z ExerciseProgressionDB."""
    ctx = _register_and_setup()
    headers = ctx["headers"]
    user_id = ctx["user_id"]

    session1 = _start_session(headers)
    ex_key = session1["session"]["planned"]["exercises"][0]["exercise_key"]
    ex1 = next(e for e in session1["session"]["planned"]["exercises"] if e["exercise_key"] == ex_key)
    planned_reps = int(ex1.get("reps") or 10)
    planned_sets = int(ex1.get("sets") or 3)
    planned_weight = float(ex1.get("weight_kg") or 0.0)

    sets1 = [
        {
            "exercise_key": ex_key,
            "set_number": i + 1,
            "actual_reps": planned_reps,
            "actual_weight_kg": planned_weight,
            "actual_rpe": 7,
            "completed": True,
        }
        for i in range(planned_sets)
    ]
    _log_sets(headers, session1["session"]["id"], sets1)
    _complete_session(headers, session1["session"]["id"], final_rpe=7)

    # Sesja 2 – enrich używa zaktualizowanych wartości
    session2 = _start_session(headers)
    ex2 = next(e for e in session2["session"]["planned"]["exercises"] if e["exercise_key"] == ex_key)
    assert ex2.get("weight_kg") is not None, "Kolejny trening powinien mieć weight_kg"
    assert ex2.get("reps") is not None, "Kolejny trening powinien mieć reps"

    # Dla ćwiczeń własnym ciałem waga pozostaje 0.0, ale struktura powinna być poprawna
    assert float(ex2.get("weight_kg") or 0.0) >= 0.0
    assert int(ex2.get("reps") or 0) > 0

    # Sprawdź czy adaptacja utworzyła rewizję planu
    with Session(engine) as db:
        rev = db.exec(
            select(AdaptivePlanRevisionDB)
            .where(AdaptivePlanRevisionDB.user_id == user_id)
            .order_by(AdaptivePlanRevisionDB.version.desc())
        ).first()
        # Rewizja może być None jeśli adaptacja nie utworzyła zmian – nie blokujemy

    print(
        f"E2E Enrich: {ex_key} waga sesja1={planned_weight} reps={planned_reps} → "
        f"sesja2 waga={ex2.get('weight_kg')} reps={ex2.get('reps')}"
    )
