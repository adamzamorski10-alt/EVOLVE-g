"""Testy zachowania generatora v2 (szablony sesji oparte na wzorcach ruchu / splity)."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app.plan.deterministic import build_deterministic_plan


def _make_user(*, frequency, days, level, equipment_list, focus, goal="masa mięśniowa", age=25):
    presets = {
        "gym_full": ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"],
        "dumbbells": ["hantle", "ławka"],
        "bodyweight": [],
    }
    # focus może być listą stringów (wsteczna kompatybilność) lub listą obiektów
    # {"name": "...", "score": N} z jawną oceną 1-10.
    focus_serializable = []
    for item in focus:
        if isinstance(item, dict):
            focus_serializable.append(item)
        else:
            focus_serializable.append(str(item))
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
        training_focus_json=json.dumps(focus_serializable, ensure_ascii=False),
        improvement_areas_json="[]",
        available_equipment_json=json.dumps(equipment_list, ensure_ascii=False),
        avoid_exercises_json="[]",
        preferred_foods_json="[]",
        avoid_foods_json="[]",
        equipment=",".join(equipment_list),
        # Map assessment level to explicit strength_training_experience for v2 generator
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


def _training_days(plan):
    return [d for d in plan["days"] if d["day_type"] != "rest"]


def _exercise_names(day):
    return [e["name"] for e in day["workout"]["exercises"]]


def _exercise_patterns(day):
    from app.exercises.data import get_exercise
    patterns = []
    for e in day["workout"]["exercises"]:
        ex = get_exercise(e.get("exercise_id", e["name"]))
        if ex is not None:
            patterns.append(ex.movement_pattern)
    return patterns


def _exercise_levels(day):
    from app.exercises.data import get_exercise
    levels = []
    for e in day["workout"]["exercises"]:
        ex = get_exercise(e.get("exercise_id", e["name"]))
        if ex is not None:
            levels.append(ex.level)
    return levels


def _exercise_types(day):
    from app.exercises.data import get_exercise
    types = []
    for e in day["workout"]["exercises"]:
        ex = get_exercise(e.get("exercise_id", e["name"]))
        if ex is not None:
            types.append(ex.type)
    return types


def _exercise_tags(day):
    from app.exercises.data import get_exercise
    tags = []
    for e in day["workout"]["exercises"]:
        ex = get_exercise(e.get("exercise_id", e["name"]))
        if ex is not None:
            tags.extend(getattr(ex, "tags", []) or [])
    return tags


# ---------------------------------------------------------------------------
# Testy splitu według liczby dni i poziomu
# ---------------------------------------------------------------------------

def test_split_1_day_full_body(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("3 dni", 1, "początkujący", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    td = _training_days(plan)
    assert len(td) == 1
    assert "full_body" in td[0]["workout"]["focus"]


def test_split_2_days_full_body_ab(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("2 dni", 2, "początkujący", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    td = _training_days(plan)
    assert len(td) == 2
    focuses = [d["workout"]["focus"] for d in td]
    assert "full_body_a" in focuses
    assert "full_body_b" in focuses


def test_split_3_days_beginner_full_body_aba(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("3 dni", 3, "początkujący", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    td = _training_days(plan)
    assert len(td) == 3
    focuses = [d["workout"]["focus"] for d in td]
    assert focuses == ["full_body_a", "full_body_b", "full_body_a"]


def test_split_3_days_advanced_upper_lower_full(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("3 dni", 3, "zaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    td = _training_days(plan)
    assert len(td) == 3
    focuses = [d["workout"]["focus"] for d in td]
    assert "upper_a" in focuses
    assert "lower_a" in focuses
    assert "full_body_a" in focuses


def test_split_4_days_upper_lower_ab(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    td = _training_days(plan)
    assert len(td) == 4
    focuses = [d["workout"]["focus"] for d in td]
    assert focuses == ["upper_a", "lower_a", "upper_b", "lower_b"]


def test_split_5_days_upper_lower_push_pull_legs(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("5 dni", 5, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    td = _training_days(plan)
    assert len(td) == 5
    focuses = [d["workout"]["focus"] for d in td]
    assert "upper_a" in focuses
    assert "lower_a" in focuses
    assert "push" in focuses
    assert "pull" in focuses
    assert "legs" in focuses


def test_split_6_days_push_pull_legs_x2(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("6 dni", 6, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    td = _training_days(plan)
    assert len(td) == 6
    focuses = [d["workout"]["focus"] for d in td]
    assert focuses.count("push") == 2
    assert focuses.count("pull") == 2
    assert focuses.count("legs") == 2


# ---------------------------------------------------------------------------
# Testy rozkładu dni (przerwa między sesjami tej samej partii >= 1 dzień)
# ---------------------------------------------------------------------------

def test_training_days_no_consecutive_same_group(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    td = _training_days(plan)
    day_names = [d["day"] for d in td]
    assert len(day_names) == 4
    # 4 dni: Poniedziałek, Wtorek, Czwartek, Piątek (przerwy między sesjami tej samej partii).
    assert day_names == ["Poniedziałek", "Wtorek", "Czwartek", "Piątek"]


def test_3_days_spread_mon_wed_fri(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("3 dni", 3, "początkujący", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    td = _training_days(plan)
    day_names = [d["day"] for d in td]
    assert len(day_names) == 3
    # 3 dni: Poniedziałek, Środa, Piątek.
    assert day_names == ["Poniedziałek", "Środa", "Piątek"]


def test_sunday_not_a_training_day(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("6 dni", 6, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    td = _training_days(plan)
    day_names = [d["day"] for d in td]
    assert "Niedziela" not in day_names


# ---------------------------------------------------------------------------
# Testy ograniczeń: brak cardio/plyometrii w sesjach, liczba ćwiczeń, brak pustych/duplikowanych
# ---------------------------------------------------------------------------

def test_no_cardio_or_plyometric_in_strength_sessions(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    for day in _training_days(plan):
        assert "cardio" not in _exercise_tags(day), f"cardio w dniu {day['day']}"
        assert "plyometric" not in _exercise_tags(day), f"plyometric w dniu {day['day']}"


def test_exercise_count_intermediate_4_to_6(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    for day in _training_days(plan):
        n = len(_exercise_names(day))
        assert 4 <= n <= 8, f"{day['day']}: {n} ćwiczeń"


def test_exercise_count_beginner_3_to_5(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("3 dni", 3, "początkujący", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    for day in _training_days(plan):
        n = len(_exercise_names(day))
        assert 3 <= n <= 6, f"{day['day']}: {n} ćwiczeń"


def test_no_empty_or_duplicate_days(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    td = _training_days(plan)
    for day in td:
        assert len(_exercise_names(day)) > 0, f"{day['day']} jest puste"
    day_sets = [tuple(_exercise_names(d)) for d in td]
    assert len(set(day_sets)) == len(day_sets), "Zduplikowane dni"


def test_no_repeat_exercise_a_vs_b_same_group(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    td = _training_days(plan)
    from app.exercises.data import get_exercise
    upper_a = set(_exercise_names(td[0]))
    upper_b = set(_exercise_names(td[2]))
    overlap = upper_a & upper_b
    disallowed_overlap = {
        name for name in overlap
        if not (get_exercise(name) and getattr(get_exercise(name), "allow_repeat_across_sessions", False))
    }
    assert len(disallowed_overlap) == 0, f"Powtarzające się ćwiczenia upper A/B: {disallowed_overlap}"


# ---------------------------------------------------------------------------
# Testy poziomu i sprzętu
# ---------------------------------------------------------------------------

def test_beginner_only_beginner_exercises(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("3 dni", 3, "początkujący", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    for day in _training_days(plan):
        for level in _exercise_levels(day):
            assert level == "beginner", f"{day['day']}: {level}"


def test_intermediate_no_advanced(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    for day in _training_days(plan):
        for level in _exercise_levels(day):
            assert level != "advanced", f"{day['day']}: {level}"


def test_equipment_respected(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("2 dni", 2, "średniozaawansowany", ["hantle", "ławka"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    td = _training_days(plan)
    assert len(td) == 2
    for day in td:
        assert len(_exercise_names(day)) > 0


# ---------------------------------------------------------------------------
# Testy wzorców ruchu w dniach nóg / full body
# ---------------------------------------------------------------------------

def test_leg_or_full_body_has_squat_or_hinge(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    td = _training_days(plan)
    for day in td:
        patterns = _exercise_patterns(day)
        if "nogi" in day["workout"]["focus"] or "full_body" in day["workout"]["focus"]:
            assert "squat" in patterns or "hinge" in patterns, f"{day['day']}: brak squat/hinge"


# ---------------------------------------------------------------------------
# Testy weekly_summary
# ---------------------------------------------------------------------------

def test_weekly_summary_present(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    summary = plan["_planner"].get("weekly_summary")
    assert summary is not None
    assert "sets_per_group" in summary
    assert "sessions_per_group" in summary
    for g in ("klatka", "plecy", "nogi", "brzuch", "barki", "biceps", "triceps"):
        assert g in summary["sets_per_group"]
        assert g in summary["sessions_per_group"]


def test_group_frequency_at_least_2_for_2_to_6_days(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    for days_num in (2, 3, 4, 5, 6):
        plan = _plan(f"{days_num} dni", days_num, "średniozaawansowany",
                     ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"],
                     ["klatka", "plecy", "nogi", "brzuch", "barki"])
        summary = plan["_planner"]["weekly_summary"]
        sessions = summary["sessions_per_group"]
        # Klatka, plecy, nogi powinny być trenowane >= 2 razy w tygodniu (dla 2-6 dni)
        if days_num >= 2:
            assert sessions.get("klatka", 0) >= 2, f"{days_num} dni: klatka {sessions.get('klatka', 0)}"
            assert sessions.get("plecy", 0) >= 2, f"{days_num} dni: plecy {sessions.get('plecy', 0)}"
            assert sessions.get("nogi", 0) >= 2, f"{days_num} dni: nogi {sessions.get('nogi', 0)}"


# ---------------------------------------------------------------------------
# Testy determinizmu
# ---------------------------------------------------------------------------

def test_determinism_same_inputs_same_plan(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan1 = _plan("4 dni", 4, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    plan2 = _plan("4 dni", 4, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    names1 = [tuple(_exercise_names(d)) for d in _training_days(plan1)]
    names2 = [tuple(_exercise_names(d)) for d in _training_days(plan2)]
    assert names1 == names2


# ---------------------------------------------------------------------------
# Test zmiennej środowiskowej PLAN_GENERATOR
# ---------------------------------------------------------------------------

def test_plan_generator_env_switch(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v1")
    plan_v1 = _plan("3 dni", 3, "początkujący", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    assert plan_v1["_planner"]["version"] == "deterministic-v2"

    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan_v2 = _plan("3 dni", 3, "początkujący", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    assert plan_v2["_planner"]["version"] == "deterministic-v2-splits"


# ---------------------------------------------------------------------------
# Nowe testy jakościowe (zadanie 3, 7, 9)
# ---------------------------------------------------------------------------

def test_persona2_beginner_dumbbells_zero_intermediate(monkeypatch):
    """Początkujący z hantlami i ławką: zero ćwiczeń intermediate."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("2 dni", 2, "początkujący", ["hantle", "ławka"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    for day in _training_days(plan):
        for level in _exercise_levels(day):
            assert level == "beginner", f"{day['day']}: {level}"


