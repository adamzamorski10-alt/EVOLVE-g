"""Testy eksportu planu treningowego do pliku .txt (UTF-8)."""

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

PLAN_WITH_SNAPSHOT = {
    "generated_at": "2026-12-11T22:00:00",
    "source": "deterministic-v2",
    "days": [
        {
            "day": "Poniedziałek",
            "day_type": "workout",
            "workout": {
                "title": "Trening A — Klatka i triceps",
                "focus": "Klatka",
                "estimated_minutes": 60,
                "locations": [{"name": "Siłownia"}],
                "exercises": [
                    {
                        "exercise_key": "dumbbell_bench_press",
                        "name": "Wyciskanie hantli leżąc",
                        "sets": 3,
                        "reps": "8-10",
                        "reps_range": "8-10",
                        "weight_kg": 12.0,
                        "weight_basis": "estimated",
                        "weight_instruction": "Dobierz tak, by completing wszystkie serie z RIR 2-3.",
                        "target_rir": "2-3",
                        "target_rpe": "7.0-8.0",
                        "rest_seconds": 90,
                        "tempo": "2-1-1",
                        "how_to": "Leżąc na ławce, wyciskaj hantle nad klatkę.",
                        "notes": "Zachowaj pełny zakres ruchu.",
                        "progression_rule": "Gdy wykonasz wszystkie serie z RIR 2-3, zwiększ ciężar o 2.5 kg.",
                        "primary_muscles": ["klatka", "triceps"],
                        "effort": "umiarkowany",
                        "calibration_required": False,
                    },
                    {
                        "exercise_key": "dumbbell_overhead_press",
                        "name": "Wyciskanie hantli nad głowę",
                        "sets": 3,
                        "reps": "10",
                        "weight_kg": 8.0,
                        "weight_basis": "estimated",
                        "target_rir": "2",
                        "rest_seconds": 60,
                        "how_to": "",
                        "notes": "",
                        "progression_rule": "",
                        "primary_muscles": ["barki"],
                    },
                ],
            },
        },
        {
            "day": "Wtorek",
            "day_type": "rest",
            "workout": {},
        },
    ],
    "_evolve_core": {
        "schema_version": 2,
        "planning_source": "deterministic-v2",
        "git_sha": "d7cd4e4abc123",
        "profile_inputs": {
            "age": 28,
            "weight": 80.0,
            "target_weight": 85.0,
            "goal": "masa mięśniowa",
            "frequency": "3",
            "training_experience": "intermediate",
            "strength_training_experience": "intermediate",
            "training_focus": ["klatka", "plecy"],
            "improvement_areas": ["barki"],
            "available_equipment": ["dumbbell", "bench"],
            "avoid_exercises": [],
            "equipment": "dumbbells",
            "health_limitations": "",
            "injuries": [],
            "sport_focus": "koszykówka",
            "sport_specialization": "rzuty",
            "sport_training_days": ["Czwartek"],
            "sport_training_schedule": {"Czwartek": {"start": "18:00", "end": "20:00"}},
            "basketball_position": "rozgrywający",
            "dumbbell_type": "regulowane",
            "dumbbell_max_kg_per_dumbbell": 24.0,
            "dumbbell_increment_kg": 2.5,
            "training_availability": {
                "days": ["Poniedziałek", "Środa", "Piątek"],
                "session_duration_minutes": 60,
                "windows": {"Poniedziałek": {"start": "17:00", "end": "19:00"}},
            },
            "training_locations": [{"id": "loc1", "name": "Siłownia", "equipment": ["dumbbell", "bench"]}],
        },
        "assessment_inputs": {
            "training_level": "intermediate",
            "recovery_score": 7,
        },
    },
    "_planner": {
        "weekly_summary": {"total_sets": 12},
        "volume_budget": {"klatka": 10},
        "notes": ["Uwaga testowa generatora."],
    },
}

PLAN_EMPTY_DAYS = {
    "generated_at": "2026-12-11T22:00:00",
    "source": "deterministic-v2",
    "days": [],
    "_evolve_core": {
        "schema_version": 2,
        "planning_source": "deterministic-v2",
        "profile_inputs": {"age": 30, "weight": 70.0, "goal": "siła"},
    },
}


def _seed_user(*, weekly_plan_json=None) -> tuple[str, str]:
    suffix = uuid.uuid4().hex[:10]
    fields = {
        "user_key": f"export:{suffix}",
        "email": f"export-{suffix}@example.com",
        "nickname": f"export_{suffix}",
        "name": "Jan Testowy",
        "hashed_password": "x",
        "is_active": True,
        "token_version": 1,
        "role": "free_user",
        "plan": "free",
        "equipment": "dumbbells",
        "age": 99,
        "gender": "mężczyzna",
        "weight": 99.0,
        "height": 199.0,
        "goal": "bieżący cel (zmieniony)",
        "target_weight": 99.0,
        "frequency": "9",
    }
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


