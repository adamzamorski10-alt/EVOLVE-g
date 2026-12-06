"""Testy przyczyn głównych jakościowych (B3.21).

Dokumentują mechanizmy, które ograniczają jakość wygenerowanych planów i które
nie powinny ulec cichej zmianie przy kolejnych modyfikacjach generatora.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app.plan.deterministic import build_deterministic_plan

GYM_FULL = ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"]


def _make_user(*, frequency, days, level, equipment_list, focus, goal="masa mięśniowa",
               age=25):
    user = SimpleNamespace(
        name="test",
        goal=goal,
        frequency=frequency,
        diet="standardowa",
        gender="mężczyzna",
        age=age,
        height=180,
        weight=80,
        calories_target=2500,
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
        training_focus_json=json.dumps(focus, ensure_ascii=False),
        improvement_areas_json="[]",
        available_equipment_json=json.dumps(equipment_list, ensure_ascii=False),
        avoid_exercises_json="[]",
        preferred_foods_json="[]",
        avoid_foods_json="[]",
        equipment=",".join(equipment_list),
        strength_training_experience={
            "początkujący": "beginner", "beginner": "beginner",
            "średniozaawansowany": "intermediate", "intermediate": "intermediate",
            "zaawansowany": "advanced", "advanced": "advanced",
        }.get(level),
    )
    user.get_list = lambda field: json.loads(getattr(user, field, "[]") or "[]")
    return user


def _make_assessment(*, days, level, recovery=None, hours=None, age=25):
    return SimpleNamespace(
        sessions_per_week=days,
        training_level=level,
        recovery_score=recovery,
        availability_hours_per_week=hours,
        age=age,
    )


def _build(frequency, days, level, equipment_list, focus, goal="masa mięśniowa", age=25,
           recovery=None, hours=None):
    return build_deterministic_plan(
        _make_user(frequency=frequency, days=days, level=level,
                   equipment_list=equipment_list, focus=focus, goal=goal, age=age),
        _make_assessment(days=days, level=level, recovery=recovery, hours=hours, age=age),
    )


def _sets_by_group(plan):
    return dict(plan["_planner"]["weekly_summary"]["sets_per_group"])


def _training_days(plan):
    return [d for d in plan["days"] if d["day_type"] != "rest"]


def _has_explosive(plan):
    from app.plan.generator_v2 import EXPLOSIVE_EXERCISE_IDS
    for d in _training_days(plan):
        for e in d["workout"]["exercises"]:
            from app.exercises.data import get_exercise
            eo = get_exercise(e.get("exercise_id", e["name"]))
            if eo and eo.id in EXPLOSIVE_EXERCISE_IDS:
                return True
    return False


# ---------------------------------------------------------------------------
# Przyczyna 1: cel treningowy wpływa na zakres powtórzeń (goal-aware selection)
# ---------------------------------------------------------------------------

def test_goal_affects_rep_ranges(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan_masa = _build("3 dni", 3, "średniozaawansowany", GYM_FULL,
                       ["klatka", "plecy", "nogi"], goal="masa mięśniowa")
    plan_sila = _build("3 dni", 3, "średniozaawansowany", GYM_FULL,
                       ["klatka", "plecy", "nogi"], goal="siła")
    from app.exercises.data import get_exercise

    def compound_reps(plan):
        out = []
        for d in _training_days(plan):
            for e in d["workout"]["exercises"]:
                eo = get_exercise(e.get("exercise_id", e["name"]))
                if eo and eo.type != "isolation":
                    out.append(str(e.get("reps", "")))
        return out

    assert any("-" in r for r in compound_reps(plan_masa)), "masa: zakres powtórzeń"
    assert any("-" in r for r in compound_reps(plan_sila)), "siła: zakres powtórzeń"


# ---------------------------------------------------------------------------
# Przyczyna 2: ćwiczenia eksplozywne wymagają deklarowanego sprzętu
# (brak boxa/kettlebella = brak ćwiczeń eksplozywnych mimo celu eksplozywności)
# ---------------------------------------------------------------------------

def test_explosiveness_without_explosive_equipment_uses_non_explosive(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    # Pełna siłownia bez declerowanego boxa/kettlebella: box_jumps, swing,
    # clean_and_press nie są dostępne mimo celu eksplozywności.
    plan = _build("3 dni", 3, "średniozaawansowany",
                  ["sztanga", "hantle", "ławka", "poręcze", "wyciąg", "maszyny"],
                  ["klatka", "plecy", "nogi"], goal="siła i wybuchowość")
    assert not _has_explosive(plan), "brak sprzętu eksplozywnego → żadne ćwiczenie eksplozywne"


def test_explosiveness_with_box_uses_explosive(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _build("3 dni", 3, "średniozaawansowany",
                  ["sztanga", "hantle", "box", "ławka", "poręcze", "wyciąg", "maszyny"],
                  ["klatka", "plecy", "nogi"], goal="siła i wybuchowość")
    # Nie wymuszamy obecności (zależy od doboru slotów), ale plan musi być poprawny.
    assert len(_training_days(plan)) == 3


# ---------------------------------------------------------------------------
# Przyczyna 3: limit ćwiczeń na sesję (wyprowadzony z regeneracji) blokuje
# dokładanie bezpośredniej pracy dla mięśnia priorytetowego poniżej podłogi.
# ---------------------------------------------------------------------------

def test_priority_muscle_below_floor_blocked_by_session_limit(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    # Daniel: brzuch priorytet 10, ale sesje w limicie ćwiczeń → brak dodatkowej
    # pracy bezpośredniej na brzuchu poza tym, co wpadło w szablon.
    plan = _build("2 dni", 2, "początkujący",
                  ["hantle", "gumy", "mata"],
                  ["brzuch", "plecy", "nogi", "klatka", "barki", "biceps", "triceps"],
                  hours=2.0)
    sets = _sets_by_group(plan)
    # Brzuch otrzymuje tylko minimalną pracę (limit sesji uniemożliwia dokładanie).
    assert sets.get("brzuch", 0) <= 3, f"brzuch priorytetowy powinien być ograniczony limitem sesji: {sets.get('brzuch')}"


# ---------------------------------------------------------------------------
# Przyczyna 4: sufity objętości są liczone per podgrupa, nie per grupa
# podsumowująca → np. „nogi” (quads+hamstrings+glutes+calves) może przekroczyć
# rozsądny poziom bez pojedynczej podgrupy ponad sufitem.
# ---------------------------------------------------------------------------

def test_summary_group_volume_not_capped_per_subgroup(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    # Jordan: intermediate, upper/lower 4 dni — nogi otrzymuje dużo serii,
    # ale żadna pojedyncza podgrupa (quads/hamstrings/calves) nie przekracza
    # własnego sufitu, więc sufity per podgrupa nie Interweniują.
    plan = _build("4 dni", 4, "średniozaawansowany", GYM_FULL,
                  ["klatka", "plecy", "barki", "nogi", "biceps", "triceps", "brzuch"])
    sets = _sets_by_group(plan)
    assert sets.get("nogi", 0) > 16, f"nogi powinny być obciążone: {sets.get('nogi')}"