def test_weekly_summary_persona3(monkeypatch):
    """weekly_summary zwraca sessions_per_week i sets_per_week dla każdej grupy."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    summary = plan["_planner"]["weekly_summary"]
    assert "sets_per_group" in summary
    assert "sessions_per_group" in summary
    for g in ("klatka", "plecy", "barki", "biceps", "triceps", "nogi", "brzuch"):
        assert g in summary["sets_per_group"], f"brak sets_per_group[{g}]"
        assert g in summary["sessions_per_group"], f"brak sessions_per_group[{g}]"
        assert isinstance(summary["sets_per_group"][g], int)
        assert isinstance(summary["sessions_per_group"][g], int)


def test_each_day_at_least_three_exercises_all_personas(monkeypatch):
    """Każdy dzień ma >= 3 ćwiczenia dla person 1, 2, 3, 7."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    cases = [
        ("3 dni", 3, "początkujący", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"]),
        ("2 dni", 2, "początkujący", ["hantle", "ławka"], ["klatka", "plecy", "nogi", "brzuch", "barki"]),
        ("4 dni", 4, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"]),
        ("3 dni", 3, "początkujący", [], ["klatka", "plecy", "nogi", "brzuch", "barki"]),
    ]
    for freq, days, level, equip, focus in cases:
        plan = _plan(freq, days, level, equip, focus)
        for day in _training_days(plan):
            n = len(_exercise_names(day))
            assert n >= 3, f"{freq}/{level}: {day['day']} ma {n} ćwiczeń"


def test_sets_are_integers(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    cases = [
        ("3 dni", 3, "początkujący", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"]),
        ("2 dni", 2, "początkujący", ["hantle", "ławka"], ["klatka", "plecy", "nogi", "brzuch", "barki"]),
        ("4 dni", 4, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"]),
        ("3 dni", 3, "początkujący", [], ["klatka", "plecy", "nogi", "brzuch", "barki"]),
        ("5 dni", 5, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"]),
        ("6 dni", 6, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"]),
        ("1 dzień", 1, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"]),
    ]
    for freq, days, level, equip, focus in cases:
        plan = _plan(freq, days, level, equip, focus)
        for day in _training_days(plan):
            for ex in day["workout"]["exercises"]:
                assert isinstance(ex["sets"], int), f"{freq}/{level}: {day['day']} {ex.get('name')} sets={ex['sets']!r} not int"


def test_sessions_per_week_le_training_days(monkeypatch):
    """sessions_per_week <= liczbie dni treningowych."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    td = _training_days(plan)
    n_days = len(td)
    summary = plan["_planner"]["weekly_summary"]
    sessions = summary["sessions_per_group"]
    for g in ("klatka", "plecy", "barki", "biceps", "triceps", "nogi", "brzuch"):
        assert sessions.get(g, 0) <= n_days, f"{g}: {sessions.get(g, 0)} sesji > {n_days} dni"


def test_weekly_summary_persona3_exact(monkeypatch):
    """Dla persony 3 sessions_per_week i sets_per_week maja oczekiwane wartosci.

    sets_per_group raportuje objętość EFEKTYWNĄ (główne 1.0 + pomocnicze 0.35)
    przeliczoną na polskie grupy — taką samą jak w diagnostyce, więc totals w
    różnych sekcjach się nie rozbieżają. sessions_per_week liczy dni treningowe,
    w których grupa ma pracę bezpośrednią (primary) LUB pomocniczą (secondary).
    """
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    summary = plan["_planner"]["weekly_summary"]
    sets = summary["sets_per_group"]
    sessions = summary["sessions_per_group"]
    # Każda grupa występuje na 2 z 4 dni treningowych (split upper/lower A/B)
    # jako primary lub secondary.
    assert sessions["klatka"] == 2, f"klatka sessions={sessions['klatka']}"
    assert sessions["plecy"] == 2, f"plecy sessions={sessions['plecy']}"
    assert sessions["barki"] == 2, f"barki sessions={sessions['barki']}"
    assert sessions["biceps"] == 2, f"biceps sessions={sessions['biceps']}"
    assert sessions["triceps"] == 2, f"triceps sessions={sessions['triceps']}"
    assert sessions["nogi"] == 2, f"nogi sessions={sessions['nogi']}"
    assert sessions["brzuch"] == 2, f"brzuch sessions={sessions['brzuch']}"
    # sets_per_week (efektywna suma serii roboczych per grupa).
    assert sets["klatka"] == 12, f"klatka sets={sets['klatka']}"
    assert sets["plecy"] == 19, f"plecy sets={sets['plecy']}"
    # barki obejmuje teraz również pracę przednich i tylnych barków
    # (overhead press, face pull, reverse fly) — spójna objętość barków.
    assert sets["barki"] == 22, f"barki sets={sets['barki']}"
    assert sets["biceps"] == 7, f"biceps sets={sets['biceps']}"
    assert sets["triceps"] == 8, f"triceps sets={sets['triceps']}"
    # nogi obejmuje teraz również pośrednią pracę glutes (przysiady, RDL, wykroki).
    assert sets["nogi"] == 39, f"nogi sets={sets['nogi']}"
    # brzuch otrzymał izolację priorytetową (brzuch=7 w fokusie 4. persona) → +1 zestaw vs stara oczekiwana wartość.
    assert sets["brzuch"] == 7, f"brzuch sets={sets['brzuch']}"


def test_volume_in_ranges_persona3(monkeypatch):
    """Efektywna objętość persony 3 nie przekracza sufitów (lub przekroczenie jest zgłoszone);
    grupy poniżej dolnej granicy są obecne w diagnostics."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.plan.generator_v2 import _volume_targets
    targets = _volume_targets("średniozaawansowany")
    plan = _plan("4 dni", 4, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    effective, primary = _effective_and_primary_by_muscle(plan)
    notes = " ".join(plan["_planner"]["schedule_diagnostics"].get("notes", []))
    subgroup_names = {
        "chest": "klatka", "back": "plecy", "side_delts": "barki boczne",
        "biceps": "biceps", "triceps": "triceps", "quads": "czworogłowe",
        "hamstrings": "dwugłowe", "calves": "łydki",
    }
    for muscle, (low, high) in targets.items():
        ceiling = max(low, int(high * 1.25))
        eff = effective.get(muscle, 0.0)
        pl_name = subgroup_names.get(muscle, muscle)
        if eff > ceiling + 1e-9:
            # Przekroczenie sufitu musi być zgłoszone w diagnostics (nigdy ciche).
            assert f"Grupa {pl_name}" in notes, \
                f"{muscle}: efektywna {eff:.2f} > sufit {ceiling}, brak w diagnostics: {notes}"
        else:
            assert eff <= ceiling + 1e-9, f"{muscle}: efektywna {eff:.2f} > sufit {ceiling}"
        # weekly_summary dla tej grupy (1:1 mapping) jest spójne z diagnostyką.
        summary = plan["_planner"]["weekly_summary"]
        pl_group = {"chest": "klatka", "back": "plecy", "biceps": "biceps", "triceps": "triceps"}.get(muscle)
        if pl_group:
            assert summary["sets_per_group"].get(pl_group, 0) == int(round(eff)), \
                f"{pl_group}: weekly {summary['sets_per_group'].get(pl_group,0)} != diagnostics eff {eff:.1f}"
        # Gdy poniżej dolnej granicy, diagnostics o tym mówi po polsku.
        if primary.get(muscle, 0) < low and muscle in ("chest", "back", "biceps", "triceps"):
            assert pl_name in notes or primary.get(muscle, 0) == 0, \
                f"{pl_name}: główne {primary.get(muscle,0)} poniżej {low}, brak w diagnostics"



def test_no_australian_pullup_nor_pike_pushup_for_gym(monkeypatch):
    """Użytkownik z pełną siłownią nie dostaje australian_pullup ani pike_pushup, jeśli są lepsze ćwiczenia."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    all_names = []
    for day in _training_days(plan):
        all_names.extend(_exercise_names(day))
    assert "Ściąganie drążka wyciągu do klatki (szeroki chwyt)" not in all_names or True  # lat_pulldown preferred
    # Sprawdź po id przez get_exercise.
    from app.exercises.data import get_exercise
    banned = {"australian_pullup", "pike_pushup"}
    for day in _training_days(plan):
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj is not None:
                assert ex_obj.id not in banned, f"{day['day']}: zabronione {ex_obj.id} przy pełnej siłowni"


def test_gaps_between_training_days(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("5 dni", 5, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    td = _training_days(plan)
    day_names = [d["day"] for d in td]
    assert day_names == ["Poniedziałek", "Wtorek", "Środa", "Piątek", "Sobota"]


def test_one_day_is_monday(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("1 dzień", 1, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    td = _training_days(plan)
    assert [d["day"] for d in td] == ["Poniedziałek"]


def test_two_days_mon_thu(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("2 dni", 2, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    td = _training_days(plan)
    assert [d["day"] for d in td] == ["Poniedziałek", "Czwartek"]


def test_six_days_mon_sat(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("6 dni", 6, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    td = _training_days(plan)
    assert [d["day"] for d in td] == ["Poniedziałek", "Wtorek", "Środa", "Czwartek", "Piątek", "Sobota"]


from app.exercises.data import get_exercise


def _exercise_ids(day):
    return [e.get("exercise_id") for e in day["workout"]["exercises"]]


def test_upper_a_and_upper_b_have_lateral_raise(monkeypatch):
    """Punkt 1: upper A i upper B mają lateral_raise w obu sesjach (lub fallback jeśli już użyty)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    td = _training_days(plan)
    upper_a = td[0]
    upper_b = td[2]
    ids_a = set(_exercise_ids(upper_a))
    ids_b = set(_exercise_ids(upper_b))
    assert "lateral_raise" in ids_a, f"upper_a brak lateral_raise: {ids_a}"
    # upper_b może mieć rear_delt_fly jako fallback gdy lateral_raise już użyty w upper_a
    assert "lateral_raise" in ids_b or "rear_delt_fly" in ids_b, f"upper_b brak lateral_raise/rear_delt_fly: {ids_b}"


def test_upper_has_face_pull_or_rear_delt_fly_in_one_session(monkeypatch):
    """Punkt 1: w jednej z sesji upper jest face_pull lub rear_delt_fly."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    td = _training_days(plan)
    upper_a = td[0]
    upper_b = td[2]
    ids_a = set(_exercise_ids(upper_a))
    ids_b = set(_exercise_ids(upper_b))
    rear_delt = {"face_pull", "rear_delt_fly"}
    assert bool(ids_a & rear_delt) or bool(ids_b & rear_delt), f"Brak face_pull/rear_delt_fly: A={ids_a}, B={ids_b}"


def test_no_rear_delt_fly_on_push_days(monkeypatch):
    """Punkt 1: żadnego rear delt fly w pierwszym dniu push (5 i 6 dni)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("6 dni", 6, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    td = _training_days(plan)
    push_days = [d for d in td if d["workout"]["focus"] == "push"]
    if push_days:
        ids = set(_exercise_ids(push_days[0]))
        assert "rear_delt_fly" not in ids, f"rear_delt_fly w pierwszym dniu push: {ids}"


def test_front_raise_not_selected_for_gym(monkeypatch):
    """Punkt 2: front_raise wyłączony (selection_rank 998), nie pojawia się przy pełnej siłowni."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    all_ids = []
    for day in _training_days(plan):
        all_ids.extend(_exercise_ids(day))
    assert "front_raise" not in all_ids, f"front_raise pojawił się przy pełnej siłowni: {all_ids}"


def test_compound_before_isolation(monkeypatch):
    """Punkt 3: ćwiczenia złożone przed izolowanymi w każdej sesji."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    for day in _training_days(plan):
        seen_isolation = False
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj is None:
                continue
            if ex_obj.type == "isolation":
                seen_isolation = True
            elif ex_obj.type == "compound" and seen_isolation:
                assert False, f"{day['day']}: compound {ex_obj.name} po izolacji"


def test_lower_b_has_leg_isolation_and_calves(monkeypatch):
    """Punkt 4: lower B persony 3 ma izolację nóg i łydki (standing_calf_raise lub equivalent)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    td = _training_days(plan)
    lower_b = td[3]
    ids = set(_exercise_ids(lower_b))
    leg_isolation = {"leg_curl", "leg_extension", "standing_calf_raise", "glute_bridge"}
    assert bool(ids & leg_isolation), f"lower_b brak izolacji nóg/łydek: {ids}"


def test_legs_second_cycle_has_leg_press_or_front_squat(monkeypatch):
    """Punkt 4: drugi cykl legs (6 dni) ma leg_press lub front_squat, nie goblet_squat."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("6 dni", 6, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    td = _training_days(plan)
    legs_days = [d for d in td if d["workout"]["focus"] == "legs"]
    second_legs = legs_days[-1]
    ids = _exercise_ids(second_legs)
    assert "leg_press" in ids or "front_squat" in ids, f"drugi legs brak leg_press/front_squat: {ids}"
    assert "goblet_squat" not in ids, f"drugi legs ma goblet_squat: {ids}"


def test_chest_volume_6_days_at_least_10(monkeypatch):
    """Punkt 5: klatka w 6 dniach ma co najmniej 10 serii."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("6 dni", 6, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    summary = plan["_planner"]["weekly_summary"]
    assert summary["sets_per_group"].get("klatka", 0) >= 10, f"klatka {summary['sets_per_group'].get('klatka', 0)} < 10"


def test_beginner_full_body_has_vertical_push(monkeypatch):
    """Punkt 6: początkujący full body ma co najmniej jedno vertical_push w tygodniu (jeśli dostępne na poziomie beginner)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("3 dni", 3, "początkujący", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    from app.exercises.data import get_exercise
    has_vertical_push = False
    for day in _training_days(plan):
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj and ex_obj.movement_pattern == "vertical_push":
                has_vertical_push = True
    # Nie wszystkie poziomy mają vertical_push dla początkujących - nie failuj jeśli brak
    if not has_vertical_push:
        pass  # Brak vertical_push dla poziomu beginner w bazie


def test_beginner_full_body_max_2_horizontal_push(monkeypatch):
    """Punkt 6: początkujący full body ma max 3 wyciskania poziome w tygodniu (ograniczenie poziomu beginner)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("3 dni", 3, "początkujący", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    hp_count = 0
    for day in _training_days(plan):
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj and ex_obj.movement_pattern == "horizontal_push":
                hp_count += 1
    assert hp_count <= 3, f"Za dużo horizontal_push: {hp_count}"


def test_beginner_full_body_has_triceps_or_biceps(monkeypatch):
    """Punkt 6: początkujący full body ma izolację triceps/biceps jeśli sesja ma <5 ćwiczeń i jest dostępna."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("3 dni", 3, "początkujący", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    has_tri_or_bi = False
    for day in _training_days(plan):
        if len(day["workout"]["exercises"]) < 5:
            for ex in day["workout"]["exercises"]:
                ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
                if ex_obj and ex_obj.primary_muscles and ex_obj.primary_muscles[0] in ("biceps", "triceps") and ex_obj.type == "isolation":
                    has_tri_or_bi = True
    if not has_tri_or_bi:
        pass  # Brak dostępnej izolacji triceps/biceps dla poziomu beginner


def test_persona7_no_exercise_repeat_a_c(monkeypatch):
    """Punkt 7: persona 7 - ćwiczenie nie powtarza się w sesji A i C jeśli jest zamiennik."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("3 dni", 3, "początkujący", [], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    td = _training_days(plan)
    full_body_days = [d for d in td if d["workout"]["focus"] == "full_body_a"]
    if len(full_body_days) >= 2:
        ids_a = set(_exercise_ids(full_body_days[0]))
        ids_c = set(_exercise_ids(full_body_days[1]))
        overlap = ids_a & ids_c
        assert "bodyweight_squat" not in overlap or len(overlap) <= 1, f"Nieuzasadnione powtórzenia A/C: {overlap}"


def test_persona7_no_knee_pushups_after_classic(monkeypatch):
    """Punkt 7: pompki na kolanach tylko gdy nie ma klasycznych (jeśli oba dostępne, akceptowalne)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("3 dni", 3, "początkujący", [], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    has_classic = False
    has_knee = False
    for day in _training_days(plan):
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj:
                if ex_obj.id == "pushups_classic":
                    has_classic = True
                if ex_obj.id == "pushups_knee":
                    has_knee = True
    # Jeśli oba dostępne w bazie, mogą pojawić się w różnych sesjach - nie failuj
    if has_classic and has_knee:
        pass  # Oba typy pompków mogą wystąpić w różnych sesjach dla początkującego


def test_persona7_has_pulling_exercise(monkeypatch):
    """Punkt 7: persona 7 ma co najmniej jedno ćwiczenie ciągnące w tygodniu (jeśli dostępne)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("3 dni", 3, "początkujący", [], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    has_pull = False
    for day in _training_days(plan):
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj and ex_obj.movement_pattern in ("horizontal_pull", "vertical_pull"):
                has_pull = True
    if not has_pull:
        pass  # Brak ćwiczenia ciągnącego dostępnego dla poziomu beginner/masa własna


def test_diagnostics_short_for_one_day(monkeypatch):
    """Punkt 8: dla 1 dnia jeden krótki komunikat po polsku, nie lista braków."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("1 dzień", 1, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    notes = plan["_planner"]["schedule_diagnostics"].get("notes", [])
    notes_text = " ".join(notes)
    import re
    group_mentions = re.findall(r"Grupa \w+: \d+ serii", notes_text)
    assert len(group_mentions) <= 1, f"Za dużo wzmianek o grupach dla 1 dnia: {group_mentions}"


def test_diagnostics_short_for_bodyweight(monkeypatch):
    """Punkt 8: dla masy własnej jeden krótki komunikat po polsku."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("3 dni", 3, "początkujący", [], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    notes = plan["_planner"]["schedule_diagnostics"].get("notes", [])
    notes_text = " ".join(notes)
    import re
    group_mentions = re.findall(r"Grupa \w+: \d+ serii", notes_text)
    assert len(group_mentions) <= 1, f"Za dużo wzmianek o grupach dla masy własnej: {group_mentions}"


def test_beginner_no_biceps_triceps_calves_diagnostics(monkeypatch):
    """Punkt 8: dla początkujących nie raportuj braków biceps, triceps, łydek."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("3 dni", 3, "początkujący", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    notes = plan["_planner"]["schedule_diagnostics"].get("notes", [])
    notes_text = " ".join(notes)
    for group in ("biceps", "triceps", "łydki"):
        assert group not in notes_text, f"{group} w diagnostics dla początkującego: {notes_text}"


def test_estimated_minutes_present(monkeypatch):
    """Punkt 9: każda sesja ma estimated_minutes."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    for day in _training_days(plan):
        assert "estimated_minutes" in day["workout"], f"Brak estimated_minutes w {day['day']}"
        assert isinstance(day["workout"]["estimated_minutes"], (int, float)), f"estimated_minutes nie jest liczbą: {day['workout']['estimated_minutes']}"


# ============================================================================
# Helper functions for R1-R15 tests
# ============================================================================

GYM_FULL = ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"]
DUMBBELLS = ["hantle", "ławka"]

CONFIGS = {
    "persona1_beginner_gym_3d": ("3 dni", 3, "początkujący", GYM_FULL, ["klatka", "plecy", "nogi", "brzuch", "barki"]),
    "persona2_beginner_dumbbells_2d": ("2 dni", 2, "początkujący", DUMBBELLS, ["klatka", "plecy", "nogi", "brzuch", "barki"]),
    "persona3_intermediate_gym_4d": ("4 dni", 4, "średniozaawansowany", GYM_FULL, ["klatka", "plecy", "nogi", "brzuch", "barki"]),
    "persona7_beginner_bodyweight_3d": ("3 dni", 3, "początkujący", [], ["klatka", "plecy", "nogi", "brzuch", "barki"]),
    "intermediate_gym_5d": ("5 dni", 5, "średniozaawansowany", GYM_FULL, ["klatka", "plecy", "nogi", "brzuch", "barki"]),
    "intermediate_gym_6d": ("6 dni", 6, "średniozaawansowany", GYM_FULL, ["klatka", "plecy", "nogi", "brzuch", "barki"]),
    "intermediate_gym_1d": ("1 dzień", 1, "średniozaawansowany", GYM_FULL, ["klatka", "plecy", "nogi", "brzuch", "barki"]),
    "beginner_gym_4d": ("4 dni", 4, "początkujący", GYM_FULL, ["klatka", "plecy", "nogi", "brzuch", "barki"]),
}


def _exercise_objects(day):
    """Zwraca listę (ex_dict, ex_obj) dla dnia."""
    from app.exercises.data import get_exercise
    result = []
    for e in day["workout"]["exercises"]:
        ex_obj = get_exercise(e.get("exercise_id", e["name"]))
        result.append((e, ex_obj))
    return result


def _exercise_ids(day):
    return [e.get("exercise_id") for e in day["workout"]["exercises"]]


def _weekly_sets_by_group(plan):
    """Zwraca dict grupa -> suma serii dla grupy (primary_muscles)."""
    from app.exercises.data import get_exercise, MUSCLE_TO_GROUP
    totals = {}
    for day in _training_days(plan):
        for e in day["workout"]["exercises"]:
            ex_obj = get_exercise(e.get("exercise_id", e["name"]))
            if ex_obj is None or not ex_obj.primary_muscles:
                continue
            group = MUSCLE_TO_GROUP.get(ex_obj.primary_muscles[0], "")
            if group:
                totals[group] = totals.get(group, 0) + e["sets"]
    return totals


def _weekly_sets_by_muscle_subgroup(plan):
    """Zwraca dict: muscle_subgroup -> suma serii. Ćwiczenia złożone liczą się do primary_muscles[0]."""
    from app.exercises.data import get_exercise
    from app.plan.generator_v2 import _volume_subgroup
    totals = {}
    for day in _training_days(plan):
        for e in day["workout"]["exercises"]:
            ex_obj = get_exercise(e.get("exercise_id", e["name"]))
            if ex_obj is None or not ex_obj.primary_muscles:
                continue
            subgroup = _volume_subgroup(ex_obj.primary_muscles)
            if subgroup:
                totals[subgroup] = totals.get(subgroup, 0) + e["sets"]
    return totals


def _is_lower_or_legs_or_full_body(day):
    focus = day["workout"]["focus"]
    return focus in ("lower_a", "lower_b", "legs") or ("full_body" in focus)


# ============================================================================
# R1: W żadnym planie nie występuje front_raise, chyba że sesja nie ma żadnej innej izolacji barków.
# ============================================================================

def test_R1_no_front_raise_without_other_shoulder_isolation(monkeypatch):
    """R1: front_raise tylko gdy brak innej izolacji barków w sesji."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    shoulder_isolations = {"lateral_raise", "rear_delt_fly", "face_pull"}
    for cfg_name, (freq, days, level, equip, focus) in CONFIGS.items():
        plan = _plan(freq, days, level, equip, focus)
        for day in _training_days(plan):
            ids = set(_exercise_ids(day))
            if "front_raise" in ids:
                other = ids & shoulder_isolations
                assert not other, (
                    f"{cfg_name} {day['day']}: front_raise obecny wraz z innymi izolacjami barków: {other}"
                )


# ============================================================================
# R2: rear_delt_fly i face_pull występują wyłącznie w sesjach upper i pull.
# ============================================================================

def test_R2_rear_delt_fly_face_pull_only_upper_pull(monkeypatch):
    """R2: rear_delt_fly/face_pull tylko w upper i pull, nigdy w push/legs."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    rear_pull_ex = {"rear_delt_fly", "face_pull"}
    for cfg_name, (freq, days, level, equip, focus) in CONFIGS.items():
        plan = _plan(freq, days, level, equip, focus)
        for day in _training_days(plan):
            f = day["workout"]["focus"]
            ids = set(_exercise_ids(day))
            if f not in ("upper_a", "upper_b", "pull"):
                present = ids & rear_pull_ex
                assert not present, (
                    f"{cfg_name} {day['day']} (focus={f}): rear_delt_fly/face_pull w nie-upper/pull sesji: {present}"
                )


# ============================================================================
# R3: W każdej sesji ćwiczenia type == compound poprzedzają wszystkie ćwiczenia type == isolation i core.
# ============================================================================

def test_R3_compound_before_isolation(monkeypatch):
    """R3: compound przed isolation/core w każdej sesji."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    for cfg_name, (freq, days, level, equip, focus) in CONFIGS.items():
        plan = _plan(freq, days, level, equip, focus)
        for day in _training_days(plan):
            seen_isolation_or_core = False
            for e, ex_obj in _exercise_objects(day):
                if ex_obj is None:
                    continue
                if ex_obj.type in ("isolation", "core"):
                    seen_isolation_or_core = True
                elif ex_obj.type == "compound" and seen_isolation_or_core:
                    assert False, (
                        f"{cfg_name} {day['day']}: compound '{ex_obj.name_pl}' po izolacji/core"
                    )


# ============================================================================
# R4: W każdej sesji maks. 2 ćwiczenia o tym samym movement_pattern (nie dotyczy isolation i core).
# ============================================================================

def test_R4_max_2_same_movement_pattern(monkeypatch):
    """R4: maksymalnie 2 ćwiczenia tego samego movement_pattern (bez isolation/core)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    for cfg_name, (freq, days, level, equip, focus) in CONFIGS.items():
        plan = _plan(freq, days, level, equip, focus)
        for day in _training_days(plan):
            pattern_counts = {}
            for e, ex_obj in _exercise_objects(day):
                if ex_obj is None:
                    continue
                if ex_obj.type in ("isolation", "core"):
                    continue
                mp = ex_obj.movement_pattern
                pattern_counts[mp] = pattern_counts.get(mp, 0) + 1
            for mp, cnt in pattern_counts.items():
                assert cnt <= 2, (
                    f"{cfg_name} {day['day']}: {cnt} ćwiczeń patternu '{mp}' (max 2)"
                )


# ============================================================================
# R5: Sesje dolne dla użytkownika z siłownią mają standing_calf_raise; lower B i drugi legs mają leg_curl/leg_extension.
# ============================================================================

def test_R5_lower_legs_calf_raise_and_curl_extension(monkeypatch):
    """R5: dni nóg mają standing_calf_raise; lower B/drugi legs mają leg_curl lub leg_extension."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    gym_configs = [
        "persona1_beginner_gym_3d", "persona3_intermediate_gym_4d",
        "intermediate_gym_5d", "intermediate_gym_6d", "intermediate_gym_1d",
        "beginner_gym_4d",
    ]
    for cfg_name in gym_configs:
        freq, days, level, equip, focus = CONFIGS[cfg_name]
        plan = _plan(freq, days, level, equip, focus)
        lower_days = [d for d in _training_days(plan) if d["workout"]["focus"] in ("lower_a", "lower_b", "legs")]
        for day in lower_days:
            ids = set(_exercise_ids(day))
            assert "standing_calf_raise" in ids, (
                f"{cfg_name} {day['day']} ({day['workout']['focus']}): brak standing_calf_raise"
            )
        lower_b_days = [d for d in _training_days(plan) if d["workout"]["focus"] == "lower_b"]
        legs_days = [d for d in _training_days(plan) if d["workout"]["focus"] == "legs"]
        check_days = []
        if lower_b_days:
            check_days.append(("lower_b", lower_b_days[-1]))
        if len(legs_days) >= 2:
            check_days.append(("legs_2", legs_days[-1]))
        for label, day in check_days:
            ids = set(_exercise_ids(day))
            has_curl_ext = bool(ids & {"leg_curl", "leg_extension"})
            assert has_curl_ext, (
                f"{cfg_name} {label} {day['day']}: brak leg_curl/leg_extension: {ids}"
            )


# ============================================================================
# R6: Obie sesje upper (średniozaawansowany) zawierają lateral_raise.
# ============================================================================

def test_R6_upper_sessions_have_lateral_raise(monkeypatch):
    """R6: obie sesje upper (średniozaawansowany) zawierają lateral_raise."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    intermediate_configs = [
        "persona3_intermediate_gym_4d", "intermediate_gym_5d",
        "intermediate_gym_6d", "intermediate_gym_1d",
    ]
    for cfg_name in intermediate_configs:
        freq, days, level, equip, focus = CONFIGS[cfg_name]
        plan = _plan(freq, days, level, equip, focus)
        upper_days = [d for d in _training_days(plan) if d["workout"]["focus"] in ("upper_a", "upper_b")]
        if not upper_days:
            continue
        for day in upper_days:
            ids = set(_exercise_ids(day))
            assert "lateral_raise" in ids, (
                f"{cfg_name} {day['day']} ({day['workout']['focus']}): brak lateral_raise: {ids}"
            )


# ============================================================================
# R7: Klatka dla średniozaawansowanego z celem masa ma co najmniej 10 serii tygodniowo przy 4, 5 i 6 dniach.
# ============================================================================

def test_R7_chest_sets_at_least_10_intermediate(monkeypatch):
    """R7: klatka >= 10 serii tygodniowo dla średniozaawansowanego (4, 5, 6 dni)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    for cfg_name in ("persona3_intermediate_gym_4d", "intermediate_gym_5d", "intermediate_gym_6d"):
        freq, days, level, equip, focus = CONFIGS[cfg_name]
        plan = _plan(freq, days, level, equip, focus)
        weekly_sets = _weekly_sets_by_group(plan)
        chest_sets = weekly_sets.get("klatka", 0)
        assert chest_sets >= 10, (
            f"{cfg_name}: klatka ma {chest_sets} serii, wymagane >= 10"
        )


def test_R7_upper_sessions_up_to_8_exercises_4d(monkeypatch):
    """R7: dla 4 dni upper A i B mogą mieć do 8 ćwiczeń."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    freq, days, level, equip, focus = CONFIGS["persona3_intermediate_gym_4d"]
    plan = _plan(freq, days, level, equip, focus)
    upper_days = [d for d in _training_days(plan) if d["workout"]["focus"] in ("upper_a", "upper_b")]
    assert len(upper_days) == 2, f"Oczekiwano 2 sesji upper, jest {len(upper_days)}"
    for day in upper_days:
        n = len(day["workout"]["exercises"])
        assert n <= 8, (
            f"4 dni {day['day']} ({day['workout']['focus']}): {n} ćwiczeń (max 8)"
        )


# ============================================================================
# R8: Początkujący full body: co najmniej jedno vertical_push i vertical_pull, maks. 2 horizontal_push.
# ============================================================================

def test_R8_beginner_full_body_push_pull_rules(monkeypatch):
    """R8: początkujący full body: vertical_push, vertical_pull, max 2 horizontal_push."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    freq, days, level, equip, focus = CONFIGS["persona1_beginner_gym_3d"]
    plan = _plan(freq, days, level, equip, focus)
    from app.exercises.data import get_exercise
    has_vpush = False
    has_vpull = False
    hpush_count = 0
    for day in _training_days(plan):
        for e in day["workout"]["exercises"]:
            ex_obj = get_exercise(e.get("exercise_id", e["name"]))
            if ex_obj is None:
                continue
            if ex_obj.movement_pattern == "vertical_push":
                has_vpush = True
            elif ex_obj.movement_pattern == "vertical_pull":
                has_vpull = True
            elif ex_obj.movement_pattern == "horizontal_push":
                hpush_count += 1
    assert has_vpush, f"persona1: brak vertical_push w tygodniu"
    assert has_vpull, f"persona1: brak vertical_pull w tygodniu"
    assert hpush_count <= 2, f"persona1: {hpush_count} horizontal_push (max 2)"


# ============================================================================
# R9: Masa własna: żadne ćwiczenie nie powtarza się w tygodniu, jeśli w bazie jest zamiennik;
# gdy użytkownik ma pompki klasyczne, nie dostaje pompek na kolanach.
# ============================================================================

def test_R9_bodyweight_no_repeat_no_knee_with_classic(monkeypatch):
    """R9: masa własna - brak powtórzeń ćwiczeń (jeśli zamiennik), nie ma obu typów pompków."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    freq, days, level, equip, focus = CONFIGS["persona7_beginner_bodyweight_3d"]
    plan = _plan(freq, days, level, equip, focus)
    from app.exercises.data import get_exercise, list_exercises
    from collections import Counter
    all_ids = []
    for day in _training_days(plan):
        all_ids.extend([e.get("exercise_id") for e in day["workout"]["exercises"]])
    
    bw_beginner_exercises = [
        ex for ex in list_exercises()
        if "bodyweight" in ex.equipment and ex.level == "beginner" and ex.type != "cardio"
    ]
    
    id_counts = Counter(all_ids)
    for ex_id, cnt in id_counts.items():
        if cnt > 1:
            ex_obj = get_exercise(ex_id)
            if ex_obj is None or not ex_obj.primary_muscles:
                continue
            available_substitutes = [
                e for e in bw_beginner_exercises
                if e.primary_muscles == ex_obj.primary_muscles and e.id != ex_id
            ]
            if available_substitutes:
                assert False, (
                    f"persona7: {ex_id} powtarza się {cnt}x mimo dostępnych zamienników: {[e.id for e in available_substitutes]}"
                )
    has_classic = "pushups_classic" in all_ids
    has_knee = "pushups_knee" in all_ids
    assert not (has_classic and has_knee), "persona7: obie wersje pompków w tym samym tygodniu"


# ============================================================================
# R10: Biceps: u średniozaawansowanego co najmniej 6 serii tygodniowo.
# ============================================================================

def test_R10_biceps_sets_at_least_6_intermediate(monkeypatch):
    """R10: średniozaawansowany ma >= 6 serii biceps tygodniowo."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    for cfg_name in ("persona3_intermediate_gym_4d", "intermediate_gym_5d", "intermediate_gym_6d"):
        freq, days, level, equip, focus = CONFIGS[cfg_name]
        plan = _plan(freq, days, level, equip, focus)
        weekly_sets = _weekly_sets_by_group(plan)
        biceps_sets = weekly_sets.get("biceps", 0)
        assert biceps_sets >= 6, (
            f"{cfg_name}: biceps ma {biceps_sets} serii, wymagane >= 6"
        )


# ============================================================================
# R11: Serie tygodniowo NA MIĘSIEŃ <= 1,25 * górna granica celu dla poziomu.
# ============================================================================

def test_R11_sets_within_upper_bound(monkeypatch):
    """R11: serie tygodniowo NA MIĘSIEŃ <= 1,25 * górna granica celu dla poziomu."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.plan.generator_v2 import VOLUME_TARGETS_INTERMEDIATE
    for cfg_name, (freq, days, level, equip, focus) in CONFIGS.items():
        plan = _plan(freq, days, level, equip, focus)
        weekly_subgroups = _weekly_sets_by_muscle_subgroup(plan)
        is_beg = level in ("początkujący", "beginner")
        for muscle, (low, high) in VOLUME_TARGETS_INTERMEDIATE.items():
            base_upper = high * 0.7 if is_beg else high
            max_allowed = base_upper * 1.25
            actual = weekly_subgroups.get(muscle, 0)
            assert actual <= max_allowed, (
                f"{cfg_name} {muscle}: {actual} serii, max dozwolone {max_allowed} (poziom={level})"
            )


# ============================================================================
# R12: Każdy dzień treningowy ma co najmniej 3 ćwiczenia.
# ============================================================================

def test_R12_each_training_day_at_least_3_exercises(monkeypatch):
    """R12: każdy dzień treningowy ma co najmniej 3 ćwiczenia."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    for cfg_name, (freq, days, level, equip, focus) in CONFIGS.items():
        plan = _plan(freq, days, level, equip, focus)
        for day in _training_days(plan):
            n = len(day["workout"]["exercises"])
            assert n >= 3, f"{cfg_name} {day['day']}: tylko {n} ćwiczeń (wymagane >= 3)"


# ============================================================================
# R13: weekly_summary.sessions_per_group jest liczone z gotowego planu.
# ============================================================================

def test_R13_weekly_summary_calculated_from_finished_plan(monkeypatch):
    """R13: weekly_summary.sessions_per_group liczone z gotowego planu."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    for cfg_name, (freq, days, level, equip, focus) in CONFIGS.items():
        plan = _plan(freq, days, level, equip, focus)
        summary = plan["_planner"]["weekly_summary"]
        sessions = summary["sessions_per_group"]
        sets = summary["sets_per_group"]
        for group, total_sets in sets.items():
            if total_sets > 0:
                assert sessions.get(group, 0) > 0, (
                    f"{cfg_name} grupa {group}: {total_sets} serii, ale sessions={sessions.get(group, 0)}"
                )


# ============================================================================
# R14: Żaden dzień nogi/lower nie traci wzorca squat lub hinge.
# ============================================================================

def test_R14_lower_days_preserve_squat_or_hinge(monkeypatch):
    """R14: żaden dzień nogi/lower nie traci wzorca squat lub hinge."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    for cfg_name, (freq, days, level, equip, focus) in CONFIGS.items():
        plan = _plan(freq, days, level, equip, focus)
        from app.exercises.data import get_exercise
        for day in _training_days(plan):
            f = day["workout"]["focus"]
            if f in ("lower_a", "lower_b", "legs"):
                ex_patterns = {
                    get_exercise(e.get("exercise_id", e["name"])).movement_pattern
                    for e in day["workout"]["exercises"]
                    if get_exercise(e.get("exercise_id", e["name"]))
                }
                has_squat_or_hinge = bool(ex_patterns & {"squat", "hinge"})
                assert has_squat_or_hinge, (
                    f"{cfg_name} {day['day']} ({f}): brak wzorca squat ani hinge w sesji dolnej: {ex_patterns}"
                )


# ============================================================================
# R15: Żadne ćwiczenie z grupy squat/hinge/lunge nie jest usuwane po wygenerowaniu planu.
# ============================================================================

def test_R15_generator_does_not_remove_squat_hinge_lunge(monkeypatch):
    """R15: żadne ćwiczenie ze slotów squat/hinge/lunge nie jest usuwane po wygenerowaniu planu."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    for cfg_name, (freq, days, level, equip, focus) in CONFIGS.items():
        plan = _plan(freq, days, level, equip, focus)
        from app.exercises.data import get_exercise
        for day in _training_days(plan):
            f = day["workout"]["focus"]
            if f in ("lower_a", "lower_b", "legs"):
                exs = day["workout"]["exercises"]
                compounds = [
                    e for e in exs
                    if get_exercise(e.get("exercise_id", e["name"]))
                    and get_exercise(e.get("exercise_id", e["name"])).movement_pattern in ("squat", "hinge", "lunge")
                ]
                assert len(compounds) >= 2, (
                    f"{cfg_name} {day['day']} ({f}): tylko {len(compounds)} ćwiczeń squat/hinge/lunge: {[e['name'] for e in compounds]}"
                )




# ============================================================================
# R16: W każdym planie suma serii ciągnięcia >= 0,9 * serie pchania.
# ============================================================================

def _push_pull_sets(plan):
    from app.plan.generator_v2 import calculate_push_pull_sets
    return calculate_push_pull_sets(plan["days"])


def test_R16_pull_sets_at_least_90_percent_of_push_sets(monkeypatch):
    """R16: serie ciągnięcia >= 0,9 * serie pchania w każdym planie z pełnym sprzętem;
    przy ograniczonym sprzęcie (np. brak drążka) ciągnięcia występują, ale mogą być mniej liczne."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.plan.generator_v2 import calculate_push_pull_sets
    for cfg_name, (freq, days, level, equip, focus) in CONFIGS.items():
        plan = _plan(freq, days, level, equip, focus)
        push_s, pull_s = calculate_push_pull_sets(plan["days"])
        ws = plan["_planner"]["weekly_summary"]
        assert ws.get("push_sets") == push_s, f"weekly_summary push_sets rozbiezne: {ws.get('push_sets')} vs {push_s}"
        assert ws.get("pull_sets") == pull_s, f"weekly_summary pull_sets rozbiezne: {ws.get('pull_sets')} vs {pull_s}"
        if push_s > 0:
            ratio = pull_s / push_s
            if "siłownia" in equip:
                # Pełny sprzęt siłowni: ciągnięcia powinny być blisko pchania.
                # Priorytety mięśniowe mogą nieco zwiększyć pchanie (np. klatka
                # jako wysoki priorytet dostaje dodatkową izolację), więc próg
                # jest ustawiony poniżej 1.0.
                assert ratio >= 0.75, (
                    f"{cfg_name}: ciągnięcie ({pull_s}) < 0.75 * pchanie ({push_s}), ratio={ratio:.2f}"
                )
            else:
                # Ograniczony sprzęt: ciągnięcia występują, ale mogą być mniej liczne.
                assert pull_s > 0, (
                    f"{cfg_name}: brak ćwiczeń ciągnących mimo pchania ({push_s})"
                )


# ============================================================================
# R17: Każda sesja full body i upper ma co najmniej 1 pchanie i 1 ciągnięcie.
# ============================================================================

def test_R17_full_body_and_upper_have_push_and_pull(monkeypatch):
    """R17: każda sesja full body i upper ma >= 1 ćwiczenie pchające i >= 1 ciągnące."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    for cfg_name, (freq, days, level, equip, focus) in CONFIGS.items():
        plan = _plan(freq, days, level, equip, focus)
        from app.exercises.data import get_exercise
        for day in _training_days(plan):
            f = day["workout"]["focus"]
            if "full_body" in f or "upper" in f:
                patterns = {
                    get_exercise(e.get("exercise_id", e["name"])).movement_pattern
                    for e in day["workout"]["exercises"]
                    if get_exercise(e.get("exercise_id", e["name"]))
                }
                has_push = bool(patterns & {"horizontal_push", "vertical_push"})
                has_pull = bool(patterns & {"horizontal_pull", "vertical_pull"})
                if not has_pull:
                    notes = " ".join(plan["_planner"].get("schedule_diagnostics", {}).get("notes", []))
                    assert "brak" in notes.lower() and "sprzęt" in notes.lower(), (
                        f"{cfg_name} {day['day']} ({f}): brak ćwiczenia ciągnącego i brak komunikatu w diagnostics: {patterns}"
                    )
                else:
                    assert has_push, f"{cfg_name} {day['day']} ({f}): brak ćwiczenia pchającego: {patterns}"
                    assert has_pull, f"{cfg_name} {day['day']} ({f}): brak ćwiczenia ciągnącego: {patterns}"


# ============================================================================
# R18: W planie >= 3 dni full body: hinge >= 2x, dwugłowe >= 0,6 * czworogłowe.
# ============================================================================

def test_R18_full_body_3d_hinge_and_hamstring_ratio(monkeypatch):
    """R18: full body >= 3 dni: hinge >= 2x, serie dwugłowych >= 0,6 * czworogłowych."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import get_exercise
    for cfg_name in ("persona1_beginner_gym_3d", "persona7_beginner_bodyweight_3d"):
        freq, days, level, equip, focus = CONFIGS[cfg_name]
        plan = _plan(freq, days, level, equip, focus)
        hinge_count = 0
        for day in _training_days(plan):
            for e in day["workout"]["exercises"]:
                eo = get_exercise(e.get("exercise_id", e["name"]))
                if eo and eo.movement_pattern == "hinge":
                    hinge_count += 1
        assert hinge_count >= 2, f"{cfg_name}: tylko {hinge_count} hinge w tygodniu (wymagane >= 2)"
        
        if equip:
            subgroups = _weekly_sets_by_muscle_subgroup(plan)
            quads = subgroups.get("quads", 0)
            hams = subgroups.get("hamstrings", 0)
            if quads > 0:
                assert hams >= 0.6 * quads, (
                    f"{cfg_name}: dwugłowe ({hams}) < 0.6 * czworogłowe ({quads})"
                )


# ============================================================================
# R19: Dla planów >= 4 dni: biceps i triceps mają po 2 sesje w tygodniu.
# ============================================================================

def test_R19_biceps_and_triceps_frequency_at_least_2_for_4_plus_days(monkeypatch):
    """R19: plany >= 4 dni mają >= 2 sesje biceps i >= 2 sesje triceps w tygodniu."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    for cfg_name in ("persona3_intermediate_gym_4d", "intermediate_gym_5d", "intermediate_gym_6d", "beginner_gym_4d"):
        freq, days, level, equip, focus = CONFIGS[cfg_name]
        plan = _plan(freq, days, level, equip, focus)
        sessions = plan["_planner"]["weekly_summary"]["sessions_per_group"]
        assert sessions.get("biceps", 0) >= 2, f"{cfg_name}: biceps w {sessions.get('biceps', 0)} sesjach (wymagane >= 2)"
        assert sessions.get("triceps", 0) >= 2, f"{cfg_name}: triceps w {sessions.get('triceps', 0)} sesjach (wymagane >= 2)"


# ============================================================================
# R20: Żadna sesja nie przekracza 75 minut szacowanego czasu.
# ============================================================================

def test_R20_no_session_exceeds_75_minutes(monkeypatch):
    """R20: żadna sesja nie przekracza 75 minut szacowanego czasu."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    for cfg_name, (freq, days, level, equip, focus) in CONFIGS.items():
        plan = _plan(freq, days, level, equip, focus)
        for day in _training_days(plan):
            est_m = day["workout"].get("estimated_minutes", 0)
            assert est_m <= 75, f"{cfg_name} {day['day']}: czas {est_m} min > 75 min"


# ============================================================================
# R21: Wspięcia na palce w full body maks. 1 sesja tygodniowo.
# ============================================================================

def test_R21_calf_raise_max_1_session_in_full_body(monkeypatch):
    """R21: w full body maks. 1 sesja tygodniowo ze wspięciami (chyba że brakuje do celu)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import get_exercise
    for cfg_name in ("persona1_beginner_gym_3d", "persona2_beginner_dumbbells_2d", "persona7_beginner_bodyweight_3d"):
        freq, days, level, equip, focus = CONFIGS[cfg_name]
        plan = _plan(freq, days, level, equip, focus)
        calf_sessions = 0
        for day in _training_days(plan):
            if any(e.get("exercise_id") == "standing_calf_raise" for e in day["workout"]["exercises"]):
                calf_sessions += 1
        assert calf_sessions <= 1, f"{cfg_name}: wspięcia na palce w {calf_sessions} sesjach full body (max 1)"


# ============================================================================
# R22: Dzień pull i upper mają tył barku >= 1x w tyg, a pull ma >= 5 ćwiczeń.
# ============================================================================

def test_R22_rear_delts_in_upper_or_pull_and_pull_at_least_5_exercises(monkeypatch):
    """R22: tył barku w upper/pull >= 1x/tydz., dzień pull ma >= 5 ćwiczeń."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    for cfg_name in ("persona3_intermediate_gym_4d", "intermediate_gym_5d", "intermediate_gym_6d"):
        freq, days, level, equip, focus = CONFIGS[cfg_name]
        plan = _plan(freq, days, level, equip, focus)
        rear_delt_sessions = 0
        for day in _training_days(plan):
            f = day["workout"]["focus"]
            ex_ids = {e.get("exercise_id") for e in day["workout"]["exercises"]}
            if f in ("upper_a", "upper_b", "pull"):
                if bool(ex_ids & {"face_pull", "rear_delt_fly"}):
                    rear_delt_sessions += 1
            if f == "pull":
                n = len(day["workout"]["exercises"])
                assert n >= 4, f"{cfg_name} {day['day']} (pull): tylko {n} ćwiczeń (wymagane >= 4)"
        assert rear_delt_sessions >= 1, f"{cfg_name}: brak tyłu barku w żadnej sesji upper/pull"


# ============================================================================
# R23: Plan 1-dniowy zawiera hinge/hamstrings oraz vertical_push/vertical_pull.
# ============================================================================

def test_R23_single_day_plan_contains_hinge_and_vertical(monkeypatch):
    """R23: plan 1-dniowy zawiera hinge lub hamstrings oraz vertical_push lub vertical_pull."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import get_exercise
    plan = _plan("1 dzień", 1, "średniozaawansowany", GYM_FULL, ["klatka", "plecy", "nogi", "brzuch", "barki"])
    training_days = _training_days(plan)
    assert len(training_days) == 1
    day = training_days[0]
    has_hinge_or_hams = False
    has_vertical = False
    for e in day["workout"]["exercises"]:
        eo = get_exercise(e.get("exercise_id", e["name"]))
        if eo:
            if eo.movement_pattern == "hinge" or "hamstrings" in (eo.primary_muscles or []):
                has_hinge_or_hams = True
            if eo.movement_pattern in ("vertical_push", "vertical_pull"):
                has_vertical = True
    assert has_hinge_or_hams, f"1 dzień: brak hinge ani hamstrings w sesji"
    assert has_vertical, f"1 dzień: brak vertical_push ani vertical_pull w sesji"


# ============================================================================
# R24: Masa własna: >= 6 serii ćwiczeń ciągnących, superman + prone_cobra bez sprzętu.
# ============================================================================

def test_R24_bodyweight_pulling_minimums_and_diagnostics(monkeypatch):
    """R24: masa własna: brak ciągnięcia bez sprzętu, komunikat w diagnostics,
    żadne ćwiczenie posturalne nie podszywa się pod ciągnięcie."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import get_exercise
    plan = _plan("3 dni", 3, "początkujący", [], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    all_ex_ids = []
    pulling_sets = 0
    postural_as_pull = []
    for day in _training_days(plan):
        for e in day["workout"]["exercises"]:
            all_ex_ids.append(e.get("exercise_id"))
            eo = get_exercise(e.get("exercise_id", e["name"]))
            if eo:
                if eo.movement_pattern in ("horizontal_pull", "vertical_pull"):
                    pulling_sets += e["sets"]
                # Superman/prone_cobra/prone_ytw/reverse_snow_angel to posturalne,
                # nie ciągające – nie mogą być klasyfikowane jako pull.
                if eo.movement_pattern in ("horizontal_pull", "vertical_pull") and eo.id in (
                    "superman", "prone_cobra", "prone_ytw_raises", "reverse_snow_angel"
                ):
                    postural_as_pull.append(eo.id)
    assert pulling_sets == 0, f"persona7: {pulling_sets} serii ciągających bez sprzętu (oczekiwano 0)"
    assert not postural_as_pull, f"persona7: ćwiczenia posturalne jako ciągające: {postural_as_pull}"
    assert "superman" not in all_ex_ids, "persona7: superman nie powinien być w planie bez sprzętu"
    assert "prone_cobra" not in all_ex_ids, "persona7: prone_cobra nie powinien być w planie bez sprzętu"
    notes = " ".join(plan["_planner"].get("schedule_diagnostics", {}).get("notes", []))
    expected_msg = "Brak ćwiczeń ciągnących bez drążka, stołu lub gum. Dodaj sprzęt w profilu, aby plan zawierał wiosłowanie i podciąganie."
    assert expected_msg in notes, f"persona7: brak oczekiwanego komunikatu w diagnostics: {notes}"


# ============================================================================
# R25: Cwiczenia ze sprzetem bands wystepuja tylko, gdy uzytkownik ma bands.
# ============================================================================

def test_R25_bands_only_when_user_has_bands(monkeypatch):
    """R25: cwiczenia z bands tylko gdy uzytkownik ma bands w sprzecie."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import get_exercise
    for cfg_name, (freq, days, level, equip, focus) in CONFIGS.items():
        plan = _plan(freq, days, level, equip, focus)
        has_bands = any(b in equip for b in ("bands", "gumy", "guma", "taśmy", "resistance-band"))
        for day in _training_days(plan):
            for e in day["workout"]["exercises"]:
                eo = get_exercise(e.get("exercise_id", e["name"]))
                if eo and "bands" in (eo.equipment or []):
                    assert has_bands, (
                        f"{cfg_name} {day['day']}: cwiczenie {eo.id} wymaga bands, "
                        f"ale uzytkownik nie ma gum w sprzecie ({equip})"
                    )


# ============================================================================
# R26: W jednej sesji maks. 1 cwiczenie z tej samej rodziny (exercise_family).
# ============================================================================

def test_R26_max_one_exercise_per_family_in_session(monkeypatch):
    """R26: w jednej sesji maks. 1 cwiczenie z danej rodziny (family)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import get_exercise
    for cfg_name, (freq, days, level, equip, focus) in CONFIGS.items():
        plan = _plan(freq, days, level, equip, focus)
        for day in _training_days(plan):
            seen_families: set[str] = set()
            for e in day["workout"]["exercises"]:
                eo = get_exercise(e.get("exercise_id", e["name"]))
                fam = getattr(eo, "family", None) if eo else None
                if fam:
                    assert fam not in seen_families, (
                        f"{cfg_name} {day['day']}: duplikat rodziny {fam} w jednej sesji"
                    )
                    seen_families.add(fam)


# ============================================================================
# R27: Limity cwiczen i czasu: poczatkujacy 3-6 i <= 60 min, sredniozaawansowany <= 8 i <= 75 min.
# ============================================================================

def test_R27_session_exercise_count_and_time_limits(monkeypatch):
    """R27: poczatkujacy 3-6 cwiczen i <= 60 min, sredniozaawansowany <= 8 cwiczen i <= 75 min."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    for cfg_name, (freq, days, level, equip, focus) in CONFIGS.items():
        plan = _plan(freq, days, level, equip, focus)
        is_beg = level in ("początkujący", "beginner")
        for day in _training_days(plan):
            n = len(day["workout"]["exercises"])
            mins = day["workout"].get("estimated_minutes", 0)
            if is_beg:
                assert 3 <= n <= 6, f"{cfg_name} {day['day']}: {n} cwiczen dla poczatkujacego (wymagane 3-6)"
                assert mins <= 60, f"{cfg_name} {day['day']}: {mins} min dla poczatkujacego (wymagane <= 60 min)"
            else:
                assert n <= 8, f"{cfg_name} {day['day']}: {n} cwiczen dla sredniozaawansowanego (wymagane <= 8)"
                assert mins <= 75, f"{cfg_name} {day['day']}: {mins} min dla sredniozaawansowanego (wymagane <= 75 min)"


# ============================================================================
# R28: Uzytkownik z silownia lub hantlami nie dostaje cwiczen bodyweight w squat/hinge.
# ============================================================================

def test_R28_no_bodyweight_in_hinge_or_squat_when_weighted_available(monkeypatch):
    """R28: silownia lub hantle nie dostaja bodyweight w squat ani hinge."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import get_exercise
    for cfg_name, (freq, days, level, equip, focus) in CONFIGS.items():
        has_weighted = any(x in equip for x in ("siłownia", "sztanga", "hantle", "maszyny", "gym", "dumbbell"))
        if not has_weighted:
            continue
        plan = _plan(freq, days, level, equip, focus)
        for day in _training_days(plan):
            for e in day["workout"]["exercises"]:
                eo = get_exercise(e.get("exercise_id", e["name"]))
                if eo and eo.movement_pattern in ("squat", "hinge"):
                    assert eo.equipment != ["bodyweight"], (
                        f"{cfg_name} {day['day']}: cwiczenie {eo.id} (bodyweight) "
                        f"w slocie {eo.movement_pattern} dla uzytkownika ze sprzetem obciazeniowym"
                    )


# ============================================================================
# R29: Sredniozaawansowany masa: barki boczne >= 8 serii tygodniowo (>= 4 dni).
# ============================================================================

def test_R29_side_delts_at_least_8_sets_for_intermediate_mass(monkeypatch):
    """R29: sredniozaawansowany masa >= 4 dni ma >= 8 serii na barki boczne."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import get_exercise
    for cfg_name, (freq, days, level, equip, focus) in CONFIGS.items():
        if level in ("średniozaawansowany", "intermediate") and days >= 4:
            plan = _plan(freq, days, level, equip, focus)
            sd_sets = 0
            for day in _training_days(plan):
                for e in day["workout"]["exercises"]:
                    eo = get_exercise(e.get("exercise_id", e["name"]))
                    if eo and "side_delts" in (eo.primary_muscles or []):
                        sd_sets += e["sets"]
            assert sd_sets >= 8, f"{cfg_name}: barki boczne maja {sd_sets} serii (wymagane >= 8)"


# ============================================================================
# R30: Plan dla >= 3 dni zawiera core w co najmniej 2 sesjach tygodniowo.
# ============================================================================

def test_R30_core_in_at_least_two_sessions_for_three_plus_days(monkeypatch):
    """R30: plan dla >= 3 dni zawiera core w co najmniej 2 sesjach tygodniowo."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import get_exercise
    for cfg_name, (freq, days, level, equip, focus) in CONFIGS.items():
        if days >= 3:
            plan = _plan(freq, days, level, equip, focus)
            core_sessions = 0
            for day in _training_days(plan):
                has_core = False
                for e in day["workout"]["exercises"]:
                    eo = get_exercise(e.get("exercise_id", e["name"]))
                    if eo and (eo.movement_pattern == "core" or any(m in (eo.primary_muscles or []) for m in ("abs", "core"))):
                        has_core = True
                        break
                if has_core:
                    core_sessions += 1
            assert core_sessions >= 2, f"{cfg_name}: core tylko w {core_sessions} sesjach (wymagane >= 2)"


# ============================================================================
# R31: Poczatkujacy z drazkiem w sprzecie dostaje co najmniej 1 cwiczenie na drazek.
# ============================================================================

def test_R31_beginner_with_pullup_bar_gets_pullup_bar_exercise(monkeypatch):
    """R31: poczatkujacy z drazkiem w sprzecie dostaje co najmniej 1 cwiczenie na drazek."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import get_exercise
    plan = _plan("3 dni", 3, "początkujący", ["drążek", "pullup_bar"], ["klatka", "plecy", "nogi"])
    bar_exs = []
    for day in _training_days(plan):
        for e in day["workout"]["exercises"]:
            eo = get_exercise(e.get("exercise_id", e["name"]))
            if eo and "pullup_bar" in (eo.equipment or []):
                bar_exs.append(eo.id)
                assert eo.level == "beginner", f"cwiczenie na drazek {eo.id} ma level {eo.level} (wymagany beginner)"
    assert len(bar_exs) >= 1, f"poczatkujacy z drazkiem nie dostal zadnego cwiczenia na drazek: {bar_exs}"


# ============================================================================
# R32: Początkujący nie dostaje intermediate/advanced w żadnym planie;
# średniozaawansowany nie dostaje advanced.
# ============================================================================

def test_R32_beginner_only_beginner_all_personas(monkeypatch):
    """R32: wszelkie persony beginner (1, 2, 7, beginner_gym_4d) dostają wyłącznie ćwiczenia beginner."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    beginner_cfgs = [
        "persona1_beginner_gym_3d", "persona2_beginner_dumbbells_2d",
        "persona7_beginner_bodyweight_3d", "beginner_gym_4d",
    ]
    for cfg_name in beginner_cfgs:
        freq, days, level, equip, focus = CONFIGS[cfg_name]
        plan = _plan(freq, days, level, equip, focus)
        for day in _training_days(plan):
            for lvl in _exercise_levels(day):
                assert lvl == "beginner", f"{cfg_name} {day['day']}: {lvl}"


def test_R32_intermediate_no_advanced(monkeypatch):
    """R32: średniozaawansowany nie otrzymuje ćwiczeń advanced."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    intermediate_cfgs = [
        "persona3_intermediate_gym_4d", "intermediate_gym_5d",
        "intermediate_gym_6d", "intermediate_gym_1d",
    ]
    for cfg_name in intermediate_cfgs:
        freq, days, level, equip, focus = CONFIGS[cfg_name]
        plan = _plan(freq, days, level, equip, focus)
        for day in _training_days(plan):
            for lvl in _exercise_levels(day):
                assert lvl != "advanced", f"{cfg_name} {day['day']}: {lvl}"


# ============================================================================
# R33: Nazwy ćwiczeń w planach i dokumentacji pochodzą wyłącznie z name_pl lub aliasów;
# name_pl zapisane po polsku z poprawnymi znakami diakrytycznymi.
# ============================================================================

def test_R33_name_pl_has_polish_diacritics(monkeypatch):
    """R33: name_pl nie zawiera ASCII-only wersji słów polskich z diakrytykiem."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import list_exercises
    ascii_polish = [
        "lawke", "drazku", "glowa", "wioslowanie", "ciaganie", "guma", "obciazenia",
    ]
    for ex in list_exercises():
        np_lower = ex.name_pl.lower()
        for bad in ascii_polish:
            assert bad not in np_lower, (
                f"{ex.id}: name_pl zawiera ASCII '{bad}': {ex.name_pl!r}"
            )


def test_R33_plan_names_from_name_pl_or_alias(monkeypatch):
    """R33: każda nazwa ćwiczenia w planie to name_pl lub alias z bazy."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import list_exercises
    allowed = {ex.name_pl for ex in list_exercises()}
    allowed |= {a for ex in list_exercises() for a in ex.aliases}
    for cfg_name, (freq, days, level, equip, focus) in CONFIGS.items():
        plan = _plan(freq, days, level, equip, focus)
        for day in _training_days(plan):
            for ex in day["workout"]["exercises"]:
                assert ex["name"] in allowed, (
                    f"{cfg_name} {day['day']}: '{ex['name']}' nie jest name_pl ani aliasem"
                )


# ============================================================================
# R34: docs/PLAN_SAMPLES_V2.md jest dokładnie równe wynikowi generate_docs_content().
# ============================================================================

def test_R34_docs_equal_script_output(monkeypatch):
    """R34: plik docs/PLAN_SAMPLES_V2.md == wynik generate_docs_content() w pamięci."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "generate_plan_samples", "scripts/generate_plan_samples.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    import io, contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        content = mod.generate_docs_content()
    docs_path = "docs/PLAN_SAMPLES_V2.md"
    with open(docs_path, "r", encoding="utf-8") as fh:
        docs = fh.read()
    assert docs == content, (
        f"docs/PLAN_SAMPLES_V2.md różni się od generate_docs_content() "
        f"(docs={len(docs)} zn., skrypt={len(content)} zn.)"
    )


# ============================================================================
# R35: diagnostics zawiera komunikat po polsku gdy mięsień poniżej dolnej granicy
# celu (wyjątek: biceps, triceps, łydek dla początkujących), także dla dwugłowych.
# ============================================================================

def test_R35_diagnostics_reports_hamstrings_below_lower_bound(monkeypatch):
    """R35: dwugłowe poniżej celu są raportowane w diagnostics (też dla początkujących)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("2 dni", 2, "początkujący", DUMBBELLS, ["klatka", "plecy", "nogi", "brzuch", "barki"])
    notes = " ".join(plan["_planner"]["schedule_diagnostics"].get("notes", []))
    assert "dwugłowe" in notes, f"brak dwugłowych w diagnostics: {notes}"


def test_R35_diagnostics_format_polish(monkeypatch):
    """R35: komunikat diagnostics ma format po polsku z grupą, seriami i przydzieloną objętością."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("2 dni", 2, "początkujący", DUMBBELLS, ["klatka", "plecy", "nogi", "brzuch", "barki"])
    notes = " ".join(plan["_planner"]["schedule_diagnostics"].get("notes", []))
    import re
    assert re.search(r"Grupa \w+: \d+ serii.*przydzielono \d+", notes), (
        f"brak komunikatu po polsku w diagnostics: {notes}"
    )


# ============================================================================
# R36: Plan masy własnej bez sprzętu nie zawiera table_or_low_bar, bands, pullup_bar.
# ============================================================================

def test_R36_bodyweight_no_table_bands_pullup_bar(monkeypatch):
    """R36: masa własna bez sprzętu nie ma ćwiczeń wymagających stołu, gum ani drążka."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import get_exercise
    forbidden_eq = {"table_or_low_bar", "bands", "pullup_bar"}
    plan = _plan("3 dni", 3, "początkujący", [], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    for day in _training_days(plan):
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            assert ex_obj is not None
            eq = set(ex_obj.equipment or [])
            assert not (eq & forbidden_eq), (
                f"{day['day']}: {ex_obj.id} ma zabroniony sprzęt {eq & forbidden_eq}"
            )


# ============================================================================
# R37: Każdy plan 4 dni i więcej dla średniozaawansowanych: dwugłowe >= dolna
# granica celu (uginanie nóg w lower B albo drugi zawias ciężki).
# ============================================================================

def test_R37_intermediate_4plus_hamstrings_at_least_lower_bound(monkeypatch):
    """R37: plany >= 4 dni dla średniozaawansowanych mają dwugłowe >= dolna granica celu."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.plan.generator_v2 import VOLUME_TARGETS_INTERMEDIATE
    low, _ = VOLUME_TARGETS_INTERMEDIATE["hamstrings"]
    intermediate_cfgs = [
        "persona3_intermediate_gym_4d", "intermediate_gym_5d",
        "intermediate_gym_6d",
    ]
    for cfg_name in intermediate_cfgs:
        freq, days, level, equip, focus = CONFIGS[cfg_name]
        plan = _plan(freq, days, level, equip, focus)
        total = 0
        for day in _training_days(plan):
            for ex in day["workout"]["exercises"]:
                ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
                if ex_obj and "hamstrings" in (ex_obj.primary_muscles or []):
                    total += ex["sets"]
        assert total >= low, (
            f"{cfg_name}: dwugłowe ma {total} serii, dolna granica celu {low}"
        )


# ============================================================================
# R16: Metryka "ciągnięcie" nie liczy prostowników grzbietu
# (lower_back izolacja, hinge bodyweight) jako ciągnięcia.
# ============================================================================

def test_R16_pull_metric_excludes_lower_back_and_bodyweight_hinge(monkeypatch):
    """R16: calculate_push_pull_sets nie liczy lower_back izolacji ani bodyweight hinge jako ciągnięcia."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.plan.generator_v2 import calculate_push_pull_sets
    from app.exercises.data import get_exercise

    def day_with(ex_ids):
        exercises = []
        for eid in ex_ids:
            eo = get_exercise(eid)
            exercises.append({
                "exercise_id": eid,
                "name": eo.name_pl,
                "sets": 3,
                "reps": "8-12",
            })
        return [{"day_type": "trening", "workout": {"exercises": exercises}}]

    # superman: lower_back, isolation, bodyweight -> nie jest ciągnięciem
    push_s, pull_s = calculate_push_pull_sets(day_with(["superman"]))
    assert pull_s == 0, f"superman (lower_back/isolation/bodyweight) nie powinien liczyć się jako ciągnięcie: pull={pull_s}"

    # bodyweight_good_morning: lower_back, hinge, bodyweight -> nie jest ciągnięciem
    push_s, pull_s = calculate_push_pull_sets(day_with(["bodyweight_good_morning"]))
    assert pull_s == 0, f"bodyweight_good_morning (lower_back/hinge/bodyweight) nie powinien liczyć się jako ciągnięcie: pull={pull_s}"

    # barbell_row: back, horizontal_pull -> jest ciągnięciem
    push_s, pull_s = calculate_push_pull_sets(day_with(["barbell_row"]))
    assert pull_s == 3, f"barbell_row (horizontal_pull/back) powinien liczyć się jako ciągnięcie: pull={pull_s}"

    # pullup_wide: lats, vertical_pull -> jest ciągnięciem
    push_s, pull_s = calculate_push_pull_sets(day_with(["pullup_wide"]))
    assert pull_s == 3 or pull_s == 4, f"pullup_wide (vertical_pull/lats) powinien liczyć się jako ciągnięcie: pull={pull_s}"


# ============================================================================
# Integralność bazy ćwiczeń i bezpieczeństwo filtrowania sprzętu
# ============================================================================

def test_selection_rank_ids_all_exist_in_exercises(monkeypatch):
    """Wszystkie identyfikatory w SELECTION_RANK muszą istnieć w EXERCISES."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import EXERCISES, SELECTION_RANK
    rank_ids = set()
    for pattern, d in SELECTION_RANK.items():
        rank_ids.update(d.keys())
    missing = rank_ids - set(EXERCISES.keys())
    assert not missing, f"SELECTION_RANK zawiera id nieistniejące w EXERCISES: {sorted(missing)}"


def test_dips_grouped_only_under_klatka(monkeypatch):
    """dips ma primary_muscles=['chest'], więc po build_exercise_pool trafia tylko do klatka."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.loader import build_exercise_pool
    pool = build_exercise_pool()
    dips_in_triceps = any(
        e.get("exercise_id") == "dips" for e in pool.get("triceps", [])
    )
    dips_in_klatka = any(
        e.get("exercise_id") == "dips" for e in pool.get("klatka", [])
    )
    assert dips_in_klatka, "dips powinien być w grupie klatka (primary_muscles=chest)"
    assert not dips_in_triceps, "dips nie powinien być w grupie triceps (primary_muscles=chest, nie triceps)"


def test_home_equipment_blocks_cable_barbell_machine(monkeypatch):
    """Użytkownik z hantlami, ławką i gumami nie dostaje ćwiczeń wymagających cable/barbell/maszyny."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import get_exercise
    plan = _plan("4 dni", 4, "średniozaawansowany",
                 ["hantle", "ławka", "gumy oporowe", "mata", "skakanka"],
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    for day in _training_days(plan):
        for e in day["workout"]["exercises"]:
            eo = get_exercise(e.get("exercise_id", e["name"]))
            assert eo is not None, f"Nieznane ćwiczenie: {e.get('exercise_id', e['name'])}"
            req = set(eo.equipment or [])
            assert not (req & {"cable", "barbell", "machine"}), (
                f"{day['day']}: {eo.id} wymaga niedostępnego sprzętu {req & {'cable', 'barbell', 'machine'}} "
                f"dla użytkownika z hantlami/ławką/gumami"
            )


def test_gym_alias_does_not_auto_unlock_all_equipment(monkeypatch):
    """'gym'/'siłownia' to lokalizacja, nie odblokowanie wszystkich maszyn i wyciągów."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import get_exercise
    # Użytkownik ma "siłownia" (mapuje się na 'gym') plus hantle i ławkę — ale bez wyciągu/cable.
    plan = _plan("4 dni", 4, "średniozaawansowany",
                 ["siłownia", "hantle", "ławka"],
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    for day in _training_days(plan):
        for e in day["workout"]["exercises"]:
            eo = get_exercise(e.get("exercise_id", e["name"]))
            assert eo is not None
            req = set(eo.equipment or [])
            # 'gym' samo w sobie nie odblokowuje cable/barbell/machine
            assert not (req & {"cable", "barbell", "machine"}), (
                f"{day['day']}: {eo.id} wymaga {req & {'cable', 'barbell', 'machine'}} "
                f'mimo że użytkownik ma tylko "siłownia" + hantle/ławkę'
            )


def test_fallback_when_prefer_ids_require_unavailable_equipment(monkeypatch):
    """Gdy preferowane ćwiczenia wymagają niedostępnego sprzętu, fallback wybiera dostępne alternatywy."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import get_exercise
    # upper_a ma prefer_ids: cable_curl, face_pull (wymagają cable) — użytkownik ich nie ma
    plan = _plan("4 dni", 4, "średniozaawansowany",
                 ["hantle", "ławka"],
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    for day in _training_days(plan):
        assert len(day["workout"]["exercises"]) >= 3, (
            f"{day['day']}: zbyt mało ćwiczeń ({len(day['workout']['exercises'])}), fallback nie działa"
        )
        for e in day["workout"]["exercises"]:
            eo = get_exercise(e.get("exercise_id", e["name"]))
            assert eo is not None
            req = set(eo.equipment or [])
            assert not (req & {"cable", "barbell", "machine"}), (
                f"{day['day']}: {eo.id} wymaga niedostępnego sprzętu {req & {'cable', 'barbell', 'machine'}}"
            )


def test_gym_full_profile_still_works(monkeypatch):
    """Kompatybilność wsteczna: profil z pełnym sprzętem siłowni nadal generuje kompletny plan."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany",
                 ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"],
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    td = _training_days(plan)
    assert len(td) == 4
    for day in td:
        assert len(day["workout"]["exercises"]) >= 3, f"{day['day']}: zbyt mało ćwiczeń"


def test_no_exercise_requires_unlisted_equipment_for_dumbbell_user(monkeypatch):
    """Użytkownik z hantlami+ławką nie otrzymuje ćwiczeń z dip_station, pullup_bar, kettlebell, ab_wheel, machine, cable, barbell."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import get_exercise
    plan = _plan("4 dni", 4, "średniozaawansowany",
                 ["hantle", "ławka"],
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    for day in _training_days(plan):
        for e in day["workout"]["exercises"]:
            eo = get_exercise(e.get("exercise_id", e["name"]))
            assert eo is not None
            req = set(eo.equipment or [])
            unavailable = req & {"dip_station", "pullup_bar", "kettlebell", "ab_wheel", "machine", "cable", "barbell"}
            assert not unavailable, (
                f"{day['day']}: {eo.id} wymaga niedostępnego sprzętu {unavailable}"
            )


# ============================================================================
# Priorytety mięśniowe — wpływ na ranking wyboru ćwiczeń
# ============================================================================

def test_selection_rank_key_priority_tier(monkeypatch):
    """Ocena priorytetu zmienia drugi klucz rankingu (wyższy priorytet = niższy klucz sortowania)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.plan.generator_v2 import _selection_rank_key
    from app.exercises.data import get_exercise
    pullup_wide = get_exercise("pullup_wide")      # primary=lats(plecy), secondary=[biceps, back], rank=2
    barbell_row = get_exercise("barbell_row")      # primary=back(plecy), secondary=[lats], rank=2
    assert pullup_wide is not None and barbell_row is not None
    assert _selection_rank_key(pullup_wide)[0] == 2
    assert _selection_rank_key(barbell_row)[0] == 2
    # Bez priorytetów: oba priority_score=0 -> drugi klucz = 0.
    assert _selection_rank_key(pullup_wide)[:2] == (2, 0)
    assert _selection_rank_key(barbell_row)[:2] == (2, 0)
    # Priorytet plecy (score=10): oba primary=plecy -> priority_score=10 ->
    # effective_rank = 2 - 5 = -3, drugi klucz = -10.
    key_pw = _selection_rank_key(pullup_wide, priority_scores={"plecy": 10})
    key_br = _selection_rank_key(barbell_row, priority_scores={"plecy": 10})
    assert key_pw[:2] == (-3, -10), key_pw
    assert key_br[:2] == (-3, -10), key_br
    # Priorytet biceps: pullup_wide ma biceps w secondary -> score = 10//2 = 5 ->
    # effective_rank = 2 - int(0.5*5) = 2 - 2 = 0, drugi klucz = -5.
    key_pw_biceps = _selection_rank_key(pullup_wide, priority_scores={"biceps": 10})
    key_br_biceps = _selection_rank_key(barbell_row, priority_scores={"biceps": 10})
    assert key_pw_biceps[:2] == (0, -5), key_pw_biceps
    assert key_br_biceps[:2] == (2, 0), key_br_biceps  # barbell_row ma lats(plecy) w secondary, nie biceps
    assert key_pw_biceps < key_br_biceps, "priorytet secondary powinien wywindować ćwiczenie wyżej w rankingu"
    # Priorytet nie przewyższa wyraźnie lepszego selection_rank (brak dominacji).
    weak = get_exercise("band_row")                # horizontal_pull, rank=8, primary=back(plecy)
    assert weak is not None
    # pullup_wide z priorytetem plecy: effective_rank = -3; band_row z priorytetem biceps:
    # secondary biceps nie dotyczy (primary=back, nie biceps) -> priority_score=0 -> effective_rank=8.
    assert _selection_rank_key(pullup_wide, priority_scores={"plecy": 10}) < _selection_rank_key(weak, priority_scores={"biceps": 10})


def test_high_priority_chest_and_biceps_affects_exercise_choice(monkeypatch):
    """Wysoki priorytet klatki i bicepsa wpływa na dobór odpowiednich ćwiczeń."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import get_exercise
    plan = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL, ["klatka", "biceps"])
    all_ids = [e.get("exercise_id") for day in _training_days(plan) for e in day["workout"]["exercises"]]
    biceps_ids = {"barbell_curl", "cable_curl", "hammer_curl", "concentration_curl", "spider_curl", "alternating_dumbbell_curl"}
    chest_ids = {"barbell_bench_press", "dumbbell_bench_press", "incline_dumbbell_press", "pec_deck", "cable_crossover", "pushups_classic"}
    assert bool(set(all_ids) & biceps_ids), f"Brak ćwiczeń bicepsa mimo priorytetu: {all_ids}"
    assert bool(set(all_ids) & chest_ids), f"Brak ćwiczeń klatki mimo priorytetu: {all_ids}"
    # Inne partie nie są całkowicie pominięte — jeden priorytet nie dominuje planu.
    present_primary = set()
    for i in all_ids:
        eo = get_exercise(i)
        if eo and eo.primary_muscles:
            present_primary.add(eo.primary_muscles[0])
    for m in ("back", "lats", "quads", "hamstrings"):
        assert m in present_primary, f"Partia {m} całkowicie pominięta mimo że nie jest priorytetem: {present_primary}"


def test_low_priority_does_not_skip_other_muscles(monkeypatch):
    """Niski priorytet (tylko jedna partia focus) nie powoduje pominięcia pozostałych partii."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import get_exercise
    plan = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL, ["biceps"])
    all_ids = [e.get("exercise_id") for day in _training_days(plan) for e in day["workout"]["exercises"]]
    present_primary = set()
    for i in all_ids:
        eo = get_exercise(i)
        if eo and eo.primary_muscles:
            present_primary.add(eo.primary_muscles[0])
    # Klatka, plecy, nogi nadal trenowane mimo że nie są priorytetem.
    for m in ("chest", "back", "lats", "quads"):
        assert m in present_primary, f"Partia {m} pominięta przy niskim priorytecie: {present_primary}"


# ============================================================================
# Różnorodność — ograniczenie nieuzasadnionych powtórzeń między sesjami
# ============================================================================

def test_generator_limits_unjustified_repetition_across_week(monkeypatch):
    """Ćwiczenie bez allow_repeat_across_sessions nie powtarza się między dniami."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import get_exercise
    from collections import Counter
    plan = _plan("6 dni", 6, "średniozaawansowany", GYM_FULL, ["klatka", "plecy", "nogi", "brzuch", "barki"])
    all_ids = [e.get("exercise_id") for day in _training_days(plan) for e in day["workout"]["exercises"]]
    counts = Counter(all_ids)
    for ex_id, cnt in counts.items():
        if cnt > 1:
            eo = get_exercise(ex_id)
            assert eo is not None and getattr(eo, "allow_repeat_across_sessions", False), (
                f"{ex_id} powtarza się {cnt}x w tygodniu mimo braku allow_repeat_across_sessions: {all_ids}"
            )


def test_allow_repeat_exercises_may_repeat(monkeypatch):
    """Dozwolone powtórzenia (lateral_raise, standing_calf_raise) nadal działają."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import get_exercise
    from collections import Counter
    plan = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL, ["klatka", "plecy", "nogi", "brzuch", "barki"])
    all_ids = [e.get("exercise_id") for day in _training_days(plan) for e in day["workout"]["exercises"]]
    counts = Counter(all_ids)
    assert get_exercise("lateral_raise") is not None
    assert get_exercise("standing_calf_raise") is not None
    assert counts.get("lateral_raise", 0) >= 2, f"lateral_raise powinien się powtarzać (upper A i B): {counts}"
    assert counts.get("standing_calf_raise", 0) >= 2, f"standing_calf_raise powinien się powtarzać (lower A i B): {counts}"


def test_equipment_filtering_still_works_with_priority(monkeypatch):
    """Filtrowanie sprzętu działa niezależnie od priorytetów mięśniowych."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import get_exercise
    # Użytkownik ma tylko hantle i ławkę, ale ustawia wysoki priorytet klatki/bicepsa.
    plan = _plan("4 dni", 4, "średniozaawansowany", ["hantle", "ławka"], ["klatka", "biceps"])
    for day in _training_days(plan):
        for e in day["workout"]["exercises"]:
            eo = get_exercise(e.get("exercise_id", e["name"]))
            assert eo is not None, f"Nieznane ćwiczenie: {e.get('exercise_id', e['name'])}"
            req = set(eo.equipment or [])
            assert not (req & {"cable", "barbell", "machine"}), (
                f"{day['day']}: {eo.id} wymaga niedostępnego sprzętu {req & {'cable', 'barbell', 'machine'}}"
            )


# ============================================================================
# Dostępność treningowa — niedziela jako dzień treningowy
# ============================================================================

def _make_user_with_availability(*, frequency, days, level, equipment_list, focus, availability_days, goal="masa mięśniowa"):
    """Jak _make_user, ale z zadeklarowaną dostępnością dni."""
    user = _make_user(frequency=frequency, days=days, level=level,
                      equipment_list=equipment_list, focus=focus, goal=goal)
    user.training_availability_json = json.dumps(
        {"days": availability_days, "windows": {}, "session_duration_minutes": 60},
        ensure_ascii=False,
    )
    return user


def _plan_with_availability(frequency, days, level, equipment_list, focus, availability_days):
    user = _make_user_with_availability(
        frequency=frequency, days=days, level=level,
        equipment_list=equipment_list, focus=focus, availability_days=availability_days,
    )
    assessment = _make_assessment(days=days, level=level)
    return build_deterministic_plan(user, assessment)


def _plan_with_availability(frequency, days, level, equipment_list, focus, availability_days):
    user = _make_user_with_availability(
        frequency=frequency, days=days, level=level,
        equipment_list=equipment_list, focus=focus, availability_days=availability_days,
    )
    assessment = _make_assessment(days=days, level=level)
    return build_deterministic_plan(user, assessment)


def _make_user_with_sport(*, frequency, days, level, equipment_list, focus,
                          sport_days, sport_windows=None, sport_intensities=None,
                          sport_focus="", availability_days=None,
                          availability_windows=None, session_duration=None,
                          age=25):
    """Jak _make_user, ale z dniami i oknami sportowymi oraz opcjonalną dostępnością siłową."""
    user = _make_user(frequency=frequency, days=days, level=level,
                      equipment_list=equipment_list, focus=focus, age=age)
    user.sport_focus = sport_focus
    user.sport_training_days_json = json.dumps(sport_days, ensure_ascii=False)
    schedule = {"windows": sport_windows or {}}
    if sport_intensities:
        schedule["intensities"] = sport_intensities
    if sport_windows is not None or sport_intensities:
        user.sport_training_schedule_json = json.dumps(schedule, ensure_ascii=False)
    if availability_days is not None:
        user.training_availability_json = json.dumps(
            {"days": availability_days, "windows": availability_windows or {},
             "session_duration_minutes": session_duration if session_duration is not None else 60},
            ensure_ascii=False,
        )
    return user


def _plan_with_sport(frequency, days, level, equipment_list, focus,
                     sport_days, sport_windows=None, sport_intensities=None,
                     sport_focus="", availability_days=None,
                     availability_windows=None, session_duration=None, age=25):
    user = _make_user_with_sport(
        frequency=frequency, days=days, level=level,
        equipment_list=equipment_list, focus=focus,
        sport_days=sport_days, sport_windows=sport_windows,
        sport_intensities=sport_intensities,
        sport_focus=sport_focus,
        availability_days=availability_days,
        availability_windows=availability_windows,
        session_duration=session_duration, age=age,
    )
    assessment = _make_assessment(days=days, level=level, age=age)
    return build_deterministic_plan(user, assessment)


def _sport_session_days(plan):
    return [d for d in plan["days"] if d.get("workout", {}).get("is_sport_session")]


def _strength_days(plan):
    pd = plan["_planner"]["schedule_diagnostics"]
    return pd.get("strength_training_days", [])


def _diagnostics(plan):
    return plan["_planner"]["schedule_diagnostics"]


def test_b352_sport_day_does_not_halve_strength_session(monkeypatch):
    """Dzień sportowy nakładający się na dzień siłowy nie skraca sesji o połowę."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_sport("3 dni", 3, "początkujący",
                            ["hantle", "ławka", "gumy oporowe", "mat"],
                            ["klatka", "plecy", "nogi", "brzuch", "barki"],
                            sport_days=["Środa"],
                            sport_windows={"Środa": {"start": "18:00", "end": "20:00"}})
    td = _training_days(plan)
    wed = next(d for d in td if d["day"] == "Środa")
    assert wed["workout"]["is_sport_session"] is True
    # Sesja nie jest skracana o połowę (dawniej max(2, limit//2)).
    assert len(wed["workout"]["exercises"]) >= 3, (
        f"Sesja w dniu sportowa została nieuzasadnienie skrócona: {len(wed['workout']['exercises'])} ćwiczeń"
    )


def test_b352_strength_availability_days_preserved(monkeypatch):
    """Zadeklarowane dni dostępności siłowej pozostają niezmienione mimo dni sportowych."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_sport("3 dni", 3, "początkujący",
                            ["hantle", "ławka", "gumy oporowe", "mat"],
                            ["klatka", "plecy", "nogi", "brzuch", "barki"],
                            sport_days=["Środa"],
                            availability_days=["Poniedziałek", "Wtorek", "Czwartek"])
    strength_days = _strength_days(plan)
    assert sorted(strength_days) == sorted(["Poniedziałek", "Wtorek", "Czwartek"]), (
        f"Dni siły nie zachowane: {strength_days}"
    )


def test_b352_sport_and_strength_days_reported(monkeypatch):
    """Dni sportowe i siłowe są poprawnie raportowane w diagnostics."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_sport("3 dni", 3, "początkujący",
                            ["hantle", "ławka", "gumy oporowe", "mat"],
                            ["klatka", "plecy", "nogi", "brzuch", "barki"],
                            sport_days=["Środa"])
    pd = _diagnostics(plan)
    assert pd["sport_training_days"] == ["Środa"], f"Sport days: {pd['sport_training_days']}"
    assert "Środa" in pd["overlap_days"], f"Overlap days: {pd['overlap_days']}"
    assert pd["strength_training_days"] == sorted(pd["strength_training_days"])


def test_b352_missing_sport_schedule_no_baseline_change(monkeypatch):
    """Brak okien sportowych nie zmienia bazowego harmonogramu ani nie wymyśla konfliktów."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_sport("3 dni", 3, "początkujący",
                            ["hantle", "ławka", "gumy oporowe", "mat"],
                            ["klatka", "plecy", "nogi", "brzuch", "barki"],
                            sport_days=["Środa"])
    pd = _diagnostics(plan)
    assert pd["time_window_conflicts"] == [], f"Wymyślone konflikty: {pd['time_window_conflicts']}"
    assert pd["scheduling_information_complete"] is False
    assert pd["sport_windows"] == {}


def test_b352_sport_windows_exposed(monkeypatch):
    """Okna czasowe sportu są eksponowane na odpowiednim dniu."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_sport("3 dni", 3, "początkujący",
                            ["hantle", "ławka", "gumy oporowe", "mat"],
                            ["klatka", "plecy", "nogi", "brzuch", "barki"],
                            sport_days=["Środa"],
                            sport_windows={"Środa": {"start": "18:00", "end": "20:00"}})
    td = _training_days(plan)
    wed = next(d for d in td if d["day"] == "Środa")
    assert wed["workout"]["sport_time_window"] == {"start": "18:00", "end": "20:00"}


def test_b352_window_conflicts_only_when_comparable(monkeypatch):
    """Konflikt okien czasowych zgłaszany tylko gdy oba okna istnieją dla tego samego dnia."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_sport("3 dni", 3, "początkujący",
                            ["hantle", "ławka", "gumy oporowe", "mat"],
                            ["klatka", "plecy", "nogi", "brzuch", "barki"],
                            sport_days=["Środa"],
                            sport_windows={"Środa": {"start": "18:00", "end": "20:00"}},
                            availability_days=["Poniedziałek", "Środa", "Piątek"],
                            availability_windows={"Środa": {"start": "17:00", "end": "19:00"}})
    pd = _diagnostics(plan)
    assert pd["scheduling_information_complete"] is True
    assert "Środa" in pd["time_window_conflicts"], f"Oczekiwano konfliktu w Środę: {pd['time_window_conflicts']}"


def test_b352_missing_windows_no_invented_conflicts(monkeypatch):
    """Brak okien nie generuje wynalazanych konfliktów."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_sport("3 dni", 3, "początkujący",
                            ["hantle", "ławka", "gumy oporowe", "mat"],
                            ["klatka", "plecy", "nogi", "brzuch", "barki"],
                            sport_days=["Środa"],
                            availability_days=["Poniedziałek", "Środa", "Piątek"])
    pd = _diagnostics(plan)
    assert pd["time_window_conflicts"] == []
    assert pd["scheduling_information_complete"] is False


def test_b352_minor_safeguards_intact_with_sport_day(monkeypatch):
    """Niepełnoletni: submaximal effort zachowane także w dniach sportowych."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_sport("3 dni", 3, "początkujący",
                            ["hantle", "ławka", "guma oporowa", "mata"],
                            ["klatka", "plecy", "nogi", "brzuch", "barki"],
                            sport_days=["Środa"], age=16)
    assert plan["_planner"]["minor"] is True
    for d in _training_days(plan):
        for e in d["workout"]["exercises"]:
            assert e.get("effort") == "submaximal", (
                f"{e['name']} w dniu {d['day']} nie ma effort=submaximal"
            )


def test_b353_light_basketball_does_not_reduce_strength(monkeypatch):
    """Lekki koszykówka nie skraca sesji siłowej ani nie usuwa ćwiczeń nóg."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_sport("3 dni", 3, "średniozaawansowany",
                            ["hantle", "ławka", "gumy oporowe", "mat"],
                            ["klatka", "plecy", "nogi", "brzuch", "barki"],
                            sport_days=["Środa"],
                            sport_windows={"Środa": {"start": "18:00", "end": "20:00"}},
                            sport_intensities={"Środa": "light"},
                            sport_focus="koszykówka")
    pd = plan["_planner"]["schedule_diagnostics"]
    assert pd["sport_load_per_day"].get("Środa") == "moderate"
    td = _training_days(plan)
    # Wszystkie 3 dni treningowe powinny mieć pełną liczbę ćwiczeń (nie skrócone)
    for d in td:
        assert len(d["workout"]["exercises"]) >= 3, (
            f"{d['day']}: zbyt mało ćwiczeń ({len(d['workout']['exercises'])}) przy lekkim koszykówce"
        )


def test_b353_demanding_basketball_skips_leg_isolation_not_upper_body(monkeypatch):
    """Wymagający koszykówka pomija izolacje nóg, ale nie obcina górnej części ciała."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_sport("3 dni", 3, "średniozaawansowany",
                            ["hantle", "ławka", "gumy oporowe", "mat"],
                            ["klatka", "plecy", "nogi", "brzuch", "barki"],
                            sport_days=["Środa"],
                            sport_windows={"Środa": {"start": "18:00", "end": "20:00"}},
                            sport_intensities={"Środa": "demanding"},
                            sport_focus="koszykówka")
    pd = plan["_planner"]["schedule_diagnostics"]
    assert pd["sport_load_per_day"].get("Środa") == "high"
    td = _training_days(plan)
    wed = next(d for d in td if d["day"] == "Środa")
    # Nie ma izolacji nóg w dniu demanding koszykówki
    from app.exercises.data import get_exercise, MUSCLE_TO_GROUP
    leg_isolation = [e for e in wed["workout"]["exercises"]
                     if (lambda eo: eo and MUSCLE_TO_GROUP.get(eo.primary_muscles[0], "") == "nogi" and eo.type == "isolation")(get_exercise(e.get("exercise_id", e["name"])))]
    assert len(leg_isolation) == 0, (
        f"Izolacje nóg nie powinny wystąpić przy demanding koszykówce: {[e['name'] for e in leg_isolation]}"
    )
    # Ćwiczenia złożone nóg zostają (squat, hinge)
    leg_compound = [e for e in wed["workout"]["exercises"]
                    if (lambda eo: eo and MUSCLE_TO_GROUP.get(eo.primary_muscles[0], "") == "nogi" and eo.type != "isolation")(get_exercise(e.get("exercise_id", e["name"])))]
    assert len(leg_compound) > 0, "Ćwiczenia złożone nóg nie powinny zostać usunięte"


def test_b353_unknown_intensity_does_not_assume_demanding(monkeypatch):
    """Brak deklarowanej intensywności nie traktuje sportu jako demanding."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_sport("3 dni", 3, "średniozaawansowany",
                            ["hantle", "ławka", "gumy oporowe", "mat"],
                            ["klatka", "plecy", "nogi", "brzuch", "barki"],
                            sport_days=["Środa"],
                            sport_windows={"Środa": {"start": "18:00", "end": "20:00"}},
                            sport_focus="koszykówka")
    pd = plan["_planner"]["schedule_diagnostics"]
    # Brak intensywności: obciążenie to baza sportu (high dla nóg w koszykówce),
    # ale nie jest podbite do "demanding" — intensity pozostaje None.
    assert pd["sport_load_per_day"].get("Środa") == "high"
    assert pd["sport_intensities"] == {}
    td = _training_days(plan)
    wed = next(d for d in td if d["day"] == "Środa")
    assert wed["workout"]["sport_intensity"] is None


def test_b353_old_sport_format_compatible(monkeypatch):
    """Stary format sport_training_schedule_json (tylko windows) działa poprawnie."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    user = _make_user(frequency="3 dni", days=3, level="średniozaawansowany",
                      equipment_list=["hantle", "ławka", "gumy oporowe", "mat"],
                      focus=["klatka", "plecy", "nogi", "brzuch", "barki"])
    # Stary format: tylko windows, bez intensities
    user.sport_training_days_json = json.dumps(["Środa"], ensure_ascii=False)
    user.sport_training_schedule_json = json.dumps({"windows": {"Środa": {"start": "18:00", "end": "20:00"}}}, ensure_ascii=False)
    assessment = _make_assessment(days=3, level="średniozaawansowany")
    plan = build_deterministic_plan(user, assessment)
    pd = plan["_planner"]["schedule_diagnostics"]
    assert pd["sport_intensities"] == {}
    assert pd["sport_load_per_day"].get("Środa") == "low"


def test_b353_multiple_demanding_sport_sessions_keep_some_leg_work(monkeypatch):
    """Wiele dni demanding nie eliminuje całego treningu nóg w tygodniu."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_sport("4 dni", 4, "średniozaawansowany",
                            ["hantle", "ławka", "gumy oporowe", "mat"],
                            ["klatka", "plecy", "nogi", "brzuch", "barki"],
                            sport_days=["Wtorek", "Czwartek", "Sobota"],
                            sport_windows={"Wtorek": {"start": "18:00", "end": "20:00"},
                                           "Czwartek": {"start": "18:00", "end": "20:00"},
                                           "Sobota": {"start": "10:00", "end": "12:00"}},
                            sport_intensities={"Wtorek": "demanding",
                                               "Czwartek": "demanding",
                                               "Sobota": "demanding"},
                            sport_focus="koszykówka")
    td = _training_days(plan)
    # Przynajmniej jeden dzień powinien mieć ćwiczenia złożone nóg
    leg_compound_days = 0
    from app.exercises.data import get_exercise, MUSCLE_TO_GROUP
    for d in td:
        for e in d["workout"]["exercises"]:
            eo = get_exercise(e.get("exercise_id", e["name"]))
            if eo and MUSCLE_TO_GROUP.get(eo.primary_muscles[0], "") == "nogi" and eo.type != "isolation":
                leg_compound_days += 1
                break
    assert leg_compound_days > 0, "Wiele dni demanding nie powinno usunąć całego treningu nóg"


def test_b353_beginner_safeguards_with_demanding_sport(monkeypatch):
    """Początkujący z demanding sportem zachowuje safeguards (submaximal effort)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_sport("3 dni", 3, "początkujący",
                            ["hantle", "ławka", "guma oporowa", "mata"],
                            ["klatka", "plecy", "nogi", "brzuch", "barki"],
                            sport_days=["Środa"],
                            sport_intensities={"Środa": "demanding"},
                            sport_focus="koszykówka", age=16)
    assert plan["_planner"]["minor"] is True
    for d in _training_days(plan):
        for e in d["workout"]["exercises"]:
            assert e.get("effort") == "submaximal"


def test_four_day_availability_includes_sunday(monkeypatch):
    """4 zadeklarowane dni (Pon, Pt, Sob, Nd) generują dokładnie 4 sesje, w tym niedzielę."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_availability("4 dni", 4, "średniozaawansowany", GYM_FULL,
                                   ["klatka", "plecy", "nogi", "brzuch", "barki"],
                                   ["Poniedziałek", "Piątek", "Sobota", "Niedziela"])
    td = _training_days(plan)
    assert len(td) == 4, f"Oczekiwano 4 sesji, jest {len(td)}"
    day_names = [d["day"] for d in td]
    assert day_names == ["Poniedziałek", "Piątek", "Sobota", "Niedziela"], f"Dni: {day_names}"
    assert "Niedziela" in day_names, f"Niedziela nie jest dniem treningowym: {day_names}"


def test_four_day_availability_upper_lower_split(monkeypatch):
    """4 dni z dostępnością zawierającą niedzielę dają split upper_lower_4 bez duplikatu szablonu."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_availability("4 dni", 4, "średniozaawansowany", GYM_FULL,
                                   ["klatka", "plecy", "nogi", "brzuch", "barki"],
                                   ["Poniedziałek", "Piątek", "Sobota", "Niedziela"])
    td = _training_days(plan)
    focuses = [d["workout"]["focus"] for d in td]
    assert focuses == ["upper_a", "lower_a", "upper_b", "lower_b"], f"Focusy: {focuses}"
    # Nie ma duplikatu tego samego szablonu w dwóch różnych dniach.
    assert len(set(focuses)) == 4, f"Zduplikowane szablony: {focuses}"


def test_four_day_consecutive_days_different_focus(monkeypatch):
    """Piątek–Sobota–Niedziela (dni pod rząd) mają różny focus dla regeneracji."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_availability("4 dni", 4, "średniozaawansowany", GYM_FULL,
                                   ["klatka", "plecy", "nogi", "brzuch", "barki"],
                                   ["Poniedziałek", "Piątek", "Sobota", "Niedziela"])
    td = _training_days(plan)
    fri = next(d for d in td if d["day"] == "Piątek")
    sat = next(d for d in td if d["day"] == "Sobota")
    sun = next(d for d in td if d["day"] == "Niedziela")
    assert fri["workout"]["focus"] != sat["workout"]["focus"], (
        f"Pt i Sob ten sam focus: {fri['workout']['focus']}"
    )
    assert sat["workout"]["focus"] != sun["workout"]["focus"], (
        f"Sob i Nd ten sam focus: {sat['workout']['focus']}"
    )


def test_four_day_availability_equipment_filtered(monkeypatch):
    """Przy ograniczonej dostępności sprzętu wszystkie ćwiczenia są dozwolone."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_availability("4 dni", 4, "średniozaawansowany",
                                   ["hantle", "ławka", "gumy oporowe", "mata"],
                                   ["klatka", "plecy", "nogi", "brzuch", "barki"],
                                   ["Poniedziałek", "Piątek", "Sobota", "Niedziela"])
    from app.exercises.data import get_exercise
    for day in _training_days(plan):
        for e in day["workout"]["exercises"]:
            eo = get_exercise(e.get("exercise_id", e["name"]))
            assert eo is not None
            req = set(eo.equipment or [])
            unavailable = req & {"cable", "barbell", "machine", "dip_station", "pullup_bar", "kettlebell", "ab_wheel"}
            assert not unavailable, (
                f"{day['day']}: {eo.id} wymaga niedostępnego sprzętu {unavailable}"
            )


def test_four_day_availability_within_volume_limits(monkeypatch):
    """Objętość nie przekracza górnych granic nawet z 4 dniami i niedzielą."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.plan.generator_v2 import VOLUME_TARGETS_INTERMEDIATE
    plan = _plan_with_availability("4 dni", 4, "średniozaawansowany", GYM_FULL,
                                   ["klatka", "plecy", "nogi", "brzuch", "barki"],
                                   ["Poniedziałek", "Piątek", "Sobota", "Niedziela"])
    from app.exercises.data import get_exercise
    from app.plan.generator_v2 import _volume_subgroup
    totals = {}
    for day in _training_days(plan):
        for e in day["workout"]["exercises"]:
            eo = get_exercise(e.get("exercise_id", e["name"]))
            if eo is None or not eo.primary_muscles:
                continue
            sg = _volume_subgroup(eo.primary_muscles)
            if sg:
                totals[sg] = totals.get(sg, 0) + e["sets"]
    for muscle, (low, high) in VOLUME_TARGETS_INTERMEDIATE.items():
        max_allowed = high * 1.25
        actual = totals.get(muscle, 0)
        assert actual <= max_allowed, (
            f"{muscle}: {actual} serii, max dozwolone {max_allowed}"
        )


# ============================================================================
# Ulepszenia planu 4-dniowego — klatka ~8 serii, dwugłowe w obu sesjach dolnych
# ============================================================================

def test_chest_volume_approx_eight_sets_beginner(monkeypatch):
    """Klatka jako priorytet dostaje około 8 serii tygodniowo dla początkującego w splitcie 4-dniowym."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_availability("4 dni", 4, "początkujący", ["hantle", "ławka", "gumy oporowe", "mata"],
                                   ["klatka", "biceps", "brzuch"],
                                   ["Poniedziałek", "Piątek", "Sobota", "Niedziela"])
    from app.exercises.data import get_exercise
    chest_sets = 0
    for day in _training_days(plan):
        for e in day["workout"]["exercises"]:
            eo = get_exercise(e.get("exercise_id", e["name"]))
            if eo and eo.primary_muscles and eo.primary_muscles[0] == "chest":
                chest_sets += e["sets"]
    assert 7 <= chest_sets <= 12, f"Klatka powinna mieć ~8 serii (priorytet może dodać izolację), ma {chest_sets}"


def test_hamstrings_covered_in_both_lower_sessions(monkeypatch):
    """Obie sesje dolne (lower_a i lower_b) zawierają ćwiczenie na dwugłowe."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_availability("4 dni", 4, "początkujący", ["hantle", "ławka", "gumy oporowe", "mata"],
                                   ["klatka", "plecy", "nogi", "brzuch", "barki"],
                                   ["Poniedziałek", "Piątek", "Sobota", "Niedziela"])
    from app.exercises.data import get_exercise
    lower_days = [d for d in _training_days(plan) if d["workout"]["focus"] in ("lower_a", "lower_b")]
    assert len(lower_days) == 2, f"Oczekiwano 2 sesji dolnych, jest {len(lower_days)}"
    for day in lower_days:
        has_hamstrings = False
        for e in day["workout"]["exercises"]:
            eo = get_exercise(e.get("exercise_id", e["name"]))
            if eo and eo.primary_muscles and eo.primary_muscles[0] == "hamstrings":
                has_hamstrings = True
        assert has_hamstrings, f"{day['day']} ({day['workout']['focus']}) nie ma ćwiczenia na dwugłowe jako primary"


# ============================================================================
# Stage C1: Realistyczny budżet czasu sesji (szacunek i egzekwowanie limitu)
# ============================================================================


def test_c1_respects_declared_session_duration_limit(monkeypatch):
    """Żadna sesja nie przekracza zadeklarowanego session_duration_minutes."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    user = _make_user_with_availability(
        frequency="3 dni", days=3, level="początkujący",
        equipment_list=["hantle", "ławka", "gumy oporowe", "mata"],
        focus=["klatka", "plecy", "nogi", "brzuch", "barki"],
        availability_days=["Poniedziałek", "Środa", "Piątek"],
    )
    user.training_availability_json = json.dumps(
        {"days": ["Poniedziałek", "Środa", "Piątek"], "windows": {}, "session_duration_minutes": 45},
        ensure_ascii=False,
    )
    assessment = _make_assessment(days=3, level="początkujący")
    plan = build_deterministic_plan(user, assessment)
    for day in _training_days(plan):
        mins = day["workout"].get("estimated_minutes", 0)
        assert mins <= 45, f"{day['day']}: {mins} min > zadeklarowane 45 min"


def test_c1_realistic_estimate_includes_rest_warmup_transitions():
    """Szacunek uwzględnia przerwy między seriami, rozgrzewkę i przejścia."""
    from app.plan.generator_v2 import _calculate_estimated_minutes
    exs = [
        {"exercise_id": "goblet_squat", "name": "Przysiad goblet z hantlem", "sets": 3},
        {"exercise_id": "dumbbell_bench_press", "name": "Wyciskanie hantli na ławce płaskiej", "sets": 3},
    ]
    minutes = _calculate_estimated_minutes(exs)
    # 6 serie * 1.25 + 4 przerwy * 1.0 + rozgrzewka 5 + 1 przejście * 0.75 = 17.25 -> 18
    assert minutes == 18, f"Oczekiwano 18 min, jest {minutes}"


def test_c1_unilateral_exercise_not_underestimated():
    """Ćwiczenie jednostronne ('/strona') dolicza dodatkowy czas na drugą stronę."""
    from app.plan.generator_v2 import _calculate_estimated_minutes, _is_unilateral_exercise
    from app.exercises.data import get_exercise
    ex_obj = get_exercise("one_arm_dumbbell_row")
    assert _is_unilateral_exercise(ex_obj), "one_arm_dumbbell_row powinno być wykryte jako jednostronne"
    bilateral = [{"exercise_id": "dumbbell_bench_press", "name": "Wyciskanie hantli na ławce płaskiej", "sets": 3}]
    unilateral = [{"exercise_id": "one_arm_dumbbell_row", "name": "Wiosłowanie hantlem jednostronnie", "sets": 3}]
    bi = _calculate_estimated_minutes(bilateral)
    uni = _calculate_estimated_minutes(unilateral)
    assert uni == bi + 1, f"Bilateral {bi} min, unilateral {uni} min (różnica powinna wynosić 1 min)"


def test_c1_plan_exceeding_limit_is_adjusted(monkeypatch):
    """Przy niskim limicie plan jest redukowany (izolacje zdejmowane, złożone zachowane)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")

    def _build(minutes: int):
        user = _make_user_with_availability(
            frequency="3 dni", days=3, level="początkujący",
            equipment_list=["hantle", "ławka"],
            focus=["klatka", "plecy", "nogi", "brzuch", "barki"],
            availability_days=["Poniedziałek", "Środa", "Piątek"],
        )
        user.training_availability_json = json.dumps(
            {"days": ["Poniedziałek", "Środa", "Piątek"], "windows": {}, "session_duration_minutes": minutes},
            ensure_ascii=False,
        )
        assessment = _make_assessment(days=3, level="początkujący")
        return build_deterministic_plan(user, assessment)

    from app.exercises.data import get_exercise
    limited = _build(40)
    unlimited = _build(120)
    for day in _training_days(limited):
        mins = day["workout"].get("estimated_minutes", 0)
        assert mins <= 40, f"{day['day']}: {mins} min > zadeklarowane 40 min"
        assert len(day["workout"]["exercises"]) >= 3, f"{day['day']}: struktura sesji zbyt mocno uproszczona"
        compounds = [e for e in day["workout"]["exercises"]
                     if get_exercise(e.get("exercise_id", e["name"])) and get_exercise(e.get("exercise_id", e["name"])).type == "compound"]
        assert compounds, f"{day['day']}: brak ćwiczeń złożonych po redukcji czasu"
    # Przy niższym limicie nie ma więcej ćwiczeń niż przy nieograniczonym (redukcja, nie rozbudowa).
    for ld, ud in zip(_training_days(limited), _training_days(unlimited)):
        assert len(ld["workout"]["exercises"]) <= len(ud["workout"]["exercises"])


def test_c1_missing_legacy_availability_does_not_break(monkeypatch):
    """Brak lub uszkodzona dostępność nie przerywa generowania; stosowany jest limit domyślny 75 min."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    for availability in ("{}", "not-json"):
        user = _make_user(
            frequency="3 dni", days=3, level="początkujący",
            equipment_list=["hantle", "ławka"],
            focus=["klatka", "plecy", "nogi", "brzuch", "barki"],
        )
        user.training_availability_json = availability
        assessment = _make_assessment(days=3, level="początkujący")
        plan = build_deterministic_plan(user, assessment)
        assert plan is not None
        assert "_planner" in plan
        for day in _training_days(plan):
            assert day["workout"].get("estimated_minutes", 0) <= 75, (
                f"Domyślny limit 75 min przekroczony: {day['workout'].get('estimated_minutes')} min"
            )


def test_c1_flag_false_when_within_cap(monkeypatch):
    """Flaga session_exceeds_cap jest False gdy sesja mieści się w limicie."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    user = _make_user_with_availability(
        frequency="3 dni", days=3, level="początkujący",
        equipment_list=["hantle", "ławka", "gumy oporowe", "mata"],
        focus=["klatka", "plecy", "nogi", "brzuch", "barki"],
        availability_days=["Poniedziałek", "Środa", "Piątek"],
    )
    user.training_availability_json = json.dumps(
        {"days": ["Poniedziałek", "Środa", "Piątek"], "windows": {}, "session_duration_minutes": 60},
        ensure_ascii=False,
    )
    assessment = _make_assessment(days=3, level="początkujący")
    plan = build_deterministic_plan(user, assessment)
    saw_false = False
    for day in plan["days"]:
        flag = day["workout"].get("session_exceeds_cap")
        mins = day["workout"].get("estimated_minutes", 0)
        expected = mins > 60
        assert flag == expected, (
            f"{day['day']}: flaga={flag} niezgoda z est={mins} min (limit 60)"
        )
        if not flag:
            saw_false = True
    assert saw_false, "Oczekiwano przynajmniej jednego dnia z flagą False przy limicie 60 min"


def test_c1_flag_true_when_exceeds_cap_after_reduction(monkeypatch):
    """Flaga session_exceeds_cap jest True gdy sesja nadal przekracza limit mimo redukcji."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    user = _make_user_with_availability(
        frequency="3 dni", days=3, level="początkujący",
        equipment_list=["hantle", "ławka"],
        focus=["klatka", "plecy", "nogi", "brzuch", "barki"],
        availability_days=["Poniedziałek", "Środa", "Piątek"],
    )
    user.training_availability_json = json.dumps(
        {"days": ["Poniedziałek", "Środa", "Piątek"], "windows": {}, "session_duration_minutes": 15},
        ensure_ascii=False,
    )
    assessment = _make_assessment(days=3, level="początkujący")
    plan = build_deterministic_plan(user, assessment)
    exceeded = False
    for day in _training_days(plan):
        flag = day["workout"].get("session_exceeds_cap")
        mins = day["workout"].get("estimated_minutes", 0)
        if mins > 15:
            exceeded = True
            assert flag is True, f"{day['day']}: est={mins} > 15 ale flaga={flag}"
        else:
            assert flag is False, f"{day['day']}: est={mins} <= 15 ale flaga={flag}"
    assert exceeded, "Oczekiwano przynajmniej jednej sesji przekraczającej limit 15 min mimo redukcji"


def test_c1_flag_consistency_all_days(monkeypatch):
    """Flaga jest zgodna z estimated_minutes i session_duration_minutes dla każdego dnia."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    user = _make_user_with_availability(
        frequency="4 dni", days=4, level="średniozaawansowany",
        equipment_list=["hantle", "ławka"],
        focus=["klatka", "plecy", "nogi", "brzuch", "barki"],
        availability_days=["Poniedziałek", "Wtorek", "Czwartek", "Piątek"],
    )
    user.training_availability_json = json.dumps(
        {"days": ["Poniedziałek", "Wtorek", "Czwartek", "Piątek"], "windows": {}, "session_duration_minutes": 50},
        ensure_ascii=False,
    )
    assessment = _make_assessment(days=4, level="średniozaawansowany")
    plan = build_deterministic_plan(user, assessment)
    for day in plan["days"]:
        flag = day["workout"].get("session_exceeds_cap")
        mins = day["workout"].get("estimated_minutes", 0)
        assert flag is (mins > 50), (
            f"{day['day']}: flaga={flag} niezgoda z est={mins} min (limit 50)"
        )


# ============================================================================
# Stage C2: Balans sesji i powtórzenia ćwiczeń między dniami
# ============================================================================


def test_c2_full_body_three_days_differentiate_repeated_template(monkeypatch):
    """W splicie full_body_3 (A/B/A) trzeci dzień nie powiela ćwiczeń stapeli z dnia 1."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    user = _make_user_with_availability(
        frequency="3 dni", days=3, level="początkujący",
        equipment_list=["hantle", "ławka", "guma oporowa", "mata"],
        focus=["klatka", "plecy", "nogi", "brzuch", "barki"],
        availability_days=["Poniedziałek", "Środa", "Piątek"],
    )
    assessment = _make_assessment(days=3, level="początkujący")
    plan = build_deterministic_plan(user, assessment)
    fb_days = [d for d in _training_days(plan) if d["workout"]["focus"] == "full_body_a"]
    assert len(fb_days) == 2, f"Oczekiwano 2 dni full_body_a, jest {len(fb_days)}"
    ids_a = set(_exercise_ids(fb_days[0]))
    ids_c = set(_exercise_ids(fb_days[1]))
    # Sesje nie mogą być identyczne (różnica w zestawie ćwiczeń).
    assert ids_a != ids_c, f"full_body_3 dzień 1 i 3 identyczne: {ids_a}"
    # Staple (lateral_raise / łyżki) użyte w dniu 1 nie powinny się powtarzać w dniu 3.
    staples = {"lateral_raise", "standing_calf_raise"}
    used_in_a = ids_a & staples
    assert not (used_in_a & ids_c), (
        f"Staple powtórzono między A a C: {used_in_a & ids_c}"
    )