def _assert_export_ok(resp) -> str:
    assert resp.status_code == 200, resp.text
    assert resp.headers.get("content-type", "").startswith("text/plain"), resp.headers.get("content-type")
    assert "charset=utf-8" in resp.headers.get("content-type", ""), resp.headers.get("content-type")
    cd = resp.headers.get("content-disposition", "")
    assert "attachment" in cd, cd
    assert ".txt" in cd, cd
    body = resp.content.decode("utf-8")
    assert body, "Eksportowany plik nie może być pusty"
    return body


# ── Brak planu ──


def test_export_txt_requires_existing_plan():
    _, token = _seed_user()  # brak weekly_plan_json
    resp = client.get("/app/plan/export-txt", headers=_auth_headers(token))
    assert resp.status_code == 404, resp.text


# ── Kodowanie i pobieranie pliku ──


def test_export_txt_returns_utf8_file_with_disposition():
    user_id, token = _seed_user(weekly_plan_json=PLAN_WITH_SNAPSHOT)
    resp = client.get("/app/plan/export-txt", headers=_auth_headers(token))
    body = _assert_export_ok(resp)
    cd = resp.headers.get("content-disposition", "")
    assert f"EVOLVE_Training_Plan_{datetime.now().date().isoformat()}.txt" in cd, cd
    assert "EVOLVE — EKSPORT PLANU TRENINGOWEGO" in body
    assert "Koniec eksportu" in body


def test_export_txt_keeps_plan_name_separate_from_generator_version():
    named_plan = json.loads(json.dumps(PLAN_WITH_SNAPSHOT))
    named_plan["plan_name"] = "Mój plan siłowy"
    _, token = _seed_user(weekly_plan_json=named_plan)

    body = _assert_export_ok(client.get("/app/plan/export-txt", headers=_auth_headers(token)))

    assert "Nazwa planu: Mój plan siłowy" in body
    assert "Silnik planu: deterministic-v2" in body
    assert "Kod źródłowy (git): d7cd4e4abc" in body


# ── Sekcja A: dane użytkownika ze snapshotu ──


def test_export_txt_includes_user_profile_from_snapshot():
    _, token = _seed_user(weekly_plan_json=PLAN_WITH_SNAPSHOT)
    body = _assert_export_ok(client.get("/app/plan/export-txt", headers=_auth_headers(token)))

    assert "A. INFORMACJE O UŻYTKOWNIKU" in body
    assert "Wiek: 28 lat" in body
    assert "Masa ciała: 80.0 kg" in body
    assert "Docelowa masa ciała: 85.0 kg" in body
    assert "Cel treningowy: masa mięśniowa" in body
    assert "Częstotliwość treningów: 3" in body
    assert "Poziom zaawansowania (trening_experience): intermediate" in body
    assert "Priorytety mięśniowe: klatka, plecy" in body
    assert "Dostępny sprzęt: dumbbell, bench" in body
    assert "Sport: koszykówka" in body
    assert "Czas sesji: 60 min" in body
    # Polskie znaki poprawnie zakodowane (UTF-8)
    assert "Siłownia" in body
    assert "rzuty" in body


def test_export_txt_shows_bieżące_dane_konta_dla_imie_plec_wzrost():
    _, token = _seed_user(weekly_plan_json=PLAN_WITH_SNAPSHOT)
    body = _assert_export_ok(client.get("/app/plan/export-txt", headers=_auth_headers(token)))

    # Imię/płeć/wzrost nie są częścią snapshotu wejść generatora — pokazano bieżące dane konta.
    assert "Bieżące dane konta" in body
    assert "Imię: Jan Testowy" in body
    assert "Płeć: mężczyzna" in body
    assert "Wzrost: 199.0 cm" in body
    # Nie podsunięto bieżącej wagi/celu zamiast snapshotu
    assert "Masa ciała: 80.0 kg" in body
    assert "Cel treningowy: masa mięśniowa" in body


# ── Sekcja B: informacje o planie ──


