"""Testy trudnych przypadków (B3.22): konflikty priorytetów, ograniczony czas,
objętość i regeneracja. Weryfikują, że zabezpieczenia (sufit objętości, limit
ćwiczeń na sesję, limit czasu, zmęczenie krzyżowe) trzymają pod naciskiem.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app.plan.deterministic import build_deterministic_plan
from app.plan.generator_v2 import get_exercise


def _make_user(*, frequency, days, level, equipment_list, focus, goal="masa mięśniowa", age=25):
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
            "początkujący": "beginner",
            "beginner": "beginner",
            "średniozaawansowany": "intermediate",
            "intermediate": "intermediate",
            "zaawansowany": "advanced",
            "advanced": "advanced",
            "elite": "advanced",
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


def _plan(frequency, days, level, equipment_list, focus, *, recovery=None, hours=None, age=25):
    return build_deterministic_plan(
        _make_user(frequency=frequency, days=days, level=level,
                   equipment_list=equipment_list, focus=focus, age=age),
        _make_assessment(days=days, level=level, recovery=recovery, hours=hours, age=age),
    )


def _session_counts(plan):
    return {d["day"]: len(d["workout"]["exercises"]) for d in plan["days"]
            if d["day_type"] != "rest"}


def _session_minutes(plan):
    return {d["day"]: d["workout"].get("estimated_minutes", 0) for d in plan["days"]
            if d["day_type"] != "rest"}


def _sets_by_group(plan):
    out = {}
    for d in plan["days"]:
        if d["day_type"] == "rest":
            continue
        for ex in d["workout"]["exercises"]:
            eo = get_exercise(ex.get("exercise_id", ex["name"]))
            if eo is None or not eo.primary_muscles:
                continue
            key = eo.primary_muscles[0]
            out[key] = out.get(key, 0) + ex.get("sets", 0)
    return out


def test_hard_beginner_sessions_stay_within_exercise_limit(monkeypatch):
    """Początkujący: żadna sesja nie wychodzi poza limit ćwiczeń (R27: 3-6),
    nawet przy wysokim priorytecie wielu partii i pełnym sprzęcie."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    for focus in (
        ["klatka", "plecy", "nogi", "brzuch", "barki"],
        ["brzuch", "biceps", "klatka", "plecy", "nogi", "barki", "triceps"],
        ["barki", "biceps", "triceps", "brzuch", "klatka", "plecy", "nogi"],
    ):
        plan = _plan("3 dni", 3, "początkujący",
                     ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"],
                     focus, recovery=6)
        counts = _session_counts(plan)
        assert counts, f"brak sesji treningowych: {focus}"
        for day, n in counts.items():
            assert 3 <= n <= 6, (
                f"{focus} / {day}: {n} ćwiczeń poza limitem R27 (3-6)"
            )
        minutes = _session_minutes(plan)
        for day, m in minutes.items():
            assert m <= 60, f"{focus} / {day}: {m} min powyżej 60-minutowego capu"


def test_hard_high_priority_gets_direct_work_when_capacity(monkeypatch):
    """Wysoki priorytet (score >= 7) przy pustej objętości bezpośredniej i
    wolnym miejscu w sesji otrzymuje izolację — w granicach limitu ćwiczeń."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("2 dni", 2, "średniozaawansowany",
                 ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"],
                 ["brzuch", "plecy", "nogi", "klatka", "barki"], hours=5.0)
    sets = _sets_by_group(plan)
    assert sets.get("abs", 0) > 0, f"brzuch priorytetowy bez pracy bezpośredniej: {sets}"
    counts = _session_counts(plan)
    for day, n in counts.items():
        assert n <= 8, f"{day}: {n} ćwiczeń powyżej limitu"


def test_hard_demanding_sport_skips_leg_isolation(monkeypatch):
    """Demanding koszykówka dzień wcześniej → izolacje nóg pominięte, złożone
    zachowane (zmęczenie krzyżowe, regeneracja)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    import test_generator_v2_splits as tgs
    plan = tgs._plan_with_sport_b39(
        "4 dni", 4, "średniozaawansowany",
        ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"],
        ["klatka", "plecy", "nogi", "brzuch", "barki"],
        sport_days=["Poniedziałek"],
        sport_intensities={"Poniedziałek": "demanding"},
    )
    training_days = [d for d in plan["days"] if d["day_type"] != "rest"]
    tue = next(d for d in training_days if d["day"] == "Wtorek")
    leg_isolations = [ex["name"] for ex in tue["workout"]["exercises"]
                      if ("wspięcie" in ex["name"] or "curl" in ex["name"]
                          or "extension" in ex["name"])]
    assert len(leg_isolations) == 0, f"izolacje nóg mimo zmęczenia: {leg_isolations}"
    leg_compounds = [ex["name"] for ex in tue["workout"]["exercises"]
                     if any(k in ex["name"] for k in ("przysiad", "martwy", "wykrok"))]
    assert len(leg_compounds) > 0, "złożone nóg nie powinny zostać usunięte"


def test_hard_short_session_respects_time_cap(monkeypatch):
    """Krótki limit czasu sesji nie jest przekraczany."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("2 dni", 2, "początkujący",
                 ["hantle", "ławka", "gumy oporowe", "mat"],
                 ["klatka", "plecy", "nogi", "brzuch", "barki"], hours=1.0)
    minutes = _session_minutes(plan)
    for day, m in minutes.items():
        assert m <= 60, f"{day}: {m} min powyżej capu przy 1h na tydzień"


def test_hard_conflicting_priorities_higher_wins(monkeypatch):
    """Dwa priorytety i ograniczona liczba ćwiczeń: wyższy priorytet otrzymuje
    pracę bezpośrednią, niższy nie wypiera wyższego."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("2 dni", 2, "początkujący",
                 ["hantle", "ławka", "mat"],
                 ["brzuch", "barki", "klatka", "plecy", "nogi"], hours=3.0)
    sets = _sets_by_group(plan)
    assert sets.get("abs", 0) > 0, f"brzuch (score 10) bez pracy: {sets}"