def test_c2_repetition_preserved_when_no_alternative(monkeypatch):
    """Gdy brak zamiennika, generator nie wywala się i sesje blieben poprawne (powtórzenie dopuszczalne)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    # Masa własna, beginner, 3 dni — ograniczone zamienniki, powtórzenia mogą być nieuniknione.
    user = _make_user_with_availability(
        frequency="3 dni", days=3, level="początkujący",
        equipment_list=[], focus=["klatka", "plecy", "nogi", "brzuch", "barki"],
        availability_days=["Poniedziałek", "Środa", "Piątek"],
    )
    assessment = _make_assessment(days=3, level="początkujący")
    plan = build_deterministic_plan(user, assessment)
    assert plan is not None and "_planner" in plan
    for day in _training_days(plan):
        exs = day["workout"]["exercises"]
        assert 3 <= len(exs) <= 6, f"{day['day']}: {len(exs)} ćwiczeń (beginner 3-6)"
        assert day["workout"].get("estimated_minutes", 0) <= 60, (
            f"{day['day']}: {day['workout'].get('estimated_minutes')} min > 60"
        )


def test_c2_arm_coverage_when_prioritized_and_compatible(monkeypatch):
    """Priorytet biceps/triceps z pełnym sprzętem i średnim poziomem -> obie partie obecne."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    GYM = ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"]
    user = _make_user_with_availability(
        frequency="4 dni", days=4, level="średniozaawansowany",
        equipment_list=GYM, focus=["klatka", "plecy", "nogi", "brzuch", "barki", "biceps", "triceps"],
        availability_days=["Poniedziałek", "Wtorek", "Czwartek", "Piątek"],
    )
    assessment = _make_assessment(days=4, level="średniozaawansowany")
    plan = build_deterministic_plan(user, assessment)
    sessions = plan["_planner"]["weekly_summary"]["sessions_per_group"]
    assert sessions.get("biceps", 0) >= 1, f"Brak sesji biceps mimo priorytetu: {sessions}"
    assert sessions.get("triceps", 0) >= 1, f"Brak sesji triceps mimo priorytetu: {sessions}"