def test_export_txt_includes_plan_info_and_day_split():
    _, token = _seed_user(weekly_plan_json=PLAN_WITH_SNAPSHOT)
    body = _assert_export_ok(client.get("/app/plan/export-txt", headers=_auth_headers(token)))

    assert "B. INFORMACJE O PLANIE" in body
    assert "Data wygenerowania: 2026-12-11T22:00:00" in body
    assert "Liczba dni w planie: 2" in body
    assert "Liczba dni treningowych: 1" in body
    assert "Liczba dni regeneracji: 1" in body
    assert "1. Poniedziałek (trening): Trening A — Klatka i triceps" in body
    assert "2. Wtorek (regeneracja / odpoczynek): —" in body


# ── Sekcja C: szczegółowy plan treningowy ──


def test_export_txt_formats_training_and_rest_days():
    _, token = _seed_user(weekly_plan_json=PLAN_WITH_SNAPSHOT)
    body = _assert_export_ok(client.get("/app/plan/export-txt", headers=_auth_headers(token)))

    assert "C. SZCZEGÓŁOWY PLAN TRENINGOWY" in body
    assert "Dzień 1 — Poniedziałek (trening siłowy)" in body
    assert "Tytuł: Trening A — Klatka i triceps" in body
    assert "Kierunek: Klatka" in body
    assert "Szacowany czas: 60 min" in body
    assert "Lokalizacja/e: Siłownia" in body

    # Pierwsze ćwiczenie — pełny zestaw pól
    assert "1. Wyciskanie hantli leżąc" in body
    assert "Klucz ćwiczenia: dumbbell_bench_press" in body
    assert "Serie: 3" in body
    assert "Zakres powtórzeń: 8-10" in body
    assert "Sugerowany ciężar początkowy: 12.0 kg (estimated)" in body
    assert "Wskazówka doboru ciężaru: Dobierz tak, by completing wszystkie serie z RIR 2-3." in body
    assert "Docelowe wysiłek: RIR 2-3 / RPE 7.0-8.0" in body
    assert "Przerwa między seriami: 90 s" in body
    assert "Tempo: 2-1-1" in body
    assert "Wskazówki wykonania (how_to): Leżąc na ławce, wyciskaj hantle nad klatkę." in body
    assert "Uwagi (notes): Zachowaj pełny zakres ruchu." in body
    assert "Partie mięśniowe: klatka, triceps" in body
    assert "Zasada progresji: Gdy wykonasz wszystkie serie z RIR 2-3, zwiększ ciężar o 2.5 kg." in body
    assert "Kalibracja: wymagana na pierwszej sesji" not in body

    # Drugie ćwiczenie — mniej pól, brak calificacji
    assert "2. Wyciskanie hantli nad głowę" in body
    assert "Docelowe wysiłek: RIR 2" in body
    assert "Przerwa między seriami: 60 s" in body

    # Dzień odpoczynku
    assert "Dzień 2 — Wtorek" in body
    assert "Typ: regeneracja / odpoczynek" in body


def test_export_txt_empty_days_handled_gracefully():
    _, token = _seed_user(weekly_plan_json=PLAN_EMPTY_DAYS)
    resp = client.get("/app/plan/export-txt", headers=_auth_headers(token))
    assert resp.status_code == 404, resp.text
    assert "pusty" in resp.json().get("detail", "").lower()


# ── Sekcja D: progresja i zalecenia ──


def test_export_txt_includes_progression_and_recommendations():
    _, token = _seed_user(weekly_plan_json=PLAN_WITH_SNAPSHOT)
    body = _assert_export_ok(client.get("/app/plan/export-txt", headers=_auth_headers(token)))

    assert "D. PROGRESJA I ZALECENIA" in body
    assert "Zasady progresji:" in body
    assert "Zwiększaj ciężar lub liczbę powtórzeń tylko przy zachowaniu założonego RIR/RPE" in body
    assert "Intensywność i regeneracja:" in body
    assert "Wynik regeneracji z oceny: 7 / 10" in body
    assert "Pozostałe zalecenia zapisane w planie:" in body
    assert "Uwaga testowa generatora." in body


# ── Bezpieczeństwo: brak poufnych danych i identyfikatorów wewnętrznych ──


def test_export_txt_excludes_secrets_and_internal_ids():
    _, token = _seed_user(weekly_plan_json=PLAN_WITH_SNAPSHOT)
    body = _assert_export_ok(client.get("/app/plan/export-txt", headers=_auth_headers(token)))

    assert "hasło" not in body.lower()
    assert "hashed_password" not in body
    assert "user_key" not in body
    assert "fingerprint" not in body.lower()