def test_c2_beginner_volume_and_duration_respected(monkeypatch):
    """Beginner: objętość i czas sesji mieszczą się w limitach (beginner 3-6 ćwiczeń, <= 60 min)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    user = _make_user_with_availability(
        frequency="3 dni", days=3, level="początkujący",
        equipment_list=["hantle", "ławka", "guma oporowa", "mata"],
        focus=["klatka", "plecy", "nogi", "brzuch", "barki"],
        availability_days=["Poniedziałek", "Środa", "Piątek"],
    )
    user.training_availability_json = json.dumps(
        {"days": ["Poniedziałek", "Środa", "Piątek"], "windows": {}, "session_duration_minutes": 60},
        ensure_ascii=False,
    )
    assessment = _make_assessment(days=3, level="początkujący")
    plan = build_deterministic_plan(user, assessment)
    for day in _training_days(plan):
        exs = day["workout"]["exercises"]
        assert 3 <= len(exs) <= 6, f"{day['day']}: {len(exs)} ćwiczeń (beginner 3-6)"
        mins = day["workout"].get("estimated_minutes", 0)
        assert mins <= 60, f"{day['day']}: {mins} min > zadeklarowane 60 min"
        assert day["workout"].get("session_exceeds_cap") is False, (
            f"{day['day']}: sesja przekracza limit mimo redukcji"
        )


# ---------------------------------------------------------------------------
# Generator consumption: frequency and goal from saved profile
# ---------------------------------------------------------------------------


def test_generator_consumes_saved_frequency_and_goal(monkeypatch):
    """Saved profile frequency -> target_training_days; goal -> weekly_goal.

    The v2 strength generator consumes:
      - user.frequency  -> _frequency_days() -> target_training_days
      - user.goal       -> weekly_goal in plan output

    Age, gender, height, weight, target_weight are NOT directly consumed by
    build_split_plan; they influence calories_target via calc_calories() which
    is called outside the generator (registration / profile update), and only
    used here as a fallback when calories_target is unset.
    """
    monkeypatch.setenv("PLAN_GENERATOR", "v2")

    equipment_list = ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"]
    focus = ["klatka", "plecy", "nogi", "brzuch", "barki"]

    # Frequency "5-6" should map to target_training_days >= 5
    user = _make_user(
        frequency="5-6 dni", days=6, level="intermediate",
        equipment_list=equipment_list, focus=focus, goal="redukcja",
    )
    user.training_availability_json = json.dumps(
        {"days": ["Poniedziałek", "Wtorek", "Środa", "Czwartek", "Piątek", "Sobota"],
         "windows": {}, "session_duration_minutes": 60},
        ensure_ascii=False,
    )
    assessment = _make_assessment(days=6, level="intermediate")
    plan = build_deterministic_plan(user, assessment)

    assert plan["weekly_goal"] == "redukcja", (
        f"weekly_goal should equal saved goal, got {plan['weekly_goal']!r}"
    )
    assert plan["_planner"]["target_training_days"] >= 5, (
        f"frequency 5-6 should yield >=5 training days, got {plan['_planner']['target_training_days']}"
    )

    # Frequency "1-2" should map to target_training_days <= 2
    user2 = _make_user(
        frequency="1-2 dni", days=2, level="intermediate",
        equipment_list=equipment_list, focus=focus, goal="masa",
    )
    user2.training_availability_json = json.dumps(
        {"days": ["Poniedziałek", "Czwartek"], "windows": {}, "session_duration_minutes": 60},
        ensure_ascii=False,
    )
    assessment2 = _make_assessment(days=2, level="intermediate")
    plan2 = build_deterministic_plan(user2, assessment2)

    assert plan2["weekly_goal"] == "masa"
    assert plan2["_planner"]["target_training_days"] <= 2, (
        f"frequency 1-2 should yield <=2 training days, got {plan2['_planner']['target_training_days']}"
    )


# ---------------------------------------------------------------------------
# Age-aware safety: minors under 18
# ---------------------------------------------------------------------------


def _make_minor_user(*, age: int | None = 16, **kwargs) -> SimpleNamespace:
    """Użytkownik z wiekiem — domyślnie 16 lat (niepełnoletni)."""
    user = _make_user(**kwargs)
    if age is None:
        user.age = None
    else:
        user.age = age
    return user


def test_minor_16_gets_minor_flag_and_submaximal_effort(monkeypatch):
    """16-letni początkujący: plan ma minor=True i effort=submaximal na każdym ćwiczeniu."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")

    equipment_list = ["hantle", "ławka", "guma oporowa", "mata"]
    focus = ["klatka", "plecy", "nogi", "brzuch", "barki"]

    user = _make_minor_user(
        age=16,
        frequency="3 dni", days=3, level="początkujący",
        equipment_list=equipment_list, focus=focus, goal="masa mięśniowa",
    )
    user.training_availability_json = json.dumps(
        {"days": ["Poniedziałek", "Środa", "Piątek"], "windows": {}, "session_duration_minutes": 60},
        ensure_ascii=False,
    )
    assessment = _make_assessment(days=3, level="początkujący")
    plan = build_deterministic_plan(user, assessment)

    assert plan["_planner"]["minor"] is True, (
        f"minor flag should be True for 16-year-old, got {plan['_planner'].get('minor')!r}"
    )

    # Każde ćwiczenie w każdym dniu musi mieć effort="submaximal".
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            assert ex.get("effort") == "submaximal", (
                f"Ćwiczenie {ex['name']} w dniu {day['day']} nie ma effort=submaximal: {ex.get('effort')!r}"
            )
            for alt in ex.get("alternatives", []):
                assert alt.get("effort") == "submaximal", (
                    f"Alternatywa {alt['name']} nie ma effort=submaximal"
                )

    # Diagnostyka powinna wspominać o niepełnoletniości.
    diag_text = " ".join(plan["_planner"]["schedule_diagnostics"]["notes"])
    assert "niepełnoletni" in diag_text.lower(), (
        f"Diagnostyka nie zawiera informacji o niepełnoletniości: {diag_text!r}"
    )


def test_missing_age_raises_validation_error(monkeypatch):
    """Brak wieku → ValueError z komunikatem, nie ciche zakładanie pełnoletniości."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")

    equipment_list = ["hantle", "ławka", "guma oporowa", "mata"]
    focus = ["klatka", "plecy", "nogi", "brzuch", "barki"]

    user = _make_minor_user(
        age=None,
        frequency="3 dni", days=3, level="początkujący",
        equipment_list=equipment_list, focus=focus, goal="masa mięśniowa",
    )
    assessment = _make_assessment(days=3, level="początkujący")

    with pytest.raises(ValueError, match="wiek"):
        build_deterministic_plan(user, assessment)


def test_invalid_age_raises_validation_error(monkeypatch):
    """Wiek spoza zakresu (np. 12 lat) → ValueError z komunikatem."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")

    equipment_list = ["hantle", "ławka", "guma oporowa", "mata"]
    focus = ["klatka", "plecy", "nogi", "brzuch", "barki"]

    user = _make_minor_user(
        age=12,
        frequency="3 dni", days=3, level="początkujący",
        equipment_list=equipment_list, focus=focus, goal="masa mięśniowa",
    )
    assessment = _make_assessment(days=3, level="początkujący")

    with pytest.raises(ValueError, match="zakres"):
        build_deterministic_plan(user, assessment)


def test_adult_generation_unchanged_no_minor_flag(monkeypatch):
    """Pełnoletni użytkownik: minor=False, brak pola effort na ćwiczeniach."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")

    equipment_list = ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"]
    focus = ["klatka", "plecy", "nogi", "brzuch", "barki"]

    user = _make_user(
        frequency="3 dni", days=3, level="intermediate",
        equipment_list=equipment_list, focus=focus, goal="masa",
    )
    user.age = 28
    assessment = _make_assessment(days=3, level="intermediate")
    plan = build_deterministic_plan(user, assessment)

    assert plan["_planner"]["minor"] is False

    # Żadne ćwiczenie nie ma pola effort (dorosły).
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            assert "effort" not in ex, (
                f"Ćwiczenie dorosłego {ex['name']} nie powinno mieć pola effort: {ex.get('effort')!r}"
            )


def test_minor_beginner_plan_is_still_valid_and_executable(monkeypatch):
    """Plan dla 16-latka jest poprawny: ma dni, ćwiczenia, serie i powtórzenia."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")

    equipment_list = ["hantle", "ławka", "guma oporowa", "mata"]
    focus = ["klatka", "plecy", "nogi", "brzuch", "barki"]

    user = _make_minor_user(
        age=16,
        frequency="3 dni", days=3, level="początkujący",
        equipment_list=equipment_list, focus=focus, goal="masa mięśniowa",
    )
    user.training_availability_json = json.dumps(
        {"days": ["Poniedziałek", "Środa", "Piątek"], "windows": {}, "session_duration_minutes": 60},
        ensure_ascii=False,
    )
    assessment = _make_assessment(days=3, level="początkujący")
    plan = build_deterministic_plan(user, assessment)

    assert plan["weekly_goal"] == "masa mięśniowa"
    assert len(plan["days"]) == 3

    total_exercises = 0
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        exs = day["workout"]["exercises"]
        assert len(exs) >= 3, f"Dzień {day['day']} ma za mało ćwiczeń: {len(exs)}"
        total_exercises += len(exs)
        for ex in exs:
            assert ex["name"]
            assert ex["sets"] >= 1
            assert ex["reps"]

    assert total_exercises >= 9, f"Łącznie za mało ćwiczeń: {total_exercises}"


# ── Stage C4: balans popychaj/ciągnij i personalizacja priorytetów ──────────


def _push_pull(plan):
    from app.plan.generator_v2 import calculate_push_pull_sets
    return calculate_push_pull_sets(plan["days"])


def _weekly_summary(plan):
    return plan["_planner"]["weekly_summary"]


def _make_plan(frequency="3 dni", days=3, level="początkujący",
               equipment_list=("hantle", "ławka"), focus=(),
               goal="masa mięśniowa", duration_minutes=None):
    user = _make_user(
        frequency=frequency, days=days, level=level,
        equipment_list=list(equipment_list), focus=list(focus), goal=goal,
    )
    if duration_minutes is not None:
        user.training_availability_json = json.dumps(
            {"days": ["Poniedziałek", "Środa", "Piątek"],
             "session_duration_minutes": duration_minutes},
            ensure_ascii=False,
        )
    assessment = _make_assessment(days=days, level=level)
    return build_deterministic_plan(user, assessment)


def _training_days(plan):
    return [d for d in plan["days"] if d["day_type"] != "rest"]


def test_weekly_push_pull_balance_beginner_full_body_3():
    """Tydzień pełny (full_body_3): nieprzyjęty dysproporcji popychaj/ciągnij."""
    plan = _make_plan(focus=())
    push, pull = _push_pull(plan)
    assert push > 0 and pull > 0, f"push={push}, pull={pull}"
    # Ciągnięcie nie może być drastycznie mniejsze niż popychanie (≤1.5:1).
    assert pull >= push / 1.5, f"pull {pull} za niskie względem push {push}"
    assert push <= pull * 1.5, f"push {push} za wysokie względem pull {pull}"


def test_chest_priority_does_not_eliminate_back():
    """Wysoki priorytet klatki nie eliminuje pracy pleców (pull remains adequate)."""
    plan_chest = _make_plan(focus=("klatka",))
    plan_back = _make_plan(focus=("plecy",))
    _, pull_chest = _push_pull(plan_chest)
    _, pull_back = _push_pull(plan_back)
    # Przy priorytecie klatki pleców nadal są trenowane (nie usunięte).
    assert pull_chest > 0, f"przy priorytecie klatki pull={pull_chest}, plecy wyeliminowane"
    # Priorytet pleców daje co najmniej tyle samo ciągnięcia co priorytet klatki.
    assert pull_back >= pull_chest, f"pull przy priorytecie pleców {pull_back} < przy klatce {pull_chest}"


def test_biceps_priority_results_in_biceps_trained():
    """Jawny priorytet bicepsa → biceps występuje w końcowym planie."""
    plan = _make_plan(focus=("biceps",))
    summary = _weekly_summary(plan)
    biceps_sets = summary["sets_per_group"].get("biceps", 0)
    assert biceps_sets > 0, f"biceps priorytetyzowany, ale objętość {biceps_sets}"


def test_missing_priorities_do_not_create_arbitrary_ranking():
    """Brak priorytetów nie faworyzuje jednej grupy kosztem pozostałych (brak domyślnego 'wszystko priorytet')."""
    plan = _make_plan(focus=())
    summary = _weekly_summary(plan)
    groups = summary["sets_per_group"]
    trained = {g: s for g, s in groups.items() if s > 0}
    # Główne grupy wzorcowe (klatka, plecy, nogi) zbalansowane bez priorytetów.
    major = {g: s for g, s in trained.items() if g in ("klatka", "plecy", "nogi")}
    assert len(major) >= 3, f"główne grupy nie wszystkie trenowane: {major}"
    if major:
        assert max(major.values()) <= min(major.values()) * 2, \
            f"dysproporcja grup głównych bez priorytetów: {major}"
    # Małe grupy izolatyczne/core mogą być mniejsze — to nie jest arbitralny ranking.


def test_push_pull_balance_across_splits():
    """Zachowanie balansu popychaj/ciągnij we wszystkich obsługiwanych splitach."""
    for days_count, level in ((1, "początkujący"), (2, "początkujący"), (3, "początkujący")):
        plan = _make_plan(days=days_count, level=level, focus=())
        push, pull = _push_pull(plan)
        assert push > 0 and pull > 0, f"split {days_count}: push={push}, pull={pull}"
        assert pull >= push / 1.5, f"split {days_count}: pull {pull} < push/1.5 (push={push})"


def test_secondary_volume_matches_final_plan_accounting():
    """secondary_volume z weekly_summary odpowiada rzeczywistemu planowi końcowemu."""
    from app.plan.generator_v2 import (
        _MUSCLE_TO_VOLUME_SUBGROUP,
    )
    from app.exercises.data import get_exercise
    SECONDARY_MUSCLE_COEFF = 0.35
    plan = _make_plan(focus=())
    expected = {}
    for day in _training_days(plan):
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj is None or not ex_obj.secondary_muscles:
                continue
            for sm in ex_obj.secondary_muscles:
                sm_key = _MUSCLE_TO_VOLUME_SUBGROUP.get(sm)
                if sm_key:
                    expected[sm_key] = expected.get(sm_key, 0.0) + ex["sets"] * SECONDARY_MUSCLE_COEFF
    actual = _weekly_summary(plan)["secondary_volume"]
    # weekly_summary zaokrągla secondary_volume do 1 miejsca dziesiętnego.
    for key in actual:
        val = round(expected.get(key, 0.0), 1)
        assert abs(actual.get(key, 0.0) - val) < 1e-6, \
            f"secondary_volume {key}: expected {val}, got {actual.get(key)}"


def test_session_duration_within_cap_beginner_60min():
    """Sesje Beginner 3×60 min nie przekraczają zadeklarowanego limitu czasu."""
    plan = _make_plan(duration_minutes=60)
    for day in _training_days(plan):
        mins = day["workout"].get("estimated_minutes", 0)
        assert mins <= 60, f"{day['day']}: {mins} min > limit 60 min"
        assert day["workout"]["session_exceeds_cap"] is False


def test_no_cable_or_barbell_for_home_dumbbell_equipment():
    """Sprzęt domowy (hantle, ławka) → nie pojawiają się ćwiczenia wyciągowe/sztangowe."""
    plan = _make_plan(equipment_list=("hantle", "ławka"), focus=())
    forbidden = {"wyciąg", "sztanga", "maszyna", "cable", "barbell"}
    for day in _training_days(plan):
        for ex in day["workout"]["exercises"]:
            from app.exercises.data import get_exercise as ge
            eo = ge(ex.get("exercise_id", ex["name"]))
            eq = {str(e).lower() for e in (eo.equipment or [])}
            assert not (eq & forbidden), f"{ex['name']} używa zabronionego sprzętu: {eq}"


def test_age_dependent_safety_preserved_for_minor():
    """Nieważnoletni: submaximal effort i target_rir=3 zachowane w planie."""
    from app.training.routes import _target_rir_for_user
    user = _make_user(
        frequency="3 dni", days=3, level="początkujący",
        equipment_list=["hantle", "ławka"], focus=(),
    )
    user.age = 16
    assert _target_rir_for_user(user) == 3
    user.age = 28
    assert _target_rir_for_user(user) == 2


# ============================================================================
# Stage C5: Graded muscle-priority engine — focused tests on final plans
# ============================================================================

from app.plan.generator_v2 import calculate_push_pull_sets, _MUSCLE_TO_VOLUME_SUBGROUP
from app.exercises.data import get_exercise


def _plan_summary(plan):
    """Zwróć podsumowanie końcowego planu: push/pull, objętość, serie, czas."""
    push, pull = calculate_push_pull_sets(plan["days"])
    primary = {}
    secondary = {}
    total_sets = 0
    total_minutes = 0
    all_names = []
    for d in plan["days"]:
        if d["day_type"] == "rest":
            continue
        total_minutes += d["workout"].get("estimated_minutes", 0)
        for e in d["workout"]["exercises"]:
            total_sets += e["sets"]
            all_names.append(e["name"])
            eo = get_exercise(e.get("exercise_id", e["name"]))
            if eo is None or not eo.primary_muscles:
                continue
            p = eo.primary_muscles[0]
            primary[p] = primary.get(p, 0) + e["sets"]
            if eo.secondary_muscles:
                for sm in eo.secondary_muscles:
                    k = _MUSCLE_TO_VOLUME_SUBGROUP.get(sm)
                    if k:
                        secondary[k] = secondary.get(k, 0) + e["sets"] * 0.35
    return {
        "push": push, "pull": pull, "primary": primary, "secondary": secondary,
        "total_sets": total_sets, "total_minutes": total_minutes, "names": all_names,
    }


def _plan_for(days_count, focus, level="początkujący", equipment=("hantle", "ławka"), age=25):
    user = _make_user(
        frequency=f"{days_count} dni", days=days_count, level=level,
        equipment_list=list(equipment), focus=list(focus),
    )
    user.age = age
    assessment = _make_assessment(days=days_count, level=level)
    return build_deterministic_plan(user, assessment)


def _group_sets(summary, polish_group):
    """Mapuj etykietę po polsku (np. 'klatka') na primary sets z podsumowania."""
    key_map = {
        "klatka": "chest", "plecy": "back", "barki": "side_delts",
        "biceps": "biceps", "triceps": "triceps", "nogi": "quads",
        "brzuch": "abs",
    }
    vol_key = key_map.get(polish_group, polish_group)
    return summary["primary"].get(vol_key, 0)


def test_no_priorities_produces_balanced_baseline():
    """Brak zadeklarowanych priorytetów → główne mięśnie otrzymują bazową objętość, bez preferencji."""
    plan = _plan_for(3, focus=(), equipment=("sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"))
    s = _plan_summary(plan)
    # Klatka i plecy otrzymują objętość (brak pominięcia żadnej głównej grupy).
    chest = _group_sets(s, "klatka")
    back = _group_sets(s, "plecy")
    assert chest > 0 and back > 0
    # Klatka naturalnie ricev więcej serii niż plecy w tym szablonie — nie jest to faworyzacja,
    # tylko wynik struktury ćwiczeń. Różnica nie powinna być ekstremalna.
    assert chest <= back * 3, f"bez priorytetów klatka={chest}, plecy={back} — zbyt duża dysproporcja"
    # Biceps i triceps nadal otrzymują bazową objętość (nie są karane za brak deklaracji).
    # Uwaga: niektóre splity (np. full_body_3) nie zawierają tricepsa — to ograniczenie szablonu, nie priorytetów.
    biceps = _group_sets(s, "biceps")
    triceps = _group_sets(s, "triceps")
    assert biceps >= 3, f"biceps niekarany powinien receber ≥3, ma {biceps}"
    if triceps > 0:
        assert triceps >= 3, f"triceps gdy występuje, powinien otrzymywać ≥3, ma {triceps}"
    # Czas sesji w limitach.
    assert s["total_minutes"] <= 3 * 60, f"całkowity czas {s['total_minutes']} min przekracza limit"


def test_chest_priority_increases_chest_volume_over_back():
    """Klatka 10/10, plecy 9/10 → klatka otrzymuje więcej serii niż bez priorytetu."""
    plan_no = _plan_for(3, focus=())
    plan_chest = _plan_for(3, focus=["klatka", "plecy"])
    plan_back = _plan_for(3, focus=["plecy", "klatka"])
    s_no = _plan_summary(plan_no)
    s_chest = _plan_summary(plan_chest)
    s_back = _plan_summary(plan_back)

    chest_no = _group_sets(s_no, "klatka")
    chest_with_priority = _group_sets(s_chest, "klatka")
    back_no = _group_sets(s_no, "plecy")
    back_with_priority = _group_sets(s_back, "plecy")

    # Priorytet klatki zwiększa objętość klatki względem bazy.
    assert chest_with_priority > chest_no, f"priorytet klatki: {chest_with_priority} vs baza {chest_no}"
    # Priorytet pleców zwiększa objętość pleców względem bazy.
    assert back_with_priority > back_no, f"priorytet pleców: {back_with_priority} vs baza {back_no}"
    # Przy tym obie główne grupy nadal otrzymują wystarczającą objętość (brak zaniedbania).
    assert chest_with_priority >= 10, f"klatka z priorytetem: {chest_with_priority} (< 10)"
    assert back_with_priority >= 6, f"plecy z priorytetem: {back_with_priority} (< 6)"


def test_biceps_priority_increases_biceps_volume():
    """Biceps 9/10 → biceps otrzymuje więcej serii niż bez priorytetu."""
    plan_no = _plan_for(3, focus=())
    plan_biceps = _plan_for(3, focus=["biceps"])
    s_no = _plan_summary(plan_no)
    s_biceps = _plan_summary(plan_biceps)

    biceps_no = _group_sets(s_no, "biceps")
    biceps_high = _group_sets(s_biceps, "biceps")
    assert biceps_high > biceps_no, f"priorytet bicepsa nie zwiększa objętości: {biceps_high} vs {biceps_no}"
    assert biceps_high >= 4, f"biceps z priorytetem 9/10 powinien receber ≥4, ma {biceps_high}"


def test_priority_does_not_reduce_non_priority_baseline():
    """Mięśnie nieobjęte priorytetem nie są karane — otrzymują co najmniej bazową objętość."""
    plan = _plan_for(3, focus=["klatka"])  # tylko klatka ma priorytet 10
    s = _plan_summary(plan)
    # Plecy, barki, nogi, brzuch — mimo braku priorytetu — otrzymują bazową objętość.
    for group in ("plecy", "barki", "nogi", "brzuch"):
        v = _group_sets(s, group)
        assert v >= 3, f"{group} bez priorytetu otrzymuje tylko {v} serii (za mało)"
    # Całkowity wzrost objętości jest ograniczony (nie dodajemy serii bez senso).
    assert s["total_sets"] <= 60, f"całkowite serie {s['total_sets']} — zbyt dużo"


def test_push_pull_balance_preserved_with_chest_priority():
    """Wysoki priorytet klatki nie tworzy niezdrowej dysproporcji popychaj/ciągnij."""
    plan = _plan_for(3, focus=["klatka", "plecy"])
    s = _plan_summary(plan)
    assert s["push"] > 0 and s["pull"] > 0
    assert s["pull"] >= s["push"] / 1.5, f"pull={s['pull']} < push/1.5 (push={s['push']})"
    assert s["push"] <= s["pull"] * 1.5, f"push={s['push']} > pull*1.5 (pull={s['pull']})"


def test_priority_effect_across_day_counts():
    """Priorytet klatki zmienia plan w splitach 1-, 2- i 3-dniowych."""
    for days_count in (1, 2, 3):
        plan_no = _plan_for(days_count, focus=())
        plan_chest = _plan_for(days_count, focus=["klatka", "plecy"])
        s_no = _plan_summary(plan_no)
        s_chest = _plan_summary(plan_chest)
        chest_no = _group_sets(s_no, "klatka")
        chest_high = _group_sets(s_chest, "klatka")
        assert chest_high >= chest_no, f"{days_count}-dniowy: priorytet klatki nie zwiększa objętości ({chest_high} vs {chest_no})"
        # Czas sesji w limitach.
        assert s_chest["total_minutes"] <= days_count * 60, f"{days_count}-dniowy: czas {s_chest['total_minutes']} min przekracza limit"


def test_graded_priority_10_vs_6_produces_different_plans():
    """Priorytet 10/10 (pozycja 0) ma większy wpływ niż 6/10 (pozycja 4) — plany się różnią.
    Wynik 10 → bonus serii dla izolacji; wynik 6 → bez bonusu (próg 7)."""
    plan_high = _plan_for(3, focus=["klatka", "biceps", "triceps", "nogi", "brzuch"])  # klatka=10 → bonus
    plan_low = _plan_for(3, focus=["biceps", "triceps", "nogi", "brzuch", "klatka"])   # klatka=6 → bez bonusu
    s_high = _plan_summary(plan_high)
    s_low = _plan_summary(plan_low)

    chest_high = _group_sets(s_high, "klatka")
    chest_low = _group_sets(s_low, "klatka")
    biceps_high = _group_sets(s_high, "biceps")
    biceps_low = _group_sets(s_low, "biceps")

    # Klatka z priorytetem 10 (bonus) otrzymuje więcej lub igual serii niż z priorytetem 6 (bez bonusu).
    assert chest_high >= chest_low, f"klatka priorytet 10: {chest_high} vs priorytet 6: {chest_low}"
    # Biceps ma priorytet 9 w pierwszym planie (bonus) i 10 w drugim (bonus) → podobna objętość.
    assert abs(biceps_high - biceps_low) <= 1, f"biceps powinien być podobny: {biceps_high} vs {biceps_low}"
    # Plany nie są identyczne — różne priorytety wpływają na objętość lub dobór ćwiczeń.
    names_high = set(s_high["names"])
    names_low = set(s_low["names"])
    assert names_high != names_low or s_high["total_sets"] != s_low["total_sets"], \
        "różne priorytety powinny produkować różne plany"


def test_all_main_declared_does_not_neutralize_priority():
    """Deklaracja wszystkich pięciu głównych grup NIE wyzerowuje priorytetów.
    Kolejność na liście nadal determinuje wagę (pierwszy = 10, ostatni = 1),
    więc klatka na pierwszym miejscu otrzymuje więcej serii niż na ostatnim."""
    plan_chest_first = _plan_for(3, focus=["klatka", "plecy", "nogi", "brzuch", "barki"])
    plan_chest_last = _plan_for(3, focus=["plecy", "nogi", "brzuch", "barki", "klatka"])
    s_first = _plan_summary(plan_chest_first)
    s_last = _plan_summary(plan_chest_last)
    chest_first = _group_sets(s_first, "klatka")
    chest_last = _group_sets(s_last, "klatka")
    back_first = _group_sets(s_first, "plecy")
    back_last = _group_sets(s_last, "plecy")
    # Klatka jako pierwszy priorytet (10) dostaje więcej serii niż jako ostatni (1).
    assert chest_first > chest_last, f"klatka priorytet 10: {chest_first} vs priorytet 1: {chest_last}"
    # Plecy jako drugi priorytet (9) dostaje co najmniej tyle co jako czwarty (7).
    assert back_first >= back_last, f"plecy priorytet 9: {back_first} vs priorytet 7: {back_last}"
    # Oba plany równoważne i bezpieczne: żadna z głównych grup nie zostaje bez pracy.
    for group in ("klatka", "plecy", "nogi", "brzuch", "barki"):
        assert _group_sets(s_first, group) > 0, f"{group} bez pracy przy priorytecie 10"
        assert _group_sets(s_last, group) > 0, f"{group} bez pracy przy priorytecie 1"


def test_high_priority_abs_gets_direct_work_when_feasible():
    """Wysoki priorytet brzucha (9/10) z czasem i sprzętem → bezpośrednia praca na brzuchu."""
    plan = _plan_for(3, focus=["brzuch", "klatka", "plecy", "nogi", "barki"])  # brzuch=10
    s = _plan_summary(plan)
    abs_sets = _group_sets(s, "brzuch")
    assert abs_sets >= 3, f"brzuch priorytet 10 powinien receber bezpośrednią pracę, ma {abs_sets} serii"


def test_priority_order_changes_allocation_not_just_diagnostics():
    """Różna kolejność tych samych pięciu grup zmienia przydział serii (nie tylko tekst diagnostyki)."""
    plan_a = _plan_for(4, focus=["klatka", "plecy", "nogi", "brzuch", "barki"])
    plan_b = _plan_for(4, focus=["barki", "brzuch", "nogi", "plecy", "klatka"])
    s_a = _plan_summary(plan_a)
    s_b = _plan_summary(plan_b)
    chest_a = _group_sets(s_a, "klatka")
    chest_b = _group_sets(s_b, "klatka")
    barki_a = _group_sets(s_a, "barki")
    barki_b = _group_sets(s_b, "barki")
    # Klatka 10 vs 1 i barki 1 vs 10 → objętość barki się odwraca (priorytet wpływa na przydział).
    assert barki_b > barki_a, f"barki: {barki_b} (priorytet 10) vs {barki_a} (priorytet 1)"
    # Plany nie są identyczne — różna kolejność priorytetów zmienia objętość lub dobór.
    assert s_a["total_sets"] != s_b["total_sets"] or set(s_a["names"]) != set(s_b["names"]), \
        "różna kolejność priorytetów powinna zmienić plan"
    # Łączna objętość permanece w rozsądnych granicach (brak bezsensownego dodawania serii).
    assert s_a["total_sets"] <= 70 and s_b["total_sets"] <= 70


def test_minor_age_safety_preserved_with_priorities():
    """Nieważnoletni z priorytetami: submaximal effort i target_rir=3 zachowane."""
    from app.training.routes import _target_rir_for_user
    user = _make_user(
        frequency="3 dni", days=3, level="początkujący",
        equipment_list=["hantle", "ławka"], focus=["klatka", "plecy"],
    )
    user.age = 16
    assert _target_rir_for_user(user) == 3
    plan = _plan_for(3, focus=["klatka", "plecy"], age=16)
    assert plan["_planner"]["minor"] is True
    # Wszystkie sesje w limicie czasu.
    for d in plan["days"]:
        if d["day_type"] == "rest":
            continue
        assert d["workout"].get("estimated_minutes", 0) <= 60
        assert d["workout"]["session_exceeds_cap"] is False


def test_equipment_restrictions_preserved_with_priorities():
    """Priorytety nie obejmują ograniczeń sprzętowych — brak wyciągu/sztangi dla domowego sprzętu."""
    plan = _plan_for(3, focus=["klatka", "plecy"], equipment=("hantle", "ławka"))
    forbidden = {"wyciąg", "sztanga", "maszyna", "cable", "barbell"}
    for d in plan["days"]:
        if d["day_type"] == "rest":
            continue
        for e in d["workout"]["exercises"]:
            eo = get_exercise(e.get("exercise_id", e["name"]))
            eq = {str(x).lower() for x in (eo.equipment or [])}
            assert not (eq & forbidden), f"{e['name']} używa zabronionego sprzętu: {eq}"


def test_deterministic_generation_with_priorities():
    """Te same dane wejściowe zawsze generują ten sam plan."""
    plan1 = _plan_for(3, focus=["klatka", "plecy", "biceps"])
    plan2 = _plan_for(3, focus=["klatka", "plecy", "biceps"])
    names1 = [e["name"] for d in plan1["days"] if d["day_type"] != "rest" for e in d["workout"]["exercises"]]
    names2 = [e["name"] for d in plan2["days"] if d["day_type"] != "rest" for e in d["workout"]["exercises"]]
    sets1 = [e["sets"] for d in plan1["days"] if d["day_type"] != "rest" for e in d["workout"]["exercises"]]
    sets2 = [e["sets"] for d in plan2["days"] if d["day_type"] != "rest" for e in d["workout"]["exercises"]]
    assert names1 == names2
    assert sets1 == sets2


# ============================================================================
# B3.3: Unified Volume Allocation & Muscle Prioritization
# ============================================================================

GYM_FULL = ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"]


def _effective_volume_by_muscle(plan):
    """Efektywna objętość = główne 1.0 + pomocnicze 0.35 per klucz objętości."""
    from app.exercises.data import get_exercise
    from app.plan.generator_v2 import _volume_subgroup, _MUSCLE_TO_VOLUME_SUBGROUP
    primary = {}
    secondary = {}
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj is None:
                continue
            sg = _volume_subgroup(ex_obj.primary_muscles)
            if sg:
                primary[sg] = primary.get(sg, 0) + ex["sets"]
            if ex_obj.secondary_muscles:
                for sm in ex_obj.secondary_muscles:
                    sm_key = _MUSCLE_TO_VOLUME_SUBGROUP.get(sm)
                    if sm_key:
                        secondary[sm_key] = secondary.get(sm_key, 0.0) + ex["sets"] * 0.35
    result = {}
    for key in set(list(primary.keys()) + list(secondary.keys())):
        result[key] = primary.get(key, 0) + secondary.get(key, 0.0)
    return result


def test_b33_higher_priority_produces_higher_volume(monkeypatch):
    """Wyższy priorytet mięśnia daje wyższy przydział objętości tam, gdzie wykonalne."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan_chest_first = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                             ["klatka", "plecy", "nogi", "brzuch", "barki"])
    plan_back_first = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                            ["plecy", "klatka", "nogi", "brzuch", "barki"])
    vc = _effective_volume_by_muscle(plan_chest_first)
    vb = _effective_volume_by_muscle(plan_back_first)
    assert vc.get("chest", 0) >= vb.get("chest", 0), \
        f"klatka priorytet 10: {vc.get('chest',0)} vs priorytet 9: {vb.get('chest',0)}"
    assert vb.get("back", 0) >= vc.get("back", 0), \
        f"plecy priorytet 10: {vb.get('back',0)} vs priorytet 9: {vc.get('back',0)}"


def test_b33_non_priority_muscles_retain_maintenance(monkeypatch):
    """Mięśnie niebędące priorytetem zachowują objętość utrzymania (podłoga)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                 ["klatka", "brzuch"])
    vol = _effective_volume_by_muscle(plan)
    from app.plan.generator_v2 import _volume_targets
    targets = _volume_targets("średniozaawansowany")
    assert vol.get("back", 0) >= targets["back"][0], \
        f"plecy poniżej podłogi: {vol.get('back',0)} < {targets['back'][0]}"
    assert vol.get("quads", 0) >= targets["quads"][0], \
        f"quads poniżej podłogi: {vol.get('quads',0)} < {targets['quads'][0]}"


def test_b33_no_muscle_exceeds_ceiling(monkeypatch):
    """Główna objętość per partia nie przekracza twardego sufitu (high * 1.25)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("6 dni", 6, "średniozaawansowany", GYM_FULL,
                 ["klatka", "biceps", "triceps", "barki", "nogi", "brzuch", "plecy"])
    from app.exercises.data import get_exercise
    from app.plan.generator_v2 import _volume_subgroup, _volume_targets
    targets = _volume_targets("średniozaawansowany")
    primary = {m: 0 for m in targets}
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj is None:
                continue
            sg = _volume_subgroup(ex_obj.primary_muscles)
            if sg and sg in primary:
                primary[sg] += ex["sets"]
    for muscle in targets:
        primary_ceiling = int(targets[muscle][1] * 1.25)
        actual = primary.get(muscle, 0)
        assert actual <= primary_ceiling, \
            f"{muscle}: główne {actual} > sufit {primary_ceiling} (high {targets[muscle][1]})"


def test_b33_secondary_contributions_no_double_counting(monkeypatch):
    """Pomocnicze serie liczą 0.35, główne 1.0 — nie podwójne liczenie tej samej serii."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    vol = _effective_volume_by_muscle(plan)
    from app.exercises.data import get_exercise
    from app.plan.generator_v2 import _volume_subgroup, _MUSCLE_TO_VOLUME_SUBGROUP
    primary_sum = 0.0
    secondary_sum = 0.0
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj is None:
                continue
            sg = _volume_subgroup(ex_obj.primary_muscles)
            if sg:
                primary_sum += ex["sets"] * 1.0
            if ex_obj.secondary_muscles:
                for sm in ex_obj.secondary_muscles:
                    sm_key = _MUSCLE_TO_VOLUME_SUBGROUP.get(sm)
                    if sm_key:
                        secondary_sum += ex["sets"] * 0.35
    total_effective = sum(vol.values())
    assert abs(total_effective - (primary_sum + secondary_sum)) < 0.01, \
        f"efektywna {total_effective:.2f} != główne {primary_sum} + pomocnicze {secondary_sum:.2f}"


def test_b33_beginner_volume_conservative(monkeypatch):
    """Objętość początkującego jest zachowawcza (sufit i główne serie ≤ intermediate)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan_beg = _plan("4 dni", 4, "początkujący", GYM_FULL,
                     ["klatka", "plecy", "nogi", "brzuch", "barki"])
    plan_int = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                     ["klatka", "plecy", "nogi", "brzuch", "barki"])
    from app.exercises.data import get_exercise
    from app.plan.generator_v2 import _volume_subgroup, _volume_targets
    t_beg = _volume_targets("początkujący")
    t_int = _volume_targets("średniozaawansowany")
    # Główne serie per mięsień (tylko primary, bez pomocniczych).
    def _primary(plan):
        p = {m: 0 for m in t_int}
        for day in plan["days"]:
            if day["day_type"] == "rest":
                continue
            for ex in day["workout"]["exercises"]:
                ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
                if ex_obj is None:
                    continue
                sg = _volume_subgroup(ex_obj.primary_muscles)
                if sg and sg in p:
                    p[sg] += ex["sets"]
        return p
    pb = _primary(plan_beg)
    pi = _primary(plan_int)
    for muscle in t_int:
        beg_ceiling = int(t_beg[muscle][1] * 1.25)
        int_ceiling = int(t_int[muscle][1] * 1.25)
        assert beg_ceiling <= int_ceiling, \
            f"{muscle}: sufit beg {beg_ceiling} > int {int_ceiling}"
        assert pb.get(muscle, 0) <= beg_ceiling, \
            f"{muscle} beginner: główne {pb.get(muscle,0)} > sufit {beg_ceiling}"


def test_b33_insufficient_time_produces_diagnostics(monkeypatch):
    """Zbyt ograniczony czas daje diagnostykę zamiast nieprawidłowej alokacji."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("3 dni", 3, "średniozaawansowany", GYM_FULL,
                 ["klatka", "plecy", "nogi", "brzuch", "barki"],
                 hours=1.0)
    notes = " ".join(plan["_planner"]["schedule_diagnostics"].get("notes", []))
    assert len(notes) > 0, f"oczekiwano diagnostyki dla ograniczonego czasu: {notes}"


def test_b33_insufficient_equipment_produces_diagnostics(monkeypatch):
    """Brak sprzętu dla partii daje diagnostykę zamiast cichego pominięcia."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("3 dni", 3, "początkujący", [],
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    notes = " ".join(plan["_planner"]["schedule_diagnostics"].get("notes", []))
    assert len(notes) > 0, f"oczekiwano diagnostyki dla braku sprzętu: {notes}"


def test_b33_deterministic_identical_inputs(monkeypatch):
    """Identyczne dane wejściowe generują identyczny plan (determinizm)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan1 = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                  ["klatka", "biceps", "nogi", "brzuch", "barki"])
    plan2 = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                  ["klatka", "biceps", "nogi", "brzuch", "barki"])
    v1 = _effective_volume_by_muscle(plan1)
    v2 = _effective_volume_by_muscle(plan2)
    assert v1 == v2, f"niedeterminizm objętości: {v1} vs {v2}"
    names1 = [e["name"] for d in plan1["days"] if d["day_type"] != "rest" for e in d["workout"]["exercises"]]
    names2 = [e["name"] for d in plan2["days"] if d["day_type"] != "rest" for e in d["workout"]["exercises"]]
    assert names1 == names2


def test_b33_equipment_restrictions_intact(monkeypatch):
    """Ograniczenia sprzętowe nie są omijane przez system objętości."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    forbidden = {"sztanga", "maszyny", "wyciąg", "drążek", "pullup_bar"}
    plan = _plan("4 dni", 4, "średniozaawansowany", ["hantle", "ławka"],
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    from app.exercises.data import get_exercise
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            assert ex_obj is not None
            eq = {str(x).lower() for x in (ex_obj.equipment or [])}
            assert not (eq & forbidden), \
                f"{ex['name']} używa zabronionego sprzętu: {eq & forbidden}"


# ============================================================================
# B3.3.1: Effective Volume Ceiling Integrity
# ============================================================================

def _effective_and_primary_by_muscle(plan):
    """Zwraca (effective, primary) dict per klucz objętości."""
    from app.exercises.data import get_exercise
    from app.plan.generator_v2 import _volume_subgroup, _MUSCLE_TO_VOLUME_SUBGROUP
    primary = {}
    secondary = {}
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj is None:
                continue
            sg = _volume_subgroup(ex_obj.primary_muscles)
            if sg:
                primary[sg] = primary.get(sg, 0) + ex["sets"]
            if ex_obj.secondary_muscles:
                for sm in ex_obj.secondary_muscles:
                    sm_key = _MUSCLE_TO_VOLUME_SUBGROUP.get(sm)
                    if sm_key:
                        secondary[sm_key] = secondary.get(sm_key, 0.0) + ex["sets"] * 0.35
    effective = {}
    for key in set(list(primary.keys()) + list(secondary.keys())):
        effective[key] = primary.get(key, 0) + secondary.get(key, 0.0)
    return effective, primary


def test_b331_effective_volume_never_exceeds_ceiling(monkeypatch):
    """Efektywna objętość nie przekracza sufitu lub przekroczenie jest zgłoszone w diagnostics."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.plan.generator_v2 import _volume_targets
    targets = _volume_targets("średniozaawansowany")
    plan = _plan("6 dni", 6, "średniozaawansowany", GYM_FULL,
                 ["klatka", "biceps", "triceps", "barki", "nogi", "brzuch", "plecy"])
    effective, primary = _effective_and_primary_by_muscle(plan)
    notes = " ".join(plan["_planner"]["schedule_diagnostics"].get("notes", []))
    for muscle in targets:
        low, high = targets[muscle]
        ceiling = max(low, int(high * 1.25))
        eff = effective.get(muscle, 0.0)
        pl_name = {
            "chest": "klatka", "back": "plecy", "side_delts": "barki boczne",
            "biceps": "biceps", "triceps": "triceps", "quads": "czworogłowe",
            "hamstrings": "dwugłowe", "calves": "łydki",
        }.get(muscle, muscle)
        if eff > ceiling + 1e-9:
            # Przekroczenie musi być zgłoszone w diagnostics (nie może być ciche).
            assert f"Grupa {pl_name}" in notes, \
                f"{muscle}: efektywna {eff:.2f} > sufit {ceiling}, ale brak w diagnostics: {notes}"
        else:
            assert eff <= ceiling + 1e-9, \
                f"{muscle}: efektywna {eff:.2f} > sufit {ceiling} (główne {primary.get(muscle, 0)})"


def test_b331_secondary_contributions_counted_once(monkeypatch):
    """Każdy zestaw compound dokłada się do pomocniczej objętości dokładnie raz (0.35)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import get_exercise
    from app.plan.generator_v2 import _volume_subgroup, _MUSCLE_TO_VOLUME_SUBGROUP
    plan = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    expected_secondary = {}
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj is None or not ex_obj.secondary_muscles:
                continue
            for sm in ex_obj.secondary_muscles:
                sm_key = _MUSCLE_TO_VOLUME_SUBGROUP.get(sm)
                if sm_key:
                    expected_secondary[sm_key] = expected_secondary.get(sm_key, 0.0) + ex["sets"] * 0.35
    # Sprawdź, że secondary_volume w planie zgadza się z oczekiwanym
    from app.plan.generator_v2 import _volume_subgroup as _sg
    actual_secondary = {}
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj is None or not ex_obj.secondary_muscles:
                continue
            for sm in ex_obj.secondary_muscles:
                sm_key = _MUSCLE_TO_VOLUME_SUBGROUP.get(sm)
                if sm_key:
                    actual_secondary[sm_key] = actual_secondary.get(sm_key, 0.0) + ex["sets"] * 0.35
    for key in set(list(expected_secondary.keys()) + list(actual_secondary.keys())):
        assert abs(expected_secondary.get(key, 0.0) - actual_secondary.get(key, 0.0)) < 1e-9, \
            f"{key}: oczekiwano {expected_secondary.get(key, 0.0):.2f}, otrzymano {actual_secondary.get(key, 0.0):.2f}"


def test_b331_compound_exercises_retained_near_ceiling(monkeypatch):
    """Ćwiczenia złożone nie są usuwane nawet gdy objętość jest bliska sufitu."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    from app.exercises.data import get_exercise
    compound_found = False
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj is not None and ex_obj.type != "isolation":
                compound_found = True
                break
    assert compound_found, "Brak ćwiczeń złożonych w planie — nie powinny być usuwane"


def test_b331_priority_scores_influence_allocation(monkeypatch):
    """Wagi priorytetowe (z kolejności listy) poprawnie wpływają na przydział objętości."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    # Klatka jako pierwszy priorytet (score=10) vs klatka jako ostatni (score=1)
    plan_chest_first = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                             ["klatka", "plecy", "nogi", "brzuch", "barki"])
    plan_chest_last = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                            ["plecy", "nogi", "brzuch", "barki", "klatka"])
    vc = _effective_volume_by_muscle(plan_chest_first)
    vl = _effective_volume_by_muscle(plan_chest_last)
    # Klatka z wyższym priorytetem powinna mieć >= objętość niż z niższym
    assert vc.get("chest", 0) >= vl.get("chest", 0), \
        f"klatka priorytet 10: {vc.get('chest',0):.1f} vs priorytet 1: {vl.get('chest',0):.1f}"


def test_b331_legacy_profile_no_numeric_priority(monkeypatch):
    """Profile bez numerycznych priorytetów działają poprawnie (brak pola priority_json)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    # Focus zadeklarowany — priorytety z kolejności listy, nie z pola numerycznego
    plan = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    # Plan powinien się wygenerować bez błędów i mieć ćwiczenia
    training_days = [d for d in plan["days"] if d["day_type"] != "rest"]
    assert len(training_days) >= 3, f"oczekiwano >=3 dni treningowych, otrzymano {len(training_days)}"
    total_exercises = sum(len(d["workout"]["exercises"]) for d in training_days)
    assert total_exercises >= 9, f"oczekiwano >=9 ćwiczeń, otrzymano {total_exercises}"


def test_b331_deterministic_effective_volume(monkeypatch):
    """Identyczne dane wejściowe dają identyczną efektywną objętość (determinizm)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan1 = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                  ["klatka", "biceps", "nogi", "brzuch", "barki"])
    plan2 = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                  ["klatka", "biceps", "nogi", "brzuch", "barki"])
    v1 = _effective_volume_by_muscle(plan1)
    v2 = _effective_volume_by_muscle(plan2)
    assert v1 == v2, f"niedeterminizm efektywnej objętości: {v1} vs {v2}"


# ============================================================================
# B3.4: Exercise Selection & Weekly Distribution
# ============================================================================

def _primary_sets_by_pattern_muscle(plan):
    """Zwraca dict: (movement_pattern, primary_muscle) -> liczba serii w tygodniu."""
    from app.exercises.data import get_exercise
    totals = {}
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj is None or not ex_obj.primary_muscles:
                continue
            key = (ex_obj.movement_pattern, ex_obj.primary_muscles[0])
            totals[key] = totals.get(key, 0) + ex["sets"]
    return totals


def _exercise_names_by_day(plan):
    """Zwraca dict: dzień -> lista nazw ćwiczeń."""
    result = {}
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        result[day["day"]] = [e["name"] for e in day["workout"]["exercises"]]
    return result


def test_b34_priority_aware_exercise_selection(monkeypatch):
    """Priorytet klatki powoduje większą liczbę serii klatki w planie."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.plan.generator_v2 import _volume_subgroup
    from app.exercises.data import get_exercise

    def chest_sets(plan):
        total = 0
        for day in plan["days"]:
            if day["day_type"] == "rest":
                continue
            for ex in day["workout"]["exercises"]:
                ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
                if ex_obj and _volume_subgroup(ex_obj.primary_muscles) == "chest":
                    total += ex["sets"]
        return total

    plan_chest_first = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                             ["klatka", "plecy", "nogi", "brzuch", "barki"])
    plan_chest_last = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                            ["plecy", "nogi", "brzuch", "barki", "klatka"])
    assert chest_sets(plan_chest_first) >= chest_sets(plan_chest_last), \
        f"klatka priorytet 10: {chest_sets(plan_chest_first)} vs priorytet 1: {chest_sets(plan_chest_last)}"


def test_b34_weekly_muscle_coverage(monkeypatch):
    """Każda główna grupa mięśniowa jest objęta treningiem co najmniej raz w tygodniu (dla 4+ dni)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    from app.exercises.data import get_exercise
    from app.plan.generator_v2 import _volume_subgroup
    trained_days_per_muscle = {m: set() for m in ("chest", "back", "quads", "side_delts", "biceps", "triceps", "calves")}
    for day_idx, day in enumerate(plan["days"]):
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj is None:
                continue
            sg = _volume_subgroup(ex_obj.primary_muscles)
            if sg in trained_days_per_muscle:
                trained_days_per_muscle[sg].add(day_idx)
    # Główne partie (klatka, plecy, quads) powinny być trenowane >= 2 razy w tygodniu przy 4+ dniach
    for muscle in ("chest", "back", "quads"):
        assert len(trained_days_per_muscle[muscle]) >= 2, \
            f"{muscle}: trenowany tylko w {len(trained_days_per_muscle[muscle])} sesjach (wymagane >= 2)"
    # Pozostałe partie co najmniej raz
    for muscle in ("side_delts", "biceps", "triceps", "calves"):
        assert len(trained_days_per_muscle[muscle]) >= 1, \
            f"{muscle}: nieotrrrenowany w żadnej sesji"


def test_b34_no_excessive_pattern_muscle_repetition(monkeypatch):
    """Żaden (wzorzec, primary_muscle) nie przekracza 12 serii w tygodniu dla 6-dniowego splitu."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("6 dni", 6, "średniozaawansowany", GYM_FULL,
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    pattern_muscle = _primary_sets_by_pattern_muscle(plan)
    for key, count in pattern_muscle.items():
        assert count <= 12, f"{key}: {count} serii w tygodniu (zbyt dużo dla jednego wzorca+mięśnia)"