def test_export_txt_uses_snapshot_not_current_profile():
    """Zmiana profilu po wygenerowaniu planu nie wpływa na eksport (snapshot)."""
    user_id, token = _seed_user(weekly_plan_json=PLAN_WITH_SNAPSHOT)
    with Session(engine) as session:
        user = session.get(UserDB, user_id)
        user.age = 50
        user.weight = 110.0
        user.goal = "zmieniony cel bieżący"
        session.add(user)
        session.commit()

    body = _assert_export_ok(client.get("/app/plan/export-txt", headers=_auth_headers(token)))
    assert "Wiek: 28 lat" in body
    assert "Masa ciała: 80.0 kg" in body
    assert "Cel treningowy: masa mięśniowa" in body


def test_generate_invalidates_stale_git_sha_and_exports_new_plan():
    """Zmiana git_sha unieważnia zapisany weekly_plan_json nawet bez force=True,
    a eksport TXT odzwierciedla nowy plan (łydki w Środę, reverse_fly_db w Piątek) i aktualny SHA."""
    from app.models import AssessmentDB
    from app.plan.routes import _assessment_inputs, _fingerprint, _get_git_sha, _planning_progress_fingerprint, _profile_inputs

    uid = uuid.uuid4().hex[:8]
    with Session(engine) as session:
        user = UserDB(
            user_key=f"stale-sha:{uid}",
            email=f"stalesha-{uid}@example.com",
            nickname=f"stalesha_{uid}",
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
                {"name": "klatka", "score": 10}, {"name": "biceps", "score": 10},
                {"name": "plecy", "score": 7}, {"name": "brzuch", "score": 7},
                {"name": "barki", "score": 6}, {"name": "triceps", "score": 6},
                {"name": "łydki", "score": 5}, {"name": "nogi", "score": 3}, {"name": "pośladki", "score": 1},
            ]),
            improvement_areas_json=json.dumps(["klatka", "biceps"]),
            equipment="gym_full",
            training_locations_json=json.dumps([
                {"id": "silownia", "name": "Siłownia", "equipment": ["sztanga", "hantle", "maszyna", "wyciag", "lawka", "drazek"], "days": []},
                {"id": "dom", "name": "Dom", "equipment": ["hantle", "lawka", "mata", "drazek", "gumy", "skakanka"], "days": ["Poniedziałek", "Środa", "Piątek"]},
            ]),
            training_availability_json=json.dumps({
                "days": ["Poniedziałek", "Środa", "Piątek"],
                "session_duration_minutes": 60,
            }),
            dumbbell_type="adjustable",
            dumbbell_max_kg_per_dumbbell=14.0,
            dumbbell_increment_kg=2.0,
            sport_focus="basketball",
            diet="standardowa",
        )
        session.add(user)
        session.commit()
        session.refresh(user)

        ass = AssessmentDB(
            user_id=user.id,
            assessment_version=1,
            goal="Budowa beztłuszczowej masy mięśniowej",
            sessions_per_week=3,
            training_level="intermediate",
            age=16,
            weight_kg=69.0,
        )
        session.add(ass)
        session.commit()
        session.refresh(ass)

        # Zasymuluj stary plan z 73d7247469 z identycznymi fingerprintami wejść
        user.weekly_plan_json = json.dumps({
            "days": [],
            "_evolve_core": {
                "schema_version": 2,
                "planning_source": "deterministic-v2",
                "git_sha": "73d72474695812db469101f388994d19a64f82ff",
                "profile_fingerprint": _fingerprint(_profile_inputs(user)),
                "assessment_fingerprint": _fingerprint(_assessment_inputs(ass)),
                "progress_fingerprint": _planning_progress_fingerprint([]),
            },
        })
        session.add(user)
        session.commit()
        user_id = user.id
        user_email = user.email
        user_role = user.role

    token = create_access_token(user_id, user_email, user_role)
    resp = client.post("/app/plan/generate", json={}, headers=_auth_headers(token))
    assert resp.status_code == 200, resp.text
    gen_data = resp.json()
    assert gen_data.get("reused_existing") is False, "Plan powinien być przeliczony po zmianie git_sha"

    body = _assert_export_ok(client.get("/app/plan/export-txt", headers=_auth_headers(token)))
    expected_sha = str(_get_git_sha() or "")[:10]
    if expected_sha:
        assert f"Kod źródłowy (git): {expected_sha}" in body
    assert "Wspięcia na palce stojąc" in body
    assert "calves: bezp=2" in body
    assert "Odwodzenie hantli w opadzie" in body
    assert "Wejścia na ławkę z hantlami" not in body
    assert "zapas 10-15 s (pełna kontrola pozycji)" in body
    assert "RIR zapas" not in body
    assert "Brak szczegółowych zapisów intensywności/regeneracji." not in body
    assert "Docelowa intensywność w sesjach:" in body