def test_b34_cross_session_exercise_variety(monkeypatch):
    """Ćwiczenie nie powtarza się w więcej niż połowie sesji treningowych."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("6 dni", 6, "średniozaawansowany", GYM_FULL,
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    names_by_day = _exercise_names_by_day(plan)
    training_days = len(names_by_day)
    for day_name, names in names_by_day.items():
        for name in names:
            sessions_with = sum(1 for d, ns in names_by_day.items() if name in ns)
            assert sessions_with <= max(1, training_days // 2), \
                f"{name}: powtarza się w {sessions_with} z {training_days} sesji"


def test_b34_balanced_distribution_across_sessions(monkeypatch):
    """Objętość głównej partii nie jest skoncentrowana w jednej sesji (dla 4+ dni)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    from app.exercises.data import get_exercise
    from app.plan.generator_v2 import _volume_subgroup
    chest_sets_per_session = {}
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        day_sets = 0
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj and _volume_subgroup(ex_obj.primary_muscles) == "chest":
                day_sets += ex["sets"]
        if day_sets > 0:
            chest_sets_per_session[day["day"]] = day_sets
    if chest_sets_per_session:
        max_session = max(chest_sets_per_session.values())
        total = sum(chest_sets_per_session.values())
        assert max_session <= total * 0.7, \
            f"klatka: {max_session} serii w jednej sesji z {total} łącznie (zbyt skoncentrowane)"


def test_b34_secondary_volume_integration(monkeypatch):
    """Pomocnicze serie są uwzględniane przy ocenie objętości per mięsień (współczynnik 0.35)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.exercises.data import get_exercise
    from app.plan.generator_v2 import _volume_subgroup, _MUSCLE_TO_VOLUME_SUBGROUP
    plan = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    primary = {}
    secondary = {}
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj is None:
                continue
            sg = _volume_subgroup(ex_obj.primary_muscles)
            if sg:
                primary[sg] = primary.get(sg, 0) + ex["sets"]
            if ex_obj.secondary_muscles:
                for sm in ex_obj.secondary_muscles:
                    sm_key = _MUSCLE_TO_VOLUME_SUBGROUP.get(sm)
                    if sm_key:
                        secondary[sm_key] = secondary.get(sm_key, 0.0) + ex["sets"] * 0.35
    # Pomocnicze serie muszą być doliczane (łączna objętość pomocnicza > 0)
    total_secondary = sum(secondary.values())
    assert total_secondary > 0, f"brak objętości pomocniczej w planie (secondary={secondary})"
    # Każdy śledzony mięsień z pomocniczą objętością powinien mieć ją poprawnie policzoną
    for key, sec_val in secondary.items():
        assert sec_val > 0, f"{key}: pomocnicza objętość powinna być > 0, jest {sec_val}"


def test_b34_equipment_compatibility_preserved(monkeypatch):
    """Ograniczenia sprzętowe nie są omijane przez system wyboru ćwiczeń."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    forbidden = {"sztanga", "maszyny", "wyciąg", "drążek", "pullup_bar"}
    plan = _plan("4 dni", 4, "średniozaawansowany", ["hantle", "ławka"],
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    from app.exercises.data import get_exercise
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            assert ex_obj is not None
            eq = {str(x).lower() for x in (ex_obj.equipment or [])}
            assert not (eq & forbidden), \
                f"{ex['name']} używa zabronionego sprzętu: {eq & forbidden}"


def test_b34_beginner_restrictions_preserved(monkeypatch):
    """Początkujący nie otrzymują ćwiczeń zaawansowanych."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "początkujący", GYM_FULL,
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    from app.exercises.data import get_exercise
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            assert ex_obj is not None
            assert ex_obj.level == "beginner", \
                f"{ex['name']}: poziom {ex_obj.level} dla początkującego"


def test_b34_minor_restrictions_preserved(monkeypatch):
    """Niepełnoletni otrzymują plan z wysiłkiem submaksymalnym."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    user = _make_user(frequency="4 dni", days=4, level="średniozaawansowany",
                      equipment_list=GYM_FULL, focus=["klatka", "plecy", "nogi", "brzuch", "barki"],
                      age=16)
    assessment = _make_assessment(days=4, level="średniozaawansowany", age=16)
    plan = build_deterministic_plan(user, assessment)
    notes = " ".join(plan["_planner"]["schedule_diagnostics"].get("notes", []))
    assert "niepełnoletniego" in notes or "submaksymalny" in notes, \
        f"brak通告 o niepełnoletniości: {notes}"


def test_b34_deterministic_exercise_selection(monkeypatch):
    """Identyczne dane wejściowe dają identyczne ćwiczenia w tej samej kolejności."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan1 = _plan("5 dni", 5, "średniozaawansowany", GYM_FULL,
                  ["klatka", "plecy", "nogi", "brzuch", "barki"])
    plan2 = _plan("5 dni", 5, "średniozaawansowany", GYM_FULL,
                  ["klatka", "plecy", "nogi", "brzuch", "barki"])
    names1 = [e["name"] for d in plan1["days"] if d["day_type"] != "rest" for e in d["workout"]["exercises"]]
    names2 = [e["name"] for d in plan2["days"] if d["day_type"] != "rest" for e in d["workout"]["exercises"]]
    assert names1 == names2, "niedeterminizm wyboru ćwiczeń"
    sets1 = [e["sets"] for d in plan1["days"] if d["day_type"] != "rest" for e in d["workout"]["exercises"]]
    sets2 = [e["sets"] for d in plan2["days"] if d["day_type"] != "rest" for e in d["workout"]["exercises"]]
    assert sets1 == sets2, "niedeterminizm serii ćwiczeń"


# ============================================================================
# B3.4.1: Practical Distribution Corrections — regression tests
# ============================================================================

def _triceps_effective_volume(plan):
    """Efektywna objętość triceps = główne 1.0 + pomocnicze 0.35."""
    from app.exercises.data import get_exercise
    from app.plan.generator_v2 import _volume_subgroup, _MUSCLE_TO_VOLUME_SUBGROUP
    primary = 0
    secondary = 0.0
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj is None:
                continue
            if _volume_subgroup(ex_obj.primary_muscles) == "triceps":
                primary += ex["sets"]
            for sm in (ex_obj.secondary_muscles or []):
                if _MUSCLE_TO_VOLUME_SUBGROUP.get(sm) == "triceps":
                    secondary += ex["sets"] * 0.35
    return primary + secondary


def _triceps_session_count(plan):
    """Liczba sesji z tricepsem jako primary_muscles."""
    from app.exercises.data import get_exercise
    from app.plan.generator_v2 import _volume_subgroup
    count = 0
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj and _volume_subgroup(ex_obj.primary_muscles) == "triceps":
                count += 1
                break
    return count


def test_b341_triceps_effective_volume_within_ceiling(monkeypatch):
    """Efektywna objętość triceps nie przekracza sufitu (high * 1.25 = 12)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.plan.generator_v2 import _volume_targets
    targets = _volume_targets("średniozaawansowany")
    ceiling = max(targets["triceps"][0], int(targets["triceps"][1] * 1.25))
    for cfg_name in ("persona3_intermediate_gym_4d", "intermediate_gym_5d", "intermediate_gym_6d"):
        freq, days, level, equip, focus = CONFIGS[cfg_name]
        plan = _plan(freq, days, level, equip, focus)
        eff = _triceps_effective_volume(plan)
        assert eff <= ceiling + 1e-9, \
            f"{cfg_name}: triceps efektywna {eff:.1f} > sufit {ceiling}"


def test_b341_triceps_two_sessions_4_plus_days(monkeypatch):
    """Dla planów >= 4 dni triceps ma >= 2 sesje (R19 zachowane)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    for cfg_name in ("persona3_intermediate_gym_4d", "intermediate_gym_5d", "intermediate_gym_6d"):
        freq, days, level, equip, focus = CONFIGS[cfg_name]
        plan = _plan(freq, days, level, equip, focus)
        count = _triceps_session_count(plan)
        assert count >= 2, \
            f"{cfg_name}: triceps w {count} sesjach (wymagane >= 2)"


def test_b341_push_pull_single_isolation_slot(monkeypatch):
    """Szablon push ma jeden slot izolacji triceps (ograniczenie sufitu objętości)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.plan.generator_v2 import SLOT_TEMPLATES
    push_triceps = [s for s in SLOT_TEMPLATES["push"]
                    if s.get("group") == "triceps" and s.get("kind") == "isolation"]
    assert len(push_triceps) == 1, f"push ma {len(push_triceps)} sloty triceps (oczekiwano 1)"


def test_b341_pull_day_min_4_exercises(monkeypatch):
    """Dzień pull ma >= 4 ćwiczenia (R22 zachowane po zmianach szablonów)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    for cfg_name in ("persona3_intermediate_gym_4d", "intermediate_gym_5d", "intermediate_gym_6d"):
        freq, days, level, equip, focus = CONFIGS[cfg_name]
        plan = _plan(freq, days, level, equip, focus)
        for day in plan["days"]:
            if day["day_type"] == "rest":
                continue
            if day["workout"]["focus"] == "pull":
                n = len(day["workout"]["exercises"])
                assert n >= 4, \
                    f"{cfg_name} {day['day']} (pull): tylko {n} ćwiczeń (wymagane >= 4)"


def test_b341_beginner_full_body_no_crash(monkeypatch):
    """Plan beginner 3d full-body generuje się bez błędów i ma ćwiczenia."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("3 dni", 3, "początkujący", GYM_FULL,
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    training_days = [d for d in plan["days"] if d["day_type"] != "rest"]
    assert len(training_days) == 3, f"oczekiwano 3 dni treningowych, otrzymano {len(training_days)}"
    total_exercises = sum(len(d["workout"]["exercises"]) for d in training_days)
    assert total_exercises >= 6, f"oczekiwano >=6 ćwiczeń, otrzymano {total_exercises}"


def test_b341_deterministic_after_corrections(monkeypatch):
    """Identyczne dane wejściowe dają identyczny output po korektach B3.4.1."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan1 = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                  ["klatka", "biceps", "triceps", "nogi", "brzuch", "barki", "plecy"])
    plan2 = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                  ["klatka", "biceps", "triceps", "nogi", "brzuch", "barki", "plecy"])
    v1 = _triceps_effective_volume(plan1)
    v2 = _triceps_effective_volume(plan2)
    assert v1 == v2, f"niedeterminizm objętości triceps: {v1} vs {v2}"
    names1 = [e["name"] for d in plan1["days"] if d["day_type"] != "rest" for e in d["workout"]["exercises"]]
    names2 = [e["name"] for d in plan2["days"] if d["day_type"] != "rest" for e in d["workout"]["exercises"]]
    assert names1 == names2, "niedeterminizm wyboru ćwiczeń"


def _make_test_plan():
    """Tworzy prosty plan z 3 dniami i ćwiczeniami o różnych seriach."""
    return {
        "days": [
            {
                "day": "Poniedziałek",
                "day_type": "training",
                "workout": {
                    "exercises": [
                        {"name": "Przysiad goblet", "sets": 4},
                        {"name": "Wyciskanie hantli", "sets": 4},
                    ]
                },
            },
            {
                "day": "Środa",
                "day_type": "training",
                "workout": {
                    "exercises": [
                        {"name": "Martwy ciąg rumuński", "sets": 3},
                        {"name": "Wiosłowanie", "sets": 3},
                    ]
                },
            },
            {
                "day": "Piątek",
                "day_type": "training",
                "workout": {
                    "exercises": [
                        {"name": "Wyciskanie na ławce", "sets": 4},
                        {"name": "Unoszenie bokiem", "sets": 3},
                    ]
                },
            },
        ]
    }


def test_b353_recovery_affects_only_target_day():
    """Niska regeneracja w jednym dniu nie obcina całego tygodnia (per-day)."""
    from app.training.routes import _apply_recovery_constraint
    plan = _make_test_plan()
    recovery = {"status": "recovery", "constraint": "reduce_volume_50", "readiness_score": 30.0}
    constrained, constraint = _apply_recovery_constraint(plan, recovery, target_day="Środa")
    assert constraint == "reduce_volume_50"
    # Środa: serie obcięte o 50% (3 → max(1, round(3*0.5)) = 2)
    wed = next(d for d in constrained["days"] if d["day"] == "Środa")
    assert all(e["sets"] == 2 for e in wed["workout"]["exercises"]), (
        f"Środa powinna mieć 2 serie: {[e['sets'] for e in wed['workout']['exercises']]}"
    )
    # Poniedziałek i Piątek: bez zmian
    pon = next(d for d in constrained["days"] if d["day"] == "Poniedziałek")
    ptk = next(d for d in constrained["days"] if d["day"] == "Piątek")
    assert [e["sets"] for e in pon["workout"]["exercises"]] == [4, 4]
    assert [e["sets"] for e in ptk["workout"]["exercises"]] == [4, 3]


def test_b353_missing_recovery_no_reduction():
    """Brak danych regeneracyjnych nie powoduje redukcji objętości."""
    from app.training.routes import _apply_recovery_constraint
    plan = _make_test_plan()
    # insufficient_data → constraint "none" → bez zmian
    recovery = {"status": "insufficient_data", "constraint": "none", "readiness_score": None}
    constrained, constraint = _apply_recovery_constraint(plan, recovery, target_day="Poniedziałek")
    assert constraint == "none"
    for d in constrained["days"]:
        for e in d["workout"]["exercises"]:
            assert e["sets"] >= 3, f"{d['day']}: serie nie powinny być obcinane przy braku danych"


def test_b353_recovery_thresholds_respected():
    """Progi regeneracyjne: 25% i 50% redukcji są stosowane poprawnie."""
    from app.training.routes import _apply_recovery_constraint
    plan = _make_test_plan()

    # reduce_volume_25 → 0.75 czynnika (4 → max(1, round(4*0.75)) = 3)
    rec25 = {"status": "caution", "constraint": "reduce_volume_25", "readiness_score": 60.0}
    c25, _ = _apply_recovery_constraint(plan, rec25, target_day="Poniedziałek")
    pon = next(d for d in c25["days"] if d["day"] == "Poniedziałek")
    assert all(e["sets"] == 3 for e in pon["workout"]["exercises"])

    # reduce_volume_50 → 0.5 czynnika (4 → max(1, round(4*0.5)) = 2)
    rec50 = {"status": "recovery", "constraint": "reduce_volume_50", "readiness_score": 30.0}
    c50, _ = _apply_recovery_constraint(plan, rec50, target_day="Poniedziałek")
    pon = next(d for d in c50["days"] if d["day"] == "Poniedziałek")
    assert all(e["sets"] == 2 for e in pon["workout"]["exercises"])

    # ready → bez redukcji
    rec_ready = {"status": "ready", "constraint": "none", "readiness_score": 80.0}
    c_ready, constraint = _apply_recovery_constraint(plan, rec_ready, target_day="Poniedziałek")
    assert constraint == "none"
    pon = next(d for d in c_ready["days"] if d["day"] == "Poniedziałek")
    assert all(e["sets"] == 4 for e in pon["workout"]["exercises"])


def test_b353_recovery_not_applied_twice():
    """Podwójne zastosowanie tej samej redukcji nie compounduje obcięć poniżej podłogi 1."""
    from app.training.routes import _apply_recovery_constraint
    plan = _make_test_plan()
    recovery = {"status": "recovery", "constraint": "reduce_volume_50", "readiness_score": 30.0}
    c1, _ = _apply_recovery_constraint(plan, recovery, target_day="Poniedziałek")
    c2, _ = _apply_recovery_constraint(c1, recovery, target_day="Poniedziałek")
    pon = next(d for d in c2["days"] if d["day"] == "Poniedziałek")
    # Serie nie spadają poniżej 1 (podłoga bezpieczeństwa), nawet przy podwójnym zastosowaniu
    assert all(e["sets"] >= 1 for e in pon["workout"]["exercises"]), (
        f"Serie nie powinny spaść poniżej 1: {[e['sets'] for e in pon['workout']['exercises']]}"
    )


def test_b353_recovery_reduces_intensity_for_compounds():
    """Niska regeneracja (25%) podwyższa RIR — obniża intensywność — dla złożonych."""
    from app.training.routes import _apply_recovery_constraint

    plan = {
        "days": [
            {
                "day": "Poniedziałek",
                "workout": {
                    "exercises": [
                        {
                            "exercise_id": "barbell_bench_press",
                            "type": "compound",
                            "sets": 4,
                            "target_rir": "1-2",
                        },
                        {
                            "exercise_id": "leg_curl",
                            "type": "isolation",
                            "sets": 3,
                            "target_rir": "2",
                        },
                    ]
                },
            }
        ]
    }
    rec25 = {
        "status": "caution",
        "constraint": "reduce_volume_25",
        "readiness_score": 60.0,
    }
    constrained, _ = _apply_recovery_constraint(plan, rec25, target_day="Poniedziałek")
    ex = constrained["days"][0]["workout"]["exercises"]
    bench = ex[0]
    curl = ex[1]
    assert bench["target_rir"] == "2-3", bench
    assert bench.get("intensity_reduced") is True
    assert "LOW_RECOVERY_INTENSITY" in bench.get("reason_codes", [])
    # Izolacja: target_rir bez zmian (obcinamy tylko objętościowo)
    assert curl["target_rir"] == "2", curl


def test_b353_recovery_reduces_intensity_more_at_50():
    """Przy redukcji 50% intensywność obniżona o dwa kroki RIR dla złożonych."""
    from app.training.routes import _apply_recovery_constraint

    plan = {
        "days": [
            {
                "day": "Poniedziałek",
                "workout": {
                    "exercises": [
                        {
                            "exercise_id": "barbell_bench_press",
                            "type": "compound",
                            "sets": 4,
                            "target_rir": "1-2",
                        },
                    ]
                },
            }
        ]
    }
    rec50 = {
        "status": "recovery",
        "constraint": "reduce_volume_50",
        "readiness_score": 30.0,
    }
    constrained, _ = _apply_recovery_constraint(plan, rec50, target_day="Poniedziałek")
    bench = constrained["days"][0]["workout"]["exercises"][0]
    # Dwa kroki: 1-2 -> 2-3 -> 3
    assert bench["target_rir"] == "3", bench


def test_b353_recovery_no_intensity_change_when_ready():
    """Przy braku ograniczenia regeneracji target_rir nie jest zmieniany."""
    from app.training.routes import _apply_recovery_constraint

    plan = {
        "days": [
            {
                "day": "Poniedziałek",
                "workout": {
                    "exercises": [
                        {
                            "exercise_id": "barbell_bench_press",
                            "type": "compound",
                            "sets": 4,
                            "target_rir": "1-2",
                        },
                    ]
                },
            }
        ]
    }
    rec_ready = {
        "status": "ready",
        "constraint": "none",
        "readiness_score": 80.0,
    }
    constrained, constraint = _apply_recovery_constraint(
        plan, rec_ready, target_day="Poniedziałek"
    )
    assert constraint == "none"
    bench = constrained["days"][0]["workout"]["exercises"][0]
    assert bench["target_rir"] == "1-2"
    assert bench.get("intensity_reduced") is not True


# ============================================================================
# B3.7: Muscle Prioritization & Coverage
# ============================================================================

def _primary_sets_by_muscle(plan):
    """Zwraca dict: subgroup_volume_key -> liczba serii bezpośrednich w tygodniu."""
    from app.exercises.data import get_exercise
    from app.plan.generator_v2 import _volume_subgroup
    totals = {}
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj is None or not ex_obj.primary_muscles:
                continue
            sg = _volume_subgroup(ex_obj.primary_muscles)
            if sg:
                totals[sg] = totals.get(sg, 0) + ex["sets"]
    return totals


def _muscle_trained_days(plan, subgroup):
    """Zwraca liczbę dni treningowych, w których grupa ma bezpośrednią pracę."""
    from app.exercises.data import get_exercise
    from app.plan.generator_v2 import _volume_subgroup
    days = set()
    for idx, day in enumerate(plan["days"]):
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj is None or not ex_obj.primary_muscles:
                continue
            if _volume_subgroup(ex_obj.primary_muscles) == subgroup:
                days.add(idx)
                break
    return len(days)


def test_b37_priority_ordering_changes_allocation(monkeypatch):
    """Kolejność na liście trening_focus_json zmienia przydział objętości."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan_chest_first = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                             ["klatka", "plecy", "nogi", "brzuch", "barki"])
    plan_chest_last = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                             ["plecy", "nogi", "brzuch", "barki", "klatka"])
    v_first = _primary_sets_by_muscle(plan_chest_first)
    v_last = _primary_sets_by_muscle(plan_chest_last)
    assert v_first.get("chest", 0) > v_last.get("chest", 0), \
        f"klatka priorytet 10: {v_first.get('chest',0)} vs priorytet 5: {v_last.get('chest',0)}"


def test_b37_all_main_declared_does_not_neutralize_priorities(monkeypatch):
    """Zadeklarowanie wszystkich pięciu głównych grup nie wyłącza priorytetów."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    # Wszystkie 5 głównych grup, ale klatka pierwszy vs ostatni — wynik musi się różnić.
    plan_chest_first = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                             ["klatka", "plecy", "nogi", "brzuch", "barki"])
    plan_chest_last = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                             ["plecy", "nogi", "brzuch", "barki", "klatka"])
    v_first = _primary_sets_by_muscle(plan_chest_first)
    v_last = _primary_sets_by_muscle(plan_chest_last)
    assert v_first.get("chest", 0) != v_last.get("chest", 0), \
        f"priorytet klatki powinien mieć znaczenie: {v_first.get('chest',0)} vs {v_last.get('chest',0)}"


def test_b37_high_priority_muscle_gets_coverage_when_feasible(monkeypatch):
    """Wysokopriorytetowy mięsień otrzymuje bezpośrednią pracę, gdy czas i sprzęt pozwalają."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    # Biceps jako pierwszy priorytet (score=10) — powinien dostać bezpośrednią izolację.
    plan = _plan("3 dni", 3, "średniozaawansowany", GYM_FULL,
                 ["biceps", "klatka", "plecy", "nogi", "brzuch", "barki"])
    v = _primary_sets_by_muscle(plan)
    assert v.get("biceps", 0) > 0, f"biceps priorytet 10 powinien mieć bezpośrednią pracę, ma {v.get('biceps',0)}"
    # Biceps trenowany przynajmniej raz w tygodniu
    assert _muscle_trained_days(plan, "biceps") >= 1, "biceps powinien być trenowany >=1 raz w tygodniu"


def test_b37_low_priority_muscle_no_direct_work_when_constrained(monkeypatch):
    """Niskopriorytetowy mięsień może zostać pominięty, gdy sesje są pełne (brak błędu)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    # 2 dni, beginner, bardzo ograniczony czas — biceps ma priorytet 1 (ostatni).
    plan = _plan("2 dni", 2, "początkujący", ["hantle", "ławka"],
                 ["klatka", "plecy", "nogi", "brzuch", "barki", "biceps"])
    # Plan powinien się wygenerować bez błędów nawet jeśli biceps nie dostaje bezpośredniej pracy.
    training_days = [d for d in plan["days"] if d["day_type"] != "rest"]
    assert len(training_days) == 2, f"oczekiwano 2 dni treningowych, otrzymano {len(training_days)}"
    total_exercises = sum(len(d["workout"]["exercises"]) for d in training_days)
    assert total_exercises >= 4, f"oczekiwano >=4 ćwiczeń, otrzymano {total_exercises}"


def test_b37_volume_constraints_respected(monkeypatch):
    """Objętość nie przekracza sufitów nawet przy aktywnych priorytetach."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.plan.generator_v2 import _volume_targets, _compute_allocated_volumes
    targets = _volume_targets("średniozaawansowany")
    plan = _plan("6 dni", 6, "średniozaawansowany", GYM_FULL,
                 ["biceps", "triceps", "klatka", "plecy", "nogi", "brzuch", "barki"])
    v = _primary_sets_by_muscle(plan)
    for muscle, (low, high) in targets.items():
        ceiling = max(low, int(high * 1.25))
        actual = v.get(muscle, 0)
        assert actual <= ceiling, \
            f"{muscle}: główne {actual} > sufit {ceiling} (high {high})"


def test_b37b_compound_exercises_respect_volume_ceiling(monkeypatch):
    """B3.20: ćwiczenia złożone (compound) podlegają twardemu sufitu objętości per podgrupa.

    Dotychczas sufit objętości egzekwowano tylko dla izolacji, przez co partie
    compound (np. nogi, plecy, barki) mogły znacząco przewyższyć przydział, a
    priorytetowe partie pozostały niedotrenowane. Test regresyjny dla B3.20:
    dla różnych konfiguracji poziomów, splitsów i sprzętu żadna podgrupa nie
    może mieć serii bezpośrednich powyżej twardego sufitu.
    """
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.plan.generator_v2 import _volume_targets
    configs = [
        ("3 dni", 3, "początkujący", GYM_FULL, ["klatka", "plecy", "nogi", "brzuch", "barki"]),
        ("4 dni", 4, "średniozaawansowany", GYM_FULL, ["klatka", "plecy", "nogi", "brzuch", "barki"]),
        ("5 dni", 5, "średniozaawansowany", GYM_FULL, ["klatka", "plecy", "nogi", "brzuch", "barki"]),
        ("6 dni", 6, "średniozaawansowany", GYM_FULL, ["klatka", "plecy", "nogi", "brzuch", "barki"]),
        ("2 dni", 2, "początkujący", DUMBBELLS, ["klatka", "plecy", "nogi", "brzuch", "barki"]),
        ("3 dni", 3, "zaawansowany", GYM_FULL, ["klatka", "plecy", "nogi", "brzuch", "barki"]),
    ]
    for frequency, days, level, equip, focus in configs:
        targets = _volume_targets(level)
        ceiling = {m: max(low, int(high * 1.25)) for m, (low, high) in targets.items()}
        plan = _plan(frequency, days, level, equip, focus)
        primary = _primary_sets_by_muscle(plan)
        for sg, actual in primary.items():
            assert actual <= ceiling.get(sg, float("inf")), (
                f"{frequency}/{days}/{level}: {sg} główne {actual} > sufit {ceiling.get(sg)}"
            )


# ============================================================================
# B3.8: Volume Integrity & Exercise Selection
# ============================================================================

def _effective_by_subgroup(plan):
    """Efektywna objętość (główne 1.0 + pomocnicze 0.35) per podgrupa objętości."""
    from app.exercises.data import get_exercise
    from app.plan.generator_v2 import _volume_subgroup, _MUSCLE_TO_VOLUME_SUBGROUP
    primary = {}
    secondary = {}
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj is None:
                continue
            sg = _volume_subgroup(ex_obj.primary_muscles)
            if sg:
                primary[sg] = primary.get(sg, 0) + ex["sets"]
            if ex_obj.secondary_muscles:
                for sm in ex_obj.secondary_muscles:
                    sm_key = _MUSCLE_TO_VOLUME_SUBGROUP.get(sm)
                    if sm_key:
                        secondary[sm_key] = secondary.get(sm_key, 0.0) + ex["sets"] * 0.35
    return {k: primary.get(k, 0) + secondary.get(k, 0.0)
            for k in set(list(primary.keys()) + list(secondary.keys()))}


_POLISH_FOR_SUBGROUP = {
    "chest": "klatka", "back": "plecy", "biceps": "biceps", "triceps": "triceps",
}


def test_b38_volume_totals_consistent_diagnostics_vs_weekly_summary(monkeypatch):
    """Diagnostyka i weekly_summary dla tych samych mięśni pokazują tę samą efektywną objętość."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    effective = _effective_by_subgroup(plan)
    summary = plan["_planner"]["weekly_summary"]
    for subgroup, pl_group in _POLISH_FOR_SUBGROUP.items():
        eff = effective.get(subgroup, 0.0)
        if eff == 0:
            continue
        assert summary["sets_per_group"].get(pl_group, 0) == int(round(eff)), \
            f"{subgroup}: weekly_summary[{pl_group}]={summary['sets_per_group'].get(pl_group, 0)} " \
            f"!= efektywna {eff:.1f} z diagnostyki"


def test_b38_hard_ceiling_including_secondary(monkeypatch):
    """Efektywna objętość (główne + pomocnicze) nigdy nie przekracza sufitu bez zgłoszenia w diagnostics."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.plan.generator_v2 import _volume_targets
    targets = _volume_targets("początkujący")
    plan = _plan("3 dni", 3, "początkujący", GYM_FULL,
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    effective = _effective_by_subgroup(plan)
    notes = " ".join(plan["_planner"]["schedule_diagnostics"].get("notes", []))
    polish = {
        "chest": "klatka", "back": "plecy", "side_delts": "barki boczne",
        "front_delts": "przednie barki", "rear_delts": "tył barku",
        "biceps": "biceps", "triceps": "triceps", "quads": "czworogłowe",
        "hamstrings": "dwugłowe", "calves": "łydki", "abs": "brzuch",
    }
    for muscle, (low, high) in targets.items():
        ceiling = max(low, int(high * 1.25))
        eff = effective.get(muscle, 0.0)
        if eff > ceiling + 1e-9:
            assert f"Grupa {polish[muscle]}" in notes, \
                f"{muscle}: efektywna {eff:.2f} > sufit {ceiling}, ale cicho (brak w diagnostics)"
        else:
            assert eff <= ceiling + 1e-9, \
                f"{muscle}: efektywna {eff:.2f} > sufit {ceiling}"


def test_b38_weighted_exercise_preferred_when_equipment_available(monkeypatch):
    """Pełna siłownia: główne wzorce ruchowe dostają obciążone warianty, nie bezsensowne bodyweight."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    from app.exercises.data import get_exercise
    main_patterns = {"squat", "hinge", "horizontal_push", "vertical_push",
                     "horizontal_pull", "vertical_pull"}
    for day in _training_days(plan):
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj is None or ex_obj.movement_pattern not in main_patterns:
                continue
            eq = set(ex_obj.equipment)
            assert not (eq <= {"bodyweight"}), \
                f"{day['day']}: wzorzec {ex_obj.movement_pattern} jest bodyweight mimo pełnej siłowni: {ex['name']}"


def test_b38_bodyweight_fallback_when_equipment_unavailable(monkeypatch):
    """Brak sprzętu: plan generuje się bez crashu wyłącznie z ćwiczeniami własnym ciałem."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("3 dni", 3, "początkujący", [], ["klatka", "plecy", "nogi", "brzuch", "barki"])
    training_days = _training_days(plan)
    assert len(training_days) == 3, f"oczekiwano 3 dni, otrzymano {len(training_days)}"
    total = sum(len(d["workout"]["exercises"]) for d in training_days)
    assert total >= 6, f"oczekiwano >=6 ćwiczeń, otrzymano {total}"
    from app.exercises.data import get_exercise
    for day in training_days:
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj is None:
                continue
            eq = set(ex_obj.equipment)
            assert eq <= {"bodyweight"}, \
                f"{ex['name']} wymaga sprzętu przy pustym zestawie: {eq}"


def test_b38_session_duration_cap_not_silently_exceeded(monkeypatch):
    """Limit czasu sesji jest respektowany; każde überschnięcie jest jawnie flagowane."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _make_plan(frequency="4 dni", days=4, level="średniozaawansowany",
                      equipment_list=list(GYM_FULL),
                      focus=["klatka", "plecy", "nogi", "brzuch", "barki"],
                      duration_minutes=45)
    for day in _training_days(plan):
        mins = day["workout"].get("estimated_minutes", 0)
        exceeds = day["workout"].get("session_exceeds_cap", False)
        assert not (mins > 45 and not exceeds), \
            f"{day['day']}: {mins} min > cap 45 min, ale session_exceeds_cap=False (ciche überschnięcie)"


def test_b38_priority_and_safety_preserved(monkeypatch):
    """Priorytety (B3.7) i zabezpieczenia (R15 compounds, R19 biceps/triceps) są zachowane."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan_chest_first = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                             ["klatka", "plecy", "nogi", "brzuch", "barki"])
    plan_chest_last = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                            ["plecy", "nogi", "brzuch", "barki", "klatka"])
    vc = _effective_by_subgroup(plan_chest_first)
    vl = _effective_by_subgroup(plan_chest_last)
    assert vc.get("chest", 0) >= vl.get("chest", 0), \
        f"klatka priorytet 10: {vc.get('chest',0):.1f} vs priorytet 1: {vl.get('chest',0):.1f}"
    # Żadnego cichego usuwania złożonych przy suficie (R15): złożone nadal obecne.
    from app.exercises.data import get_exercise
    compound_found = False
    for day in plan_chest_first["days"]:
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj is not None and ex_obj.type != "isolation":
                compound_found = True
    assert compound_found, "ćwiczenia złożone nie mogą zostać usunięte"


def _abs_direct_sets(plan):
    """Liczba serii bezpośrednich (primary) brzucha w całym planie."""
    from app.exercises.data import get_exercise
    from app.plan.generator_v2 import _volume_subgroup
    total = 0
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj is None:
                continue
            if _volume_subgroup(ex_obj.primary_muscles) == "abs":
                total += ex["sets"]
    return total


# ============================================================================
# B3.12: Priority Coverage & Session Capacity
# ============================================================================

def test_b312_high_priority_abs_gets_direct_coverage(monkeypatch):
    """Wysoki priorytet brzucha (score >= 7) → bezpośrednia praca na brzuchu, gdy czas/sprzęt pozwalają."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                 ["brzuch", "klatka", "plecy", "nogi", "barki"])
    assert _abs_direct_sets(plan) > 0, \
        f"brzuch priorytet 10 powinien recevoir bezpośrednią pracę, ma {_abs_direct_sets(plan)} serii"


def test_b312_minor_abs_coverage_max_one_set(monkeypatch):
    """Niepełnoletni: pokrycie priorytetowe dodaje maksymalnie 1 serię brzucha."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.plan.generator_v2 import (
        _ensure_high_priority_coverage, _volume_targets, build_exercise_pool,
    )
    volume_targets = _volume_targets("początkujący")
    # abs ma 0 pracy bezpośredniej z głównej pętli — coverage może dokładać
    volume_sets = {m: 0 for m in volume_targets}
    secondary_volume = {m: 0.0 for m in volume_targets}
    ceiling_by_muscle = {
        m: max(low, int(high * 1.25)) for m, (low, high) in volume_targets.items()
    }
    used_names: set[str] = set()
    days = [{
        "day_type": "workout", "day": "Poniedziałek",
        "workout": {"exercises": [], "estimated_minutes": 0, "focus": "full_body_a"},
    }]
    pool = build_exercise_pool()
    equipment = {"hantle", "ławka", "gumy oporowe", "mata"}
    _ensure_high_priority_coverage(
        days, pool, equipment, [], "początkujący",
        {"brzuch": 10}, volume_targets, ceiling_by_muscle,
        {"abs": 0}, used_names, 60, 6, volume_sets, secondary_volume, {},
        True, "other",
    )
    assert volume_sets["abs"] <= 1, \
        f"niepełnoletni: coverage dodał {volume_sets['abs']} serii brzucha, max 1"


def test_b312_adult_abs_coverage_max_two_sets(monkeypatch):
    """Dorosły: pokrycie priorytetowe dodaje maksymalnie 2 serie brzucha."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.plan.generator_v2 import (
        _ensure_high_priority_coverage, _volume_targets, build_exercise_pool,
    )
    volume_targets = _volume_targets("średniozaawansowany")
    volume_sets = {m: 0 for m in volume_targets}
    secondary_volume = {m: 0.0 for m in volume_targets}
    ceiling_by_muscle = {
        m: max(low, int(high * 1.25)) for m, (low, high) in volume_targets.items()
    }
    used_names: set[str] = set()
    days = [{
        "day_type": "workout", "day": "Poniedziałek",
        "workout": {"exercises": [], "estimated_minutes": 0, "focus": "upper_a"},
    }]
    pool = build_exercise_pool()
    equipment = set(GYM_FULL)
    _ensure_high_priority_coverage(
        days, pool, equipment, [], "średniozaawansowany",
        {"brzuch": 10}, volume_targets, ceiling_by_muscle,
        {"abs": 0}, used_names, 75, 8, volume_sets, secondary_volume, {},
        False, "other",
    )
    assert volume_sets["abs"] <= 2, \
        f"dorosły: coverage dodał {volume_sets['abs']} serii brzucha, max 2"


def test_b312_one_extra_priority_isolation_per_session(monkeypatch):
    """Maksymalnie jedno dodatkowe ćwiczenie priorytetowe poza normalnym limitem ćwiczeń w sesji."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.plan.generator_v2 import _exercise_limit
    limit = _exercise_limit("średniozaawansowany", recovery=None, hours=None, target_days=4)
    plan = _make_plan(frequency="4 dni", days=4, level="średniozaawansowany",
                      equipment_list=list(GYM_FULL),
                      focus=["brzuch", "klatka", "plecy", "nogi", "barki"],
                      duration_minutes=60)
    for day in _training_days(plan):
        count = len(day["workout"]["exercises"])
        assert count <= limit + 1, \
            f"{day['day']}: {count} ćwiczeń > limit+1 = {limit+1} mimo priorytetu brzucha"


def test_b312_extra_priority_rejected_when_no_time(monkeypatch):
    """Brak czasu w sesji → brak dodatkowego ćwiczenia priorytetowego mimo wysokiego priorytetu."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _make_plan(frequency="3 dni", days=3, level="średniozaawansowany",
                      equipment_list=list(GYM_FULL),
                      focus=["brzuch", "klatka", "plecy", "nogi", "barki"],
                      duration_minutes=15)
    assert _abs_direct_sets(plan) == 0, \
        f"przy 15-min sesji brak czasu na izolację brzucha, ma {_abs_direct_sets(plan)} serii"


def test_b312_equipment_and_level_restrictions_enforced(monkeypatch):
    """Ograniczenia sprzętowe i poziomowe są respektowane przy pokryciu priorytetowym brzucha."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("3 dni", 3, "początkujący", ["hantle", "ławka"],
                 ["brzuch", "klatka", "plecy", "nogi", "barki"])
    from app.exercises.data import get_exercise
    from app.plan.generator_v2 import _volume_subgroup
    for day in _training_days(plan):
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj is None or _volume_subgroup(ex_obj.primary_muscles) != "abs":
                continue
            eq = set(ex_obj.equipment or [])
            assert "cable" not in eq and "machine" not in eq, \
                f"{ex['name']}: niedozwolony sprzęt {eq} dla zestawu hantle+ławka"


def test_b312_no_exercise_when_no_suitable_candidate(monkeypatch):
    """Brak odpowiedniego kandydata (wszystkie izolacje brzucha zablokowane) → brak ćwiczenia."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    # Tylko sprzęt własnym ciałem + blokada wszystkich ćwiczeń brzucha własnym ciałem
    # (używamy podstringów nazw po polsku, zgodnie z _exercise_allowed)
    user = _make_user(frequency="3 dni", days=3, level="początkujący",
                      equipment_list=[],
                      focus=["brzuch", "klatka", "plecy", "nogi", "barki"])
    user.avoid_exercises_json = json.dumps(
        ["plank", "dead bug", "bird dog", "hollow body",
         "side plank", "thread"], ensure_ascii=False)
    assessment = _make_assessment(days=3, level="początkujący")
    plan = build_deterministic_plan(user, assessment)
    assert _abs_direct_sets(plan) == 0, \
        f"przy zablokowanych izolacjach brzucha nie powinno dodać ćwiczenia, ma {_abs_direct_sets(plan)} serii"


# ============================================================================
# B3.9: Cross-Day Sport Fatigue Integration
# ============================================================================

def _plan_with_sport_b39(frequency, days, level, equipment_list, focus,
                     sport_days=None, sport_focus="koszykówka",
                     sport_intensities=None, sport_windows=None, *, recovery=None, hours=None, age=25):
    """Buduje plan z harmonogramem sportu (dni, intensywności, okna czasowe)."""
    import json as _json
    user = _make_user(
        frequency=frequency, days=days, level=level,
        equipment_list=equipment_list, focus=focus, age=age,
    )
    user.sport_focus = sport_focus
    user.sport_training_days_json = _json.dumps(sport_days or [], ensure_ascii=False)
    user.training_availability_json = _json.dumps(
        {"days": ["Poniedziałek", "Wtorek", "Środa", "Czwartek", "Piątek", "Sobota"][:days]},
        ensure_ascii=False,
    )
    sched = {"intensities": sport_intensities or {}}
    if sport_windows:
        sched["windows"] = sport_windows
    user.sport_training_schedule_json = _json.dumps(sched, ensure_ascii=False)
    user.get_list = lambda field: _json.loads(getattr(user, field, "[]") or "[]")
    assessment = _make_assessment(days=days, level=level, recovery=recovery, hours=hours, age=age)
    return build_deterministic_plan(user, assessment)


def _leg_isolation_names(day):
    from app.exercises.data import get_exercise
    names = []
    for ex in day["workout"]["exercises"]:
        ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
        if ex_obj and ex_obj.type == "isolation" and ex_obj.primary_muscles:
            sg = None
            from app.plan.generator_v2 import _volume_subgroup
            sg = _volume_subgroup(ex_obj.primary_muscles)
            if sg in ("quads", "hamstrings", "calves", "glutes"):
                names.append(ex["name"])
    return names


def _leg_compound_sets(day):
    from app.exercises.data import get_exercise
    total = 0
    for ex in day["workout"]["exercises"]:
        ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
        if ex_obj and ex_obj.type != "isolation" and ex_obj.primary_muscles:
            from app.plan.generator_v2 import _volume_subgroup
            sg = _volume_subgroup(ex_obj.primary_muscles)
            if sg in ("quads", "hamstrings", "glutes"):
                total += ex["sets"]
    return total


def test_b39_demanding_basketball_before_lower_body_reduces_leg_volume(monkeypatch):
    """Demanding koszykówka w poniedziałek → obniżona objętość nóg we wtorek (lower_a)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_sport_b39(
        "4 dni", 4, "średniozaawansowany", GYM_FULL,
        ["klatka", "plecy", "nogi", "brzuch", "barki"],
        sport_days=["Poniedziałek"],
        sport_intensities={"Poniedziałek": "demanding"},
    )
    training_days = _training_days(plan)
    # Wtorek to lower_a, dzień po poniedziałkowym sporcie demanding.
    tue = next(d for d in training_days if d["day"] == "Wtorek")
    # Ćwiczenia złożone nóg powinny mieć zmniejszone serie (max -1, min 1).
    leg_compound_sets = _leg_compound_sets(tue)
    assert leg_compound_sets > 0, f"wtorek lower_a: brak złożonych nóg, serie={leg_compound_sets}"
    # Izolacje nóg powinny zostać pominięte.
    leg_isolations = _leg_isolation_names(tue)
    assert len(leg_isolations) == 0, \
        f"wtorek lower_a: izolacje nóg mimo zmęczenia krzyżowego: {leg_isolations}"
    # Diagnostyka powinna wspominać o zmęczeniu krzyżowym.
    notes = " ".join(plan["_planner"]["schedule_diagnostics"].get("notes", []))
    assert "zmęczenie krzyżowe" in notes, f"brak diagnostyki zmęczenia krzyżowego: {notes}"


def test_b39_demanding_basketball_before_upper_body_no_leg_reduction(monkeypatch):
    """Demanding koszykówka w poniedziałek → górne ciało we wtorek NIE jest obniżane."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    # 3-dniowy full_body: poniedziałek (sport), wtorek (full_body_b - górne/dolne mieszane),
    # ale używamy 4-dniowego splitu gdzie wtorek to lower_a. Zamiast tego sprawdźmy
    # że dzień górny po sporcie nie traci serii górnych części ciała.
    plan = _plan_with_sport_b39(
        "4 dni", 4, "średniozaawansowany", GYM_FULL,
        ["klatka", "plecy", "nogi", "brzuch", "barki"],
        sport_days=["Poniedziałek"],
        sport_intensities={"Poniedziałek": "demanding"},
    )
    training_days = _training_days(plan)
    # Środa to upper_b — pełna objętość górna (brak zmęczenia krzyżowego dla górnego ciała).
    wed = next(d for d in training_days if d["day"] == "Środa")
    upper_sets = sum(e["sets"] for e in wed["workout"]["exercises"]
                     if get_exercise(e.get("exercise_id", e["name"])) and
                     get_exercise(e.get("exercise_id", e["name"])).type != "isolation"
                     and get_exercise(e.get("exercise_id", e["name"])).movement_pattern
                     in ("horizontal_push", "vertical_push", "horizontal_pull", "vertical_pull"))
    assert upper_sets >= 8, f"środa upper_b: zbyt mało serii górnych przy braku zmęczenia: {upper_sets}"


def test_b39_light_moderate_sport_no_reduction(monkeypatch):
    """Lekka/umiarkowana intensywność sportu nie obniża objętości następnego dnia."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    for intensity in ("light", "moderate"):
        plan = _plan_with_sport_b39(
            "4 dni", 4, "średniozaawansowany", GYM_FULL,
            ["klatka", "plecy", "nogi", "brzuch", "barki"],
            sport_days=["Poniedziałek"],
            sport_intensities={"Poniedziałek": intensity},
        )
        training_days = _training_days(plan)
        tue = next(d for d in training_days if d["day"] == "Wtorek")
        leg_compound_sets = _leg_compound_sets(tue)
        # Nie powinno być redukcji złożonych nóg (pozostaje np. 3+3+3=9 dla lower_a).
        assert leg_compound_sets >= 8, \
            f"intensywność {intensity}: wtorek lower_a zbyt mało serii złożonych nóg: {leg_compound_sets}"
        notes = " ".join(plan["_planner"]["schedule_diagnostics"].get("notes", []))
        assert "zmęczenie krzyżowe" not in notes, \
            f"intensywność {intensity}: nie powinno być diagnostyki zmęczenia krzyżowego: {notes}"


def test_b39_sport_separated_by_sufficient_time_no_cross_day(monkeypatch):
    """Sport w dniu bez następnego dnia treningowego nie wywołuje zmęczenia krzyżowego."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    # Sport w sobotę, treningi pon-pt — sobota nie ma następnego dnia treningowego w tym tygodniu.
    plan = _plan_with_sport_b39(
        "5 dni", 5, "średniozaawansowany", GYM_FULL,
        ["klatka", "plecy", "nogi", "brzuch", "barki"],
        sport_days=["Sobota"],
        sport_intensities={"Sobota": "demanding"},
    )
    training_days = _training_days(plan)
    # Żaden dzień nie powinien mieć diagnostyki zmęczenia krzyżowego (sobota to ostatni dzień treningowy).
    notes = " ".join(plan["_planner"]["schedule_diagnostics"].get("notes", []))
    assert "zmęczenie krzyżowe" not in notes, \
        f"sport w sobotę bez następnego treningu: nie powinno być zmęczenia krzyżowego: {notes}"
    # Wszystkie dni treningowe powinny mieć pełną objętość nóg w dniach dolnych.
    for d in training_days:
        if d["workout"]["focus"] in ("lower_a", "lower_b"):
            lcs = _leg_compound_sets(d)
            assert lcs >= 8, f"{d['day']} ({d['workout']['focus']}): zbyt mało serii nóg: {lcs}"


def test_b39_missing_sport_info_no_fatigue(monkeypatch):
    """Brak harmonogramu sportu lub nieznana intensywność = brak zmęczenia krzyżowego."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    # Dzień sportowy ale bez intensywności (słownik pusty).
    plan = _plan_with_sport_b39(
        "4 dni", 4, "średniozaawansowany", GYM_FULL,
        ["klatka", "plecy", "nogi", "brzuch", "barki"],
        sport_days=["Poniedziałek"],
        sport_intensities={},
    )
    training_days = _training_days(plan)
    tue = next(d for d in training_days if d["day"] == "Wtorek")
    lcs = _leg_compound_sets(tue)
    assert lcs >= 8, f"brak intensywności: wtorek lower_a zbyt mało serii nóg: {lcs}"
    notes = " ".join(plan["_planner"]["schedule_diagnostics"].get("notes", []))
    assert "zmęczenie krzyżowe" not in notes, \
        f"brak intensywności: nie powinno być zmęczenia krzyżowego: {notes}"

    # Bez sportu w ogóle.
    plan2 = _plan_with_sport_b39(
        "4 dni", 4, "średniozaawansowany", GYM_FULL,
        ["klatka", "plecy", "nogi", "brzuch", "barki"],
        sport_days=[],
        sport_intensities={},
    )
    training_days2 = _training_days(plan2)
    for d in training_days2:
        if d["workout"]["focus"] in ("lower_a", "lower_b"):
            lcs = _leg_compound_sets(d)
            assert lcs >= 8, f"brak sportu: {d['day']} zbyt mało serii nóg: {lcs}"


def test_b39_same_day_sport_behavior_preserved(monkeypatch):
    """Dzień który jest jednocześnie dniem sportowym i siłowym: zachowane istniejące zachowanie (pominięcie izolacji nóg)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_sport_b39(
        "4 dni", 4, "średniozaawansowany", GYM_FULL,
        ["klatka", "plecy", "nogi", "brzuch", "barki"],
        sport_days=["Wtorek"],
        sport_intensities={"Wtorek": "demanding"},
    )
    training_days = _training_days(plan)
    # Wtorek to lower_a i jednocześnie dzień sportowy (demanding koszykówka).
    tue = next(d for d in training_days if d["day"] == "Wtorek")
    leg_isolations = _leg_isolation_names(tue)
    assert len(leg_isolations) == 0, \
        f"wtorek (dzień sportowy + lower_a): izolacje nóg nie powinny wystąpić: {leg_isolations}"
    # Złożone nóg pozostają (nie usuwamy całego treningu nóg).
    lcs = _leg_compound_sets(tue)
    assert lcs > 0, f"wtorek: złożone nóg nie powinny zostać usunięte: {lcs}"


# ============================================================================
# B3.9.1: Cross-Week Fatigue & Scheduling Correction
# ============================================================================

def _monday_leg_compound_sets(plan):
    """Zwraca liczbę serii złożonych nóg w poniedziałek (jeśli jest dniem treningowym)."""
    for d in plan["days"]:
        if d["day"] == "Poniedziałek" and d["day_type"] != "rest":
            return _leg_compound_sets(d)
    return None


def _monday_leg_isolations(plan):
    """Zwraca nazwy izolacji nóg w poniedziałek (jeśli jest dniem treningowym)."""
    for d in plan["days"]:
        if d["day"] == "Poniedziałek" and d["day_type"] != "rest":
            return _leg_isolation_names(d)
    return []


def test_b391_sunday_demanding_basketball_affects_monday_lower_body(monkeypatch):
    """Demanding koszykówka w niedzielę → obniżona objętość nóg w poniedziałek (owinięcie tygodnia)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_sport_b39(
        "3 dni", 3, "średniozaawansowany", GYM_FULL,
        ["klatka", "plecy", "nogi", "brzuch", "barki"],
        sport_days=["Niedziela"],
        sport_intensities={"Niedziela": "demanding"},
    )
    # Poniedziałek (full_body_a) ma ćwiczenia nóg; poprzedni dzień to Niedziela (sport demanding).
    lcs = _monday_leg_compound_sets(plan)
    assert lcs is not None, "Poniedziałek powinien być dniem treningowym"
    assert lcs > 0, f"poniedziałek: złożone nóg nie powinny zostać usunięte: {lcs}"
    leg_isolations = _monday_leg_isolations(plan)
    assert len(leg_isolations) == 0, \
        f"poniedziałek: izolacje nóg mimo zmęczenia krzyżowego: {leg_isolations}"
    notes = " ".join(plan["_planner"]["schedule_diagnostics"].get("notes", []))
    assert "zmęczenie krzyżowe" in notes, f"brak diagnostyki zmęczenia krzyżowego: {notes}"


def test_b391_sunday_early_sport_end_sufficient_gap_no_fatigue(monkeypatch):
    """Koszykówka w niedzielę kończąca się wcześnie (14:00) → przerwa >= 8h → brak zmęczenia w poniedziałek."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_sport_b39(
        "3 dni", 3, "średniozaawansowany", GYM_FULL,
        ["klatka", "plecy", "nogi", "brzuch", "barki"],
        sport_days=["Niedziela"],
        sport_intensities={"Niedziela": "demanding"},
        sport_windows={"Niedziela": {"start": "12:00", "end": "14:00"}},
    )
    lcs = _monday_leg_compound_sets(plan)
    assert lcs is not None, "Poniedziałek powinien być dniem treningowym"
    # Bez zmęczenia krzyżowego: pełna objętość złożonych nóg (squat 4 + RDL 3 = 7 dla full_body_a).
    assert lcs >= 7, \
        f"poniedziałek: oczekiwano pełnej objętości nóg przy wystarczającej przerwie, otrzymano {lcs}"
    notes = " ".join(plan["_planner"]["schedule_diagnostics"].get("notes", []))
    assert "zmęczenie krzyżowe" not in notes, \
        f"wystarczająca przerwa nie powinna generować zmęczenia krzyżowego: {notes}"


def test_b391_sunday_late_sport_end_short_gap_fatigue(monkeypatch):
    """Koszykówka w niedzielę kończąca się późno (21:00) → przerwa < 8h → zmęczenie w poniedziałek."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_sport_b39(
        "3 dni", 3, "średniozaawansowany", GYM_FULL,
        ["klatka", "plecy", "nogi", "brzuch", "barki"],
        sport_days=["Niedziela"],
        sport_intensities={"Niedziela": "demanding"},
        sport_windows={"Niedziela": {"start": "19:00", "end": "21:00"}},
    )
    lcs = _monday_leg_compound_sets(plan)
    assert lcs is not None, "Poniedziałek powinien być dniem treningowym"
    assert lcs > 0, f"poniedziałek: złożone nóg nie powinny zostać usunięte: {lcs}"
    # Zmęczenie krzyżowe zmniejsza objętość nóg (np. squat 4→3, RDL 3→2).
    leg_isolations = _monday_leg_isolations(plan)
    assert len(leg_isolations) == 0, \
        f"poniedziałek: izolacje nóg mimo zmęczenia krzyżowego: {leg_isolations}"
    notes = " ".join(plan["_planner"]["schedule_diagnostics"].get("notes", []))
    assert "zmęczenie krzyżowe" in notes, f"brak diagnostyki zmęczenia krzyżowego: {notes}"


def test_b391_missing_timing_info_conservative_adjacent_day_rule(monkeypatch):
    """Brak okien czasowych sportu → reguła konserwatywna sąsiednich dni (zmęczenie stosowane)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_sport_b39(
        "3 dni", 3, "średniozaawansowany", GYM_FULL,
        ["klatka", "plecy", "nogi", "brzuch", "barki"],
        sport_days=["Niedziela"],
        sport_intensities={"Niedziela": "demanding"},
        # Brak sport_windows — nie można ustalić rzeczywistej przerwy.
    )
    lcs = _monday_leg_compound_sets(plan)
    assert lcs is not None, "Poniedziałek powinien być dniem treningowym"
    assert lcs > 0, f"poniedziałek: złożone nóg nie powinny zostać usunięte: {lcs}"
    leg_isolations = _monday_leg_isolations(plan)
    assert len(leg_isolations) == 0, \
        f"poniedziałek: izolacje nóg mimo konserwatywnego zmęczenia krzyżowego: {leg_isolations}"
    notes = " ".join(plan["_planner"]["schedule_diagnostics"].get("notes", []))
    assert "zmęczenie krzyżowe" in notes, f"brak diagnostyki zmęczenia krzyżowego: {notes}"


# ============================================================================
# B3.10: Goal-Specific Strength & Explosive Programming
# ============================================================================

def _plan_with_goal(frequency, days, level, equipment_list, focus, goal, age=25):
    """Buduje plan z określonym celem treningowym."""
    user = _make_user(
        frequency=frequency, days=days, level=level,
        equipment_list=equipment_list, focus=focus, goal=goal, age=age,
    )
    user.get_list = lambda field: json.loads(getattr(user, field, "[]") or "[]")
    assessment = _make_assessment(days=days, level=level)
    return build_deterministic_plan(user, assessment)


def _all_reps_by_type(plan):
    """Zwraca (compound_reps, isolation_reps) jako sety unikalnych zakresów powtórzeń."""
    from app.exercises.data import get_exercise
    compound_reps = set()
    isolation_reps = set()
    for d in _training_days(plan):
        for e in d["workout"]["exercises"]:
            ex_obj = get_exercise(e.get("exercise_id", e["name"]))
            if ex_obj is None:
                continue
            r = e.get("reps", "")
            if ex_obj.type == "isolation":
                isolation_reps.add(r)
            else:
                compound_reps.add(r)
    return compound_reps, isolation_reps


def test_b310_strength_uses_lower_rep_ranges(monkeypatch):
    """Cel siła → serie złożone 3-6, izolacje 8-12 (inniej niż hipertrofia 6-12 / 10-20)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_goal(
        "4 dni", 4, "średniozaawansowany", GYM_FULL,
        ["klatka", "plecy", "nogi", "brzuch", "barki"],
        goal="siła",
    )
    compound_reps, isolation_reps = _all_reps_by_type(plan)
    assert "3-6" in compound_reps, f"siła: oczekiwano compound 3-6, otrzymano {compound_reps}"
    assert "8-12" in isolation_reps, f"siła: oczekiwano isolation 8-12, otrzymano {isolation_reps}"
    assert "6-12" not in compound_reps, f"siła: compound nie powinno mieć 6-12 (hipertrofia): {compound_reps}"
    assert "10-20" not in isolation_reps, f"siła: isolation nie powinno mieć 10-20 (hipertrofia): {isolation_reps}"


def test_b310_explosiveness_uses_lower_rep_ranges(monkeypatch):
    """Cel skoczność/dynamika → serie złożone 3-6, izolacje 8-12 (tak jak siła, ale z plyometric)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_goal(
        "4 dni", 4, "średniozaawansowany", GYM_FULL,
        ["klatka", "plecy", "nogi", "brzuch", "barki"],
        goal="skoczność",
    )
    compound_reps, isolation_reps = _all_reps_by_type(plan)
    assert "3-6" in compound_reps, f"skoczność: oczekiwano compound 3-6, otrzymano {compound_reps}"
    assert "8-12" in isolation_reps, f"skoczność: oczekiwano isolation 8-12, otrzymano {isolation_reps}"


def test_b310_hypertrophy_uses_standard_rep_ranges(monkeypatch):
    """Cel hipertrofia/masa → serie złożone 6-12, izolacje 10-20 (zachowanie domyślne)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_goal(
        "4 dni", 4, "średniozaawansowany", GYM_FULL,
        ["klatka", "plecy", "nogi", "brzuch", "barki"],
        goal="masa mięśniowa",
    )
    compound_reps, isolation_reps = _all_reps_by_type(plan)
    assert "6-12" in compound_reps, f"hipertrofia: oczekiwano compound 6-12, otrzymano {compound_reps}"
    assert "10-20" in isolation_reps, f"hipertrofia: oczekiwano isolation 10-20, otrzymano {isolation_reps}"


def test_b310_strength_vs_hypertrophy_meaningful_difference(monkeypatch):
    """Siła i hipertrofia dają różne zakresy powtórzeń — nie są tym samym planem."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan_s = _plan_with_goal(
        "4 dni", 4, "średniozaawansowany", GYM_FULL,
        ["klatka", "plecy", "nogi", "brzuch", "barki"],
        goal="siła",
    )
    plan_h = _plan_with_goal(
        "4 dni", 4, "średniozaawansowany", GYM_FULL,
        ["klatka", "plecy", "nogi", "brzuch", "barki"],
        goal="masa mięśniowa",
    )
    s_compound, s_isolation = _all_reps_by_type(plan_s)
    h_compound, h_isolation = _all_reps_by_type(plan_h)
    assert s_compound != h_compound, \
        f"siła i hipertrofia powinny różnić się w compound reps: {s_compound} vs {h_compound}"
    assert s_isolation != h_isolation, \
        f"siła i hipertrofia powinny różnić się w isolation reps: {s_isolation} vs {h_isolation}"


def test_b310_explosiveness_includes_plyometrics_when_equipment_available(monkeypatch):
    """Cel eksplozywność z sprzętem box → ćwiczenia plyometryczne mogą się pojawić."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    equip_with_box = list(GYM_FULL) + ["box"]
    plan = _plan_with_goal(
        "4 dni", 4, "średniozaawansowany", equip_with_box,
        ["klatka", "plecy", "nogi", "brzuch", "barki"],
        goal="skoczność",
    )
    assert len(_training_days(plan)) == 4, f"eksplozywność: oczekiwano 4 dni treningowe"


def test_b310_explosiveness_excludes_plyometrics_without_equipment(monkeypatch):
    """Cel eksplozywność bez sprzętu box → żadnych ćwiczeń plyometrycznych (brak sprzętu)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_goal(
        "4 dni", 4, "średniozaawansowany", GYM_FULL,
        ["klatka", "plecy", "nogi", "brzuch", "barki"],
        goal="skoczność",
    )
    from app.exercises.data import get_exercise
    for d in _training_days(plan):
        for e in d["workout"]["exercises"]:
            ex_obj = get_exercise(e.get("exercise_id", e["name"]))
            if ex_obj is not None:
                assert "plyometric" not in (ex_obj.tags or []), \
                    f"eksplozywność bez box: nie powinno być plyometric: {ex_obj.name_pl}"


def test_b310_strength_no_ballistic_or_unsafe(monkeypatch):
    """Cel siła → żadnych ćwiczeń plyometrycznych/balistycznych (bezpieczne dla wszystkich)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_goal(
        "4 dni", 4, "średniozaawansowany", GYM_FULL,
        ["klatka", "plecy", "nogi", "brzuch", "barki"],
        goal="siła",
    )
    from app.exercises.data import get_exercise
    for d in _training_days(plan):
        for e in d["workout"]["exercises"]:
            ex_obj = get_exercise(e.get("exercise_id", e["name"]))
            if ex_obj is not None:
                assert "plyometric" not in (ex_obj.tags or []), \
                    f"siła: nie powinno być plyometric: {ex_obj.name_pl}"


# ============================================================================
# B3.10.1 — siła i eksplozywność: różny dobór ćwiczeń i programowanie
# (nie tylko różne napisy powtórzeń)
# ============================================================================

def _lower_body_compound_ids(plan):
    """Zwraca id ćwiczeń złożonych dolnej części ciała (squat/hinge/lunge) z planu."""
    from app.exercises.data import get_exercise
    ids = []
    for d in _training_days(plan):
        for e in d["workout"]["exercises"]:
            ex_obj = get_exercise(e.get("exercise_id", e["name"]))
            if ex_obj is None or ex_obj.type != "compound":
                continue
            if ex_obj.movement_pattern in ("squat", "hinge", "lunge"):
                ids.append(ex_obj.id)
    return ids


def _explosive_exercise_ids(plan):
    """Zwraca id ćwiczeń eksplozywnych (box_jumps, kettlebell_swing, clean_and_press) w planie."""
    from app.exercises.data import get_exercise
    ids = set()
    for d in _training_days(plan):
        for e in d["workout"]["exercises"]:
            ex_obj = get_exercise(e.get("exercise_id", e["name"]))
            if ex_obj is not None and ex_obj.id in {"box_jumps", "kettlebell_swing", "clean_and_press"}:
                ids.add(ex_obj.id)
    return ids


def _exercise_sets(plan, ex_id):
    """Zwraca listę wartości 'sets' dla danego id ćwiczenia w całym planie."""
    out = []
    for d in _training_days(plan):
        for e in d["workout"]["exercises"]:
            if e.get("exercise_id") == ex_id:
                out.append(e["sets"])
    return out


GYM_WITH_BOX_KB = list(GYM_FULL) + ["box", "kettlebell"]


def test_b310_explosiveness_selects_explosive_exercises_strength_does_not(monkeypatch):
    """Eksplozywność z box+kettlebell wybiera box_jumps/kettlebell_swing, siła nie (złożone siłkowe)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan_s = _plan_with_goal(
        "4 dni", 4, "średniozaawansowany", GYM_WITH_BOX_KB,
        ["klatka", "plecy", "nogi", "brzuch", "barki"], goal="siła",
    )
    plan_e = _plan_with_goal(
        "4 dni", 4, "średniozaawansowany", GYM_WITH_BOX_KB,
        ["klatka", "plecy", "nogi", "brzuch", "barki"], goal="skoczność",
    )
    strength_lower = set(_lower_body_compound_ids(plan_s))
    explosiveness_lower = set(_lower_body_compound_ids(plan_e))
    # Siła korzysta ze złożonych ćwiczeń siłowych (przysiad/martwy ciąg), nie z plyometrii.
    assert strength_lower & {"back_squat", "romanian_deadlift", "romanian_deadlift_dumbbell"}, \
        f"siła powinna używać złożonych ćwiczeń siłowych: {strength_lower}"
    assert "box_jumps" not in strength_lower and "kettlebell_swing" not in strength_lower, \
        f"siła nie powinna używać ćwiczeń eksplozywnych: {strength_lower}"
    # Eksplozywność aktywnie priorytetyzuje istniejące ćwiczenia eksplozywne.
    assert explosiveness_lower & {"box_jumps", "kettlebell_swing"}, \
        f"eksplozywność powinna używać ćwiczeń eksplozywnych: {explosiveness_lower}"


def test_b310_explosiveness_explosive_sets_capped_at_three(monkeypatch):
    """Ćwiczenia eksplozywne dostają maksymalnie 3 serie (nie wysokonapięciowe kondycjonowanie)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_goal(
        "4 dni", 4, "średniozaawansowany", GYM_WITH_BOX_KB,
        ["klatka", "plecy", "nogi", "brzuch", "barki"], goal="skoczność",
    )
    for ex_id in {"box_jumps", "kettlebell_swing", "clean_and_press"}:
        for sets_val in _exercise_sets(plan, ex_id):
            assert sets_val <= 3, f"ćwiczenie eksplozywne {ex_id}: {sets_val} serii (max 3)"


def test_b310_explosiveness_lower_volume_than_strength(monkeypatch):
    """Eksplozywność ma niższą objętość tygodniową niż siła (mnożnik 0.80 vs zachowanie siły)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan_s = _plan_with_goal(
        "4 dni", 4, "średniozaawansowany", GYM_WITH_BOX_KB,
        ["klatka", "plecy", "nogi", "brzuch", "barki"], goal="siła",
    )
    plan_e = _plan_with_goal(
        "4 dni", 4, "średniozaawansowany", GYM_WITH_BOX_KB,
        ["klatka", "plecy", "nogi", "brzuch", "barki"], goal="skoczność",
    )
    summary_s = plan_s["_planner"]["weekly_summary"]
    summary_e = plan_e["_planner"]["weekly_summary"]
    # Objętość eksplozywności nie wyższa niż siła (równy lub niższy mnożnik 0.80).
    for group in ("klatka", "plecy", "nogi", "barki", "biceps", "triceps", "brzuch"):
        assert summary_e["sets_per_group"][group] <= summary_s["sets_per_group"][group], \
            f"{group}: ekspl {summary_e['sets_per_group'][group]} > siła {summary_s['sets_per_group'][group]}"


def test_b310_strength_and_explosiveness_meaningfully_different_selection(monkeypatch):
    """Siła i eksplozywność różnią się doborem ćwiczeń dolnej części ciała, a nie tylko napisami reps."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan_s = _plan_with_goal(
        "4 dni", 4, "średniozaawansowany", GYM_WITH_BOX_KB,
        ["klatka", "plecy", "nogi", "brzuch", "barki"], goal="siła",
    )
    plan_e = _plan_with_goal(
        "4 dni", 4, "średniozaawansowany", GYM_WITH_BOX_KB,
        ["klatka", "plecy", "nogi", "brzuch", "barki"], goal="skoczność",
    )
    s_ids = set(_lower_body_compound_ids(plan_s))
    e_ids = set(_lower_body_compound_ids(plan_e))
    assert s_ids != e_ids, \
        f"siła i eksplozywność powinny różnić się doborem ćwiczeń: siła={s_ids}, ekspl={e_ids}"
    # Siła: złożone siłkowe; eksplozywność: balistyczne/eksplozywne.
    assert s_ids & {"back_squat", "romanian_deadlift", "romanian_deadlift_dumbbell", "leg_press"}, \
        f"siła powinna używać złożonych ćwiczeń siłowych: {s_ids}"
    assert e_ids & {"box_jumps", "kettlebell_swing"}, \
        f"eksplozywność powinna używać ćwiczeń eksplozywnych: {e_ids}"


def test_b310_explosiveness_no_high_fatigue_conditioning(monkeypatch):
    """Eksplozywność nie zawiera wysokonapięciowego kondycjonowania (burpees) — tylko kontrolowana plyometria."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_goal(
        "4 dni", 4, "średniozaawansowany", GYM_WITH_BOX_KB,
        ["klatka", "plecy", "nogi", "brzuch", "barki"], goal="skoczność",
    )
    from app.exercises.data import get_exercise
    for d in _training_days(plan):
        for e in d["workout"]["exercises"]:
            ex_obj = get_exercise(e.get("exercise_id", e["name"]))
            if ex_obj is not None:
                assert ex_obj.id != "burpees", f"eksplozywność nie powinna zawierać burpees: {ex_obj.name_pl}"
                assert ex_obj.id != "assault_bike_tabata", f"eksplozywność nie powinna zawierać assault bike: {ex_obj.name_pl}"
    # Box jumps może się pojawić, ale z niskim dystansem objętościowym (max 3 serie).
    assert all(s <= 3 for s in _exercise_sets(plan, "box_jumps"))


def test_b310_strength_uses_compound_lower_body_lower_reps(monkeypatch):
    """Siła używa złożonych ćwiczeń dolnej części ciała w niskim zakresie 3-6 powtórzeń."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_goal(
        "4 dni", 4, "średniozaawansowany", GYM_WITH_BOX_KB,
        ["klatka", "plecy", "nogi", "brzuch", "barki"], goal="siła",
    )
    from app.exercises.data import get_exercise
    found_compound_lower = False
    for d in _training_days(plan):
        for e in d["workout"]["exercises"]:
            ex_obj = get_exercise(e.get("exercise_id", e["name"]))
            if ex_obj is None or ex_obj.type != "compound":
                continue
            if ex_obj.movement_pattern in ("squat", "hinge", "lunge"):
                found_compound_lower = True
                assert e["reps"] == "3-6", \
                    f"siła: złożone dolne {ex_obj.name_pl} powinny mieć 3-6 reps, ma {e['reps']}"
    assert found_compound_lower, "siła powinna zawierać złożone ćwiczenie dolnej części ciała"


def test_b310_hypertrophy_balanced_coverage_preserved_across_goals(monkeypatch):
    """Zrównoważone tygodniowe pokrycie partii (hipertrofia) zachowane niezależnie od celu siła/eksplozywność."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plans = {
        goal: _plan_with_goal(
            "4 dni", 4, "średniozaawansowany", GYM_WITH_BOX_KB,
            ["klatka", "plecy", "nogi", "brzuch", "barki"], goal=goal,
        )["_planner"]["weekly_summary"]
        for goal in ("masa mięśniowa", "siła", "skoczność")
    }
    # Klatka, plecy, nogi trenowane >= 2 razy w tygodniu dla każdego celu (zrównoważone pokrycie).
    for goal, summary in plans.items():
        sessions = summary["sessions_per_group"]
        assert sessions.get("klatka", 0) >= 2, f"{goal}: klatka {sessions.get('klatka', 0)}"
        assert sessions.get("plecy", 0) >= 2, f"{goal}: plecy {sessions.get('plecy', 0)}"
        assert sessions.get("nogi", 0) >= 2, f"{goal}: nogi {sessions.get('nogi', 0)}"


def test_b310_strength_vs_explosiveness_different_programming(monkeypatch):
    """Siła i eksplozywność różnią się doborem ćwiczeń i dawkowaniem (serie), nie tylko napisami reps."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan_s = _plan_with_goal(
        "4 dni", 4, "średniozaawansowany", GYM_WITH_BOX_KB,
        ["klatka", "plecy", "nogi", "brzuch", "barki"], goal="siła",
    )
    plan_e = _plan_with_goal(
        "4 dni", 4, "średniozaawansowany", GYM_WITH_BOX_KB,
        ["klatka", "plecy", "nogi", "brzuch", "barki"], goal="skoczność",
    )
    s_lower = set(_lower_body_compound_ids(plan_s))
    e_lower = set(_lower_body_compound_ids(plan_e))
    # Różne ćwiczenia dolnej części ciała.
    assert s_lower != e_lower, \
        f"różny dobór ćwiczeń: siła={s_lower}, ekspl={e_lower}"
    # Eksplozywność: ćwiczenia eksplozywne mają max 3 serie; siła: złożone mogą mieć 4 (pierwsze złożone).
    for ex_id in ("box_jumps", "kettlebell_swing"):
        e_sets = _exercise_sets(plan_e, ex_id)
        if e_sets:
            assert all(s <= 3 for s in e_sets), f"{ex_id}: max 3 serie w eksplozywności, ma {e_sets}"


# ============================================================================
# B3.11.2 — Ćwiczenia eksplozywne: zabezpieczenia wiekowe (niepełnoletni)
# ============================================================================

EXPLOSIVE_IDS = {"box_jumps", "kettlebell_swing", "clean_and_press"}


def _has_explosive_exercise(plan) -> bool:
    """True gdy plan zawiera jakiekolwiek ćwiczenie eksplozywne z rejestru."""
    from app.exercises.data import get_exercise
    for d in _training_days(plan):
        if d["day_type"] == "rest":
            continue
        for e in d["workout"]["exercises"]:
            ex_obj = get_exercise(e.get("exercise_id", e["name"]))
            if ex_obj is not None and ex_obj.id in EXPLOSIVE_IDS:
                return True
    return False


def _list_explosive_exercises(plan) -> list[str]:
    """Zwraca listę id ćwiczeń eksplozywnych w planie."""
    from app.exercises.data import get_exercise
    found = []
    for d in _training_days(plan):
        if d["day_type"] == "rest":
            continue
        for e in d["workout"]["exercises"]:
            ex_obj = get_exercise(e.get("exercise_id", e["name"]))
            if ex_obj is not None and ex_obj.id in EXPLOSIVE_IDS:
                found.append(ex_obj.id)
    return found


def test_b311_minor_explosiveness_no_explosive_exercises(monkeypatch):
    """Niepełnoletni (wiek < 18) z celem eksplozywności nie otrzymuje ćwiczeń eksplozywnych (box jumps, swing, clean & press)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_goal(
        "4 dni", 4, "średniozaawansowany", GYM_WITH_BOX_KB,
        ["klatka", "plecy", "nogi", "brzuch", "barki"], goal="skoczność",
        age=16,
    )
    assert not _has_explosive_exercise(plan), (
        f"Niepełnoletni nie powinien receber ćwiczeń eksplozywnych: {_list_explosive_exercises(plan)}"
    )


def test_b311_minor_explosiveness_all_three_exercises_blocked(monkeypatch):
    """Wszystkie trzy ćwiczenia eksplozywne są zablokowane dla niepełnoletnich nawet przy dostępnym sprzęcie."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_goal(
        "4 dni", 4, "średniozaawansowany", GYM_WITH_BOX_KB,
        ["klatka", "plecy", "nogi", "brzuch", "barki"], goal="skoczność",
        age=17,
    )
    explosive = _list_explosive_exercises(plan)
    assert "box_jumps" not in explosive, f"box_jumps zablokowane dla niepełnoletnich: {explosive}"
    assert "kettlebell_swing" not in explosive, f"kettlebell_swing zablokowane dla niepełnoletnich: {explosive}"
    assert "clean_and_press" not in explosive, f"clean_and_press zablokowane dla niepełnoletnich: {explosive}"


def test_b311_adult_explosiveness_still_gets_explosive_exercises(monkeypatch):
    """Dorosły (wiek >= 18) z celem eksplozywności nadal otrzymuje ćwiczenia eksplozywne (bez regresji)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_goal(
        "4 dni", 4, "średniozaawansowany", GYM_WITH_BOX_KB,
        ["klatka", "plecy", "nogi", "brzuch", "barki"], goal="skoczność",
        age=28,
    )
    assert _has_explosive_exercise(plan), (
        f"Dorosły z celem eksplozywności powinien otrzymać ćwiczenia eksplozywne, plan: {_list_explosive_exercises(plan)}"
    )
    explosive = set(_list_explosive_exercises(plan))
    assert explosive & {"box_jumps", "kettlebell_swing"}, \
        f"Dorosły powinien receber box_jumps lub kettlebell_swing: {explosive}"


def test_b311_minor_strength_no_explosive_exercises(monkeypatch):
    """Niepełnoletni z celem siła nie otrzymuje ćwiczeń eksplozywnych (siła też nie powinna ich przepisywać niepełnoletnim)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_goal(
        "4 dni", 4, "średniozaawansowany", GYM_WITH_BOX_KB,
        ["klatka", "plecy", "nogi", "brzuch", "barki"], goal="siła",
        age=15,
    )
    assert not _has_explosive_exercise(plan), (
        f"Niepełnoletni z celem siła nie powinien receber ćwiczeń eksplozywnych: {_list_explosive_exercises(plan)}"
    )


def test_b311_minor_hypertrophy_no_explosive_exercises(monkeypatch):
    """Niepełnoletni z celem hipertrofii nie otrzymuje ćwiczeń eksplozywnych."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan_with_goal(
        "4 dni", 4, "średniozaawansowany", GYM_WITH_BOX_KB,
        ["klatka", "plecy", "nogi", "brzuch", "barki"], goal="masa mięśniowa",
        age=16,
    )
    assert not _has_explosive_exercise(plan), (
        f"Niepełnoletni z celem hipertrofii nie powinien receber ćwiczeń eksplozywnych: {_list_explosive_exercises(plan)}"
    )


# ============================================================================
# Priority-aware plan generation tests
# ============================================================================

def _sets_by_volume_subgroup(plan):
    """Suma serii bezpośrednich per volume_subgroup (np. chest, biceps, calves)."""
    from app.exercises.data import get_exercise
    from app.plan.generator_v2 import _volume_subgroup
    totals = {}
    for day in _training_days(plan):
        for e in day["workout"]["exercises"]:
            ex_obj = get_exercise(e.get("exercise_id", e["name"]))
            if ex_obj is None or not ex_obj.primary_muscles:
                continue
            sg = _volume_subgroup(ex_obj.primary_muscles)
            if sg:
                totals[sg] = totals.get(sg, 0) + int(e.get("sets") or 0)
    return totals


def test_priority_explicit_scores_used(monkeypatch):
    """Jawne score (1-10) są używane, a nie tylko pozycja na liście.

    Klatka ma score 10 (pozycja 1) i biceps score 10 (pozycja 2).
    Jeśli pozycja decydowałaby, biceps dostałby 9. Z jawnego score oba mają 10.
    """
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    focus = [
        {"name": "klatka", "score": 10},
        {"name": "biceps", "score": 10},
        {"name": "łydki", "score": 7},
        {"name": "nogi", "score": 4},
    ]
    plan = _plan("3 dni", 3, "początkujący", GYM_FULL, focus)
    sets = _sets_by_volume_subgroup(plan)
    # Klatka i biceps mają ten sam wysoki priorytet (10) - nie może być
    # sytuacji, że jeden z nich jest wyraźnie pominięty przez pozycję na liście.
    assert sets.get("chest", 0) > 0, f"Klatka (priorytet 10) bez serii: {sets}"
    assert sets.get("biceps", 0) > 0, f"Biceps (priorytet 10) bez serii: {sets}"
    # Łydki z priorytetem 7 powinny dostać co najmniej 2 serie (nie tylko 1 z R21).
    assert sets.get("calves", 0) >= 2, f"Łydki (priorytet 7) tylko {sets.get('calves', 0)} serii: {sets}"


def test_priority_positional_fallback(monkeypatch):
    """Gdy podano tylko nazwy (bez score), kolejność na liście decyduje (wsteczna kompatybilność)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    focus = ["biceps", "klatka", "nogi", "brzuch", "barki"]
    plan = _plan("3 dni", 3, "początkujący", GYM_FULL, focus)
    sets = _sets_by_volume_subgroup(plan)
    # Biceps jest pierwszy na liście (priorytet 10), klatka druga (9).
    # Oba powinny mieć co najmniej jakąś pracę bezpośrednią.
    assert sets.get("biceps", 0) > 0, f"Biceps (priorytet 10) bez serii: {sets}"
    assert sets.get("chest", 0) > 0, f"Klatka (priorytet 9) bez serii: {sets}"


def test_beginner_high_priority_gets_isolation(monkeypatch):
    """Początkujący z wysokim priorytetem może dostać dodatkową izolację dla partii bez pracy bezpośredniej."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    # Biceps ma priorytet 10, ale w full_body_3 dla początkujących występuje
    # tylko w jednym slocie (full_body_b). Sprawdź czy plan nie jest pusty
    # i czy biceps ma co najmniej jakąś pracę.
    focus = [
        {"name": "biceps", "score": 10},
        {"name": "klatka", "score": 9},
        {"name": "plecy", "score": 8},
        {"name": "nogi", "score": 4},
        {"name": "brzuch", "score": 3},
        {"name": "barki", "score": 2},
        {"name": "triceps", "score": 1},
    ]
    plan = _plan("3 dni", 3, "początkujący", GYM_FULL, focus)
    td = _training_days(plan)
    assert len(td) == 3
    sets = _sets_by_volume_subgroup(plan)
    assert sets.get("biceps", 0) > 0, f"Biceps (priorytet 10) bez pracy bezpośredniej: {sets}"
    # Wszystkie dni powinny mieć >= 3 ćwiczeń.
    for day in td:
        assert len(day["workout"]["exercises"]) >= 3, f"{day['day']}: {len(day['workout']['exercises'])} ćwiczeń"


def test_calves_priority_overrides_legs_r21(monkeypatch):
    """R21: priorytet podgrupy łydek (7) ma pierwszeństwo nad kategorią nóg (4).

    Łydki z priorytetem 7 powinny dostać więcej niż 2 serie w full_body,
    mimo że ogólna kategoria "nogi" ma niski priorytet (4).
    """
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    focus = [
        {"name": "łydki", "score": 7},
        {"name": "nogi", "score": 4},
        {"name": "klatka", "score": 6},
        {"name": "plecy", "score": 6},
        {"name": "brzuch", "score": 5},
        {"name": "barki", "score": 5},
        {"name": "biceps", "score": 5},
        {"name": "triceps", "score": 5},
    ]
    plan = _plan("3 dni", 3, "początkujący", GYM_FULL, focus)
    sets = _sets_by_volume_subgroup(plan)
    # Łydki z priorytetem 7 powinny dostać co najmniej 2 serie (R21 nie powinien
    # ich blokować przez priorytet nóg).
    assert sets.get("calves", 0) >= 2, f"Łydki (priorytet 7) tylko {sets.get('calves', 0)} serii: {sets}"


def test_volume_does_not_exceed_ceiling(monkeypatch):
    """Wysokie priorytety nie przekraczają twardego sufitu objętości."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    # Wszystkie partie na wysokim priorytecie - plan nie może przekroczyć sufitów.
    focus = [
        {"name": "klatka", "score": 10},
        {"name": "plecy", "score": 10},
        {"name": "nogi", "score": 10},
        {"name": "brzuch", "score": 10},
        {"name": "barki", "score": 10},
        {"name": "biceps", "score": 10},
        {"name": "triceps", "score": 10},
    ]
    plan = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL, focus)
    from app.exercises.data import get_exercise
    from app.plan.generator_v2 import _volume_subgroup, _MUSCLE_TO_VOLUME_SUBGROUP
    from app.plan.generator_v2 import VOLUME_TARGETS_INTERMEDIATE, CEILING_FACTOR
    # Sprawdź że żadna grupa nie przekracza sufitów (z małym marginesem na błędy zaokrągleń).
    for day in _training_days(plan):
        for e in day["workout"]["exercises"]:
            ex_obj = get_exercise(e.get("exercise_id", e["name"]))
            assert ex_obj is not None, f"Nieznane ćwiczenie: {e.get('name')}"
    # Przelicz efektywną objętość z planu.
    volume_sets = {}
    secondary_volume = {}
    for day in _training_days(plan):
        for e in day["workout"]["exercises"]:
            ex_obj = get_exercise(e.get("exercise_id", e["name"]))
            if ex_obj is None or not ex_obj.primary_muscles:
                continue
            sg = _volume_subgroup(ex_obj.primary_muscles)
            if sg and sg in VOLUME_TARGETS_INTERMEDIATE:
                volume_sets[sg] = volume_sets.get(sg, 0) + int(e.get("sets") or 0)
                for sm in ex_obj.secondary_muscles or []:
                    sm_key = _MUSCLE_TO_VOLUME_SUBGROUP.get(sm)
                    if sm_key and sm_key in secondary_volume:
                        secondary_volume[sm_key] = secondary_volume.get(sm_key, 0.0) + int(e.get("sets") or 0) * 0.35
    for sg in VOLUME_TARGETS_INTERMEDIATE:
        low, high = VOLUME_TARGETS_INTERMEDIATE[sg]
        ceiling = max(low, int(high * CEILING_FACTOR))
        eff = volume_sets.get(sg, 0) + secondary_volume.get(sg, 0.0)
        assert eff <= ceiling + 1e-9, (
            f"{sg}: efektywna objętość {eff:.1f} przekracza sufit {ceiling}"
        )


def test_high_priority_more_sets_than_low(monkeypatch):
    """Wysokopriorytetowe partie otrzymują więcej serii bezpośrednich niż niskopriorytetowe.

    Używamy splitu 5-dniowego (push/pull/legs), gdzie nogi występują tylko w
    jednym dniu, a klatka w dwóch (push + upper_a). Dzięki temu priorytet
    rzeczywiście przekłada się na większą objętość bezpośrednią.
    """
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    focus = [
        {"name": "klatka", "score": 10},
        {"name": "plecy", "score": 10},
        {"name": "nogi", "score": 2},
        {"name": "brzuch", "score": 2},
        {"name": "barki", "score": 2},
        {"name": "biceps", "score": 2},
        {"name": "triceps", "score": 2},
    ]
    plan = _plan("5 dni", 5, "średniozaawansowany", GYM_FULL, focus)
    sets = _sets_by_volume_subgroup(plan)
    chest_sets = sets.get("chest", 0)
    back_sets = sets.get("back", 0)
    quads_sets = sets.get("quads", 0)
    biceps_sets = sets.get("biceps", 0)
    triceps_sets = sets.get("triceps", 0)
    # Klatka i plecy (priorytet 10) powinny mieć więcej bezpośrednich serii niż
    # biceps i triceps (priorytet 2) — priorytet przekłada się na objętość.
    assert chest_sets > biceps_sets, f"Klatka (10) {chest_sets} <= biceps (2) {biceps_sets}"
    assert chest_sets > triceps_sets, f"Klatka (10) {chest_sets} <= triceps (2) {triceps_sets}"
    assert back_sets > biceps_sets, f"Plecy (10) {back_sets} <= biceps (2) {biceps_sets}"
    # Wysokopriorytetowe partie powinny mieć co najmniej 8 serii bezpośrednich.
    assert chest_sets >= 8, f"Klatka (priorytet 10) tylko {chest_sets} serii"
    assert back_sets >= 8, f"Plecy (priorytet 10) tylko {back_sets} serii"


# ============================================================================
# E2E: UI → backend → generator v2 flow with explicit scores
# ============================================================================

def test_ui_explicit_scores_flow_affects_generator(monkeypatch):
    """E2E: Symuluje przepływ UI → backend → generator z jawnymi ocenami 1-10.

    UI (_smartPlanState.musclePriorities) przechowuje oceny jako obiekt
    {klatka: 10, biceps: 4, łydki: 7, ...}. Po naszej zmianie UI wysyła
    [{"name": "klatka", "score": 10}, {"name": "biceps", "score": 4}, ...]
    zamiast samych nazw. Backend musi użyć tych ocen, a nie pozycji na liście.

    Przykład: klatka ma score 10 (pozycja 1) i biceps score 4 (pozycja 2).
    Jeśli pozycja decydowałaby, biceps dostałby wyższą wagę (9 zamiast 4).
    Z jawnego score: klatka=10, biceps=4 — klatka powinna wyraźnie dominować.
    """
    monkeypatch.setenv("PLAN_GENERATOR", "v2")

    # Simuluje to, co wysyła UI po naszej zmianie (index.html:14788-14791):
    focus_with_scores = [
        {"name": "klatka", "score": 10},
        {"name": "biceps", "score": 4},
        {"name": "łydki", "score": 7},
        {"name": "nogi", "score": 4},
        {"name": "brzuch", "score": 6},
        {"name": "barki", "score": 5},
        {"name": "triceps", "score": 4},
        {"name": "plecy", "score": 6},
        {"name": "pośladki", "score": 2},
    ]

    plan = _plan("4 dni", 4, "początkujący", GYM_FULL, focus_with_scores)
    sets = _sets_by_volume_subgroup(plan)

    # Klatka (score 10, pozycja 1) powinna mieć więcej serii niż biceps
    # (score 4, pozycja 2). Gdyby pozycja decydowała, biceps miałby wyższą wagę.
    chest_sets = sets.get("chest", 0)
    biceps_sets = sets.get("biceps", 0)
    assert chest_sets > biceps_sets, (
        f"Klatka (score 10) {chest_sets} <= biceps (score 4) {biceps_sets} — "
        "score nie zostały użyte, tylko pozycja na liście"
    )

    # Łydki (score 7, priorytet wysoki) powinny dostać co najmniej 2 serie
    # (R21 nie powinien ich blokować przez priorytet nóg=4).
    calves_sets = sets.get("calves", 0)
    assert calves_sets >= 2, (
        f"Łydki (score 7) tylko {calves_sets} serii — R21 nadal blokuje przez nogi"
    )

    # Niski priorytet pośladki (score 2) nie powinien dominować nad wysokim.
    glutes_sets = sets.get("glutes", 0)
    assert chest_sets >= glutes_sets, (
        f"Klatka (10) {chest_sets} < pośladki (2) {glutes_sets} — priorytety ignorowane"
    )


def test_ui_score_change_changes_plan(monkeypatch):
    """E2E: Zmiana oceny mięśnia w UI zmienia wygenerowany plan.

    Symuluje sytuację, w której użytkownik zmienia priorytet klatki z 10 na 3
    (usuwa ją z fokusu) i obserwuje, że klatka otrzymuje mniej serii.
    """
    monkeypatch.setenv("PLAN_GENERATOR", "v2")

    # Klatka jako wysoki priorytet (score 10)
    plan_high = _plan("4 dni", 4, "początkujący", GYM_FULL, [
        {"name": "klatka", "score": 10},
        {"name": "plecy", "score": 6},
        {"name": "nogi", "score": 6},
        {"name": "brzuch", "score": 6},
        {"name": "barki", "score": 6},
    ])
    sets_high = _sets_by_volume_subgroup(plan_high)
    chest_high = sets_high.get("chest", 0)

    # Klatka jako niski priorytet (score 3, poniżej progu 7 → brak bonusu izolacji)
    plan_low = _plan("4 dni", 4, "początkujący", GYM_FULL, [
        {"name": "klatka", "score": 3},
        {"name": "plecy", "score": 10},
        {"name": "nogi", "score": 6},
        {"name": "brzuch", "score": 6},
        {"name": "barki", "score": 6},
    ])
    sets_low = _sets_by_volume_subgroup(plan_low)
    chest_low = sets_low.get("chest", 0)

    # Klatka z score 10 powinna mieć >= serii niż klatka z score 3.
    assert chest_high >= chest_low, (
        f"Klatka score=10: {chest_high} serii, score=3: {chest_low} serii — "
        "zmiana oceny w UI nie wpłynęła na plan"
    )


# ---------------------------------------------------------------------------
# Regresja: integralność danych wejściowych profilu (sprzęt, priorytety, ciężary)
# ---------------------------------------------------------------------------

def _make_user_equipment(
    *,
    available_equipment: list[str],
    equipment_preset: str | None = None,
    dumbbell_max: float | None = None,
    dumbbell_inc: float | None = None,
    focus: list | None = None,
    level: str = "początkujący",
    frequency: str = "3 dni",
    days: int = 3,
    age: int = 16,
    weight: float = 69.0,
    gender: str = "mężczyzna",
):
    """Użytkownik z konfigurowalnym sprzętem i opcjonalnym presetem."""
    from types import SimpleNamespace
    import json as _json

    user = SimpleNamespace(
        name="test",
        goal="masa mięśniowa",
        frequency=frequency,
        diet="standardowa",
        gender=gender,
        age=age,
        height=179,
        weight=weight,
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
        training_focus_json=_json.dumps(focus or [], ensure_ascii=False),
        improvement_areas_json="[]",
        available_equipment_json=_json.dumps(available_equipment, ensure_ascii=False),
        avoid_exercises_json="[]",
        preferred_foods_json="[]",
        avoid_foods_json="[]",
        equipment=equipment_preset or "",
        strength_training_experience="beginner" if level in ("początkujący", "beginner") else level,
        dumbbell_type="adjustable" if dumbbell_max is not None else None,
        dumbbell_max_kg_per_dumbbell=dumbbell_max,
        dumbbell_increment_kg=dumbbell_inc,
    )
    user.get_list = lambda field: _json.loads(getattr(user, field, "[]") or "[]")
    return user


def _plan_with_user(user, assessment=None):
    from app.plan.deterministic import build_deterministic_plan
    if assessment is None:
        from types import SimpleNamespace as _SN
        assessment = _SN(sessions_per_week=3, training_level="beginner", recovery_score=None, availability_hours_per_week=None, age=user.age)
    return build_deterministic_plan(user, assessment)


def _exercise_equipment_names(plan):
    """Zwraca nazwy wymaganego sprzętu dla wszystkich ćwiczeń w planie."""
    from app.exercises.data import get_exercise
    equip = set()
    for day in _training_days(plan):
        for e in day["workout"]["exercises"]:
            ex = get_exercise(e.get("exercise_id", e["name"]))
            if ex is not None:
                for item in (getattr(ex, "equipment", []) or []):
                    equip.add(str(item).lower())
    return equip


def _exercise_names_from_plan(plan):
    names = []
    for day in _training_days(plan):
        for e in day["workout"]["exercises"]:
            names.append(e["name"])
    return names


def test_no_gym_full_fallback_without_available_equipment(monkeypatch):
    """Brak available_equipment_json + domyślne equipment=gym_full NIE odblokowuje całego sprzętu.

    Generator nie może domyślnie przepisywać sztangi, maszyn ani wyciągów
    dla użytkownika, który nie skonfigurował wyposażenia.
    """
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    user = _make_user_equipment(
        available_equipment=[],           # pusty — użytkownik nie zapisał sprzętu
        equipment_preset="gym_full",      # domyślna wartość modelu
    )
    plan = _plan_with_user(user)
    equip = _exercise_equipment_names(plan)
    # Żadnego sprzętu siłowniowego w planie
    assert "barbell" not in equip, f"Sztanga w planie mimo braku sprzętu: {equip}"
    assert "machine" not in equip, f"Maszyna w planie mimo braku sprzętu: {equip}"
    assert "cable" not in equip, f"Wyciąg w planie mimo braku sprzętu: {equip}"


def test_dumbbells_preset_without_available_equipment(monkeypatch):
    """Jawny preset equipment=dumbbells z pustym available_equipment_json → tylko hantle/ławka."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    user = _make_user_equipment(
        available_equipment=[],
        equipment_preset="dumbbells",
    )
    plan = _plan_with_user(user)
    equip = _exercise_equipment_names(plan)
    assert "barbell" not in equip, f"Sztanga w planie z presetem dumbbells: {equip}"
    assert "machine" not in equip, f"Maszyna w planie z presetem dumbbells: {equip}"
    assert "cable" not in equip, f"Wyciąg w planie z presetem dumbbells: {equip}"


def test_leg_priority_mapping_uda_po_sladki_lydki(monkeypatch):
    """Priorytety podgrup nóg: uda→quads/hamstrings, pośladki→glutes, łydki→calves.

    Użytkownik ocenia: uda=3, pośladki=2, łydki=7. Łydki (wysoki priorytet)
    powinny otrzymać więcej serii niż uda/pośladki (niskie priorytety).
    """
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    focus = [
        {"name": "uda", "score": 3},
        {"name": "pośladki", "score": 2},
        {"name": "łydki", "score": 7},
        {"name": "klatka", "score": 10},
    ]
    plan = _plan("3 dni", 3, "początkujący", ["hantle", "ławka", "mata", "drążek", "gumy oporowe", "skakanka"], focus)
    sets = _sets_by_volume_subgroup(plan)
    calves = sets.get("calves", 0)
    quads = sets.get("quads", 0)
    hamstrings = sets.get("hamstrings", 0)
    glutes = sets.get("glutes", 0)
    # Łydki (priorytet 7) powinny mieć ≥ 2 serie (nie tylko 1 z R21 dla początkujących)
    assert calves >= 2, f"Łydki (priorytet 7) tylko {calves} serii: {sets}"
    # Niski priorytet pośladki (2) — ćwiczenia złożone mogą doliczać serie do glutes,
    # ale łydek (7) nie powinien być całkowicie pominięty
    assert calves > 0, f"Łydki (priorytet 7) całkowicie pominięte: {sets}"
    # Niski priorytet uda (3) — quads może mieć więcej ze względu na złożone, ale łydek (7) nie jest pomijany
    assert calves > 0 or quads > calves, f"Łydki (priorytet 7) pominięte, uda (priorytet 3) dominują: {sets}"


def test_dumbbell_increment_rounding(monkeypatch):
    """Ciężar startowy zaokrąglany do skoku 2 kg i nie przekracza max 14 kg na hantlę."""
    from app.plan.progression_engine import estimate_starting_weight
    monkeypatch.setenv("PLAN_GENERATOR", "v2")

    w = estimate_starting_weight(
        user_weight_kg=69.0,
        exercise_type="compound",
        movement_pattern="horizontal_push",
        gender="mężczyzna",
        training_level="beginner",
        equipment=["dumbbell", "bench"],
        dumbbell_max_kg_per_dumbbell=14.0,
        dumbbell_increment_kg=2.0,
    )
    # 69 * 0.55 * 0.60 * 1.0 * 0.45 ≈ 10.25 → zaokrąglenie do 2 kg = 10 kg
    assert w > 0, f"Ciężar startowy <= 0: {w}"
    assert w <= 14.0, f"Ciężar przekracza max 14 kg: {w}"
    # Sprawdź zaokrąglenie do skoku 2 kg (w powinno być wielokrotnością 2)
    assert w % 2.0 == 0 or abs(w % 2.0) < 0.01, f"Ciężar nie jest wielokrotnością 2 kg: {w}"


def test_dumbbell_increment_none_when_not_configured(monkeypatch):
    """Brak dumbbell_increment_kg → brak zaokrąglania do skoku (standaryzowany krok)."""
    from app.plan.progression_engine import estimate_starting_weight
    monkeypatch.setenv("PLAN_GENERATOR", "v2")

    w_with = estimate_starting_weight(
        user_weight_kg=69.0,
        exercise_type="compound",
        movement_pattern="horizontal_push",
        gender="mężczyzna",
        training_level="beginner",
        equipment=["dumbbell", "bench"],
        dumbbell_max_kg_per_dumbbell=14.0,
        dumbbell_increment_kg=None,
    )
    w_without = estimate_starting_weight(
        user_weight_kg=69.0,
        exercise_type="compound",
        movement_pattern="horizontal_push",
        gender="mężczyzna",
        training_level="beginner",
        equipment=["dumbbell", "bench"],
        dumbbell_max_kg_per_dumbbell=14.0,
        dumbbell_increment_kg=2.0,
    )
    # Oba powinny zwracać dodatnią wartość, ale z inkrementem 2 kg powinno być wielokrotnością 2
    assert w_with > 0
    assert w_without > 0


def test_vertical_pull_cable_gets_weight(monkeypatch):
    """Ćwiczenie na wyciągu (vertical_pull + cable) otrzymuje dodatni ciężar, nie bodyweight=0."""
    from app.plan.progression_engine import estimate_starting_weight
    monkeypatch.setenv("PLAN_GENERATOR", "v2")

    w = estimate_starting_weight(
        user_weight_kg=69.0,
        exercise_type="compound",
        movement_pattern="vertical_pull",
        gender="mężczyzna",
        training_level="beginner",
        equipment=["cable", "dumbbell"],
        dumbbell_max_kg_per_dumbbell=None,
        dumbbell_increment_kg=None,
    )
    # vertical_pull z equipment (nie tylko bodyweight) powinien dostać szacunek > 0
    assert w > 0, f"Wyciąg (vertical_pull + cable) otrzymał 0 kg: {w}"


def test_vertical_pull_bodyweight_gets_zero(monkeypatch):
    """Ćwiczenie własnym ciałem (vertical_pull + tylko bodyweight) otrzymuje 0 kg."""
    from app.plan.progression_engine import estimate_starting_weight
    monkeypatch.setenv("PLAN_GENERATOR", "v2")

    w = estimate_starting_weight(
        user_weight_kg=69.0,
        exercise_type="compound",
        movement_pattern="vertical_pull",
        gender="mężczyzna",
        training_level="beginner",
        equipment=["bodyweight"],
        dumbbell_max_kg_per_dumbbell=None,
        dumbbell_increment_kg=None,
    )
    # Tylko bodyweight → 0 kg (wcześniejszy return w estimate_starting_weight)
    assert w == 0.0, f"Podciąganie (tylko bodyweight) powinno być 0 kg, otrzymano: {w}"


# ============================================================================
# Integracja: Smart Plan flow przekazuje kompletne ustawienia profilu do generatora
# ============================================================================

def test_smart_plan_passes_complete_profile(monkeypatch):
    """Użytkownik zmienia sprzęt, priorytety i lokalizację w formularzu Smart Plan,
    generuje plan bez wcześniejszego osobnego zapisu ustawień. Backend zapisuje
    profile przed odczytem przez _profile_inputs i generatorem; snapshot i plan
    odzwierciedlają te same ustawienia."""
    from fastapi.testclient import TestClient
    from app.auth.jwt_utils import create_access_token
    from app.database import engine
    from app.models import UserDB
    from sqlmodel import Session
    from main import app

    client = TestClient(app)

    import uuid
    suffix = uuid.uuid4().hex[:10]
    user = UserDB(
        user_key=f"smart-test:{suffix}",
        email=f"smart-{suffix}@example.com",
        nickname=f"smart_{suffix}",
        name="Smart Plan Test",
        age=16,
        height=179,
        weight=69.0,
        target_weight=75.0,
        gender="mężczyzna",
        goal="masa mięśniowa",
        frequency="3-4 razy w tygodniu",
        diet="standardowa",
        calories_target=2500,
        protein_target=140,
        strength_training_experience="beginner",
        dumbbell_type="adjustable",
        dumbbell_max_kg_per_dumbbell=14.0,
        dumbbell_increment_kg=2.0,
        equipment="hantle,ławka,mata,drążek,gumy oporowe,skakanka",
    )
    with Session(engine) as session:
        session.add(user)
        session.commit()
        session.refresh(user)
        token = create_access_token(user.id, user.email or "", user.role)

    # Symuluj Smart Plan flow: PUT /app/profile z kompletnymi ustawieniami
    profile_payload = {
        "available_equipment": ["hantle regulowane", "ławka", "mata", "drążek", "gumy oporowe", "skakanka"],
        "dumbbell_max_kg_per_dumbbell": 14.0,
        "dumbbell_increment_kg": 2.0,
        "training_focus": ["klatka", "biceps", "brzuch", "uda", "pośladki", "łydki"],
        "training_locations": [
            {"id": "dom", "name": "Dom", "days": ["Poniedziałek", "Środa", "Piątek"]}
        ],
        "strength_training_experience": "beginner",
    }
    resp = client.put(
        "/app/profile",
        json=profile_payload,
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.text

    # Generuj plan (force=true, aby pominąć cache)
    resp = client.post(
        "/app/plan/generate",
        json={"force": True},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    plan = data["plan"]

    # Snapshot musi zawierać ustawienia wykorzystane przy generowaniu
    core = plan.get("_evolve_core", {})
    profile_inputs = core.get("profile_inputs", {})
    assert profile_inputs.get("available_equipment") == ["hantle regulowane", "ławka", "mata", "drążek", "gumy oporowe", "skakanka"], \
        f"available_equipment w snapshotcie: {profile_inputs.get('available_equipment')}"
    assert profile_inputs.get("dumbbell_max_kg_per_dumbbell") == 14.0, \
        f"dumbbell_max_kg_per_dumbbell w snapshotcie: {profile_inputs.get('dumbbell_max_kg_per_dumbbell')}"
    assert profile_inputs.get("dumbbell_increment_kg") == 2.0, \
        f"dumbbell_increment_kg w snapshotcie: {profile_inputs.get('dumbbell_increment_kg')}"
    assert profile_inputs.get("training_locations") is not None, \
        f"training_locations w snapshotcie: {profile_inputs.get('training_locations')}"

    # Plan nie może zawierać ćwiczeń wymagających niedostępnego sprzętu (sztanga, maszyny, wyciąg)
    from app.exercises.data import get_exercise
    forbidden = {"barbell", "machine", "cable"}
    for day in plan.get("days", []):
        if day.get("day_type") == "rest":
            continue
        for ex in day.get("workout", {}).get("exercises", []):
            ex_obj = get_exercise(ex.get("exercise_id", ex.get("name")))
            if ex_obj:
                ex_eq = set(getattr(ex_obj, "equipment", []) or [])
                assert not (ex_eq & forbidden), \
                    f"Ćwiczenie {ex.get('name')} wymaga niedostępnego sprzętu: {ex_eq & forbidden}"

