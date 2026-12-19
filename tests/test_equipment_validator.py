"""Testy walidatora kompatybilności sprzętowej (app.plan.equipment_validator)."""

from __future__ import annotations

import sys

sys.path.insert(0, ".")

import pytest

from app.plan.equipment_validator import (
    EquipmentCompatibilityResult,
    get_exercise_required_equipment,
    is_exercise_compatible,
    normalize_user_equipment,
    plan_equipment_by_day,
    validate_plan_exercises,
)


class _MockUser:
    """Uproszczony mock użytkownika z get_list i atrybutem equipment."""

    def __init__(self, equipment="gym_full", available_equipment=None, **kw):
        self.equipment = equipment
        self._available = available_equipment if available_equipment is not None else []
        self.__dict__.update(kw)

    def get_list(self, field):
        if field == "available_equipment_json":
            return list(self._available)
        value = getattr(self, field, [])
        return list(value) if isinstance(value, list) else []


# ── normalize_user_equipment ──────────────────────────────────────────────


def test_normalize_user_equipment_from_available_json():
    user = _MockUser(available_equipment=["dumbbell", "bench", "bands", "bodyweight"])
    eq = normalize_user_equipment(user)
    assert eq == {"dumbbell", "bench", "bands", "bodyweight"}


def test_normalize_user_equipment_from_preset_dumbbells():
    user = _MockUser(equipment="dumbbells", available_equipment=[])
    eq = normalize_user_equipment(user)
    assert "dumbbell" in eq
    assert "bench" in eq


def test_normalize_user_equipment_from_preset_gym_full():
    user = _MockUser(equipment="gym_full", available_equipment=[])
    eq = normalize_user_equipment(user)
    # gym_full mapuje na: sztanga, hantle, maszyny, wyciąg, ławka, poręcze, siłownia
    # po aliasach: barbell, dumbbell, machine, cable, bench, dip_station (gym odrzucane)
    assert "barbell" in eq
    assert "dumbbell" in eq
    assert "bench" in eq
    assert "gym" not in eq  # "gym" to marker lokalizacji, nie sprzęt


def test_normalize_user_equipment_bodyweight_preset():
    user = _MockUser(equipment="bodyweight", available_equipment=[])
    eq = normalize_user_equipment(user)
    assert eq == set()


def test_normalize_user_equipment_unknown_preset():
    user = _MockUser(equipment="unknown_preset", available_equipment=[])
    eq = normalize_user_equipment(user)
    assert eq == set()


# ── get_exercise_required_equipment ───────────────────────────────────────


def test_get_exercise_required_equipment_barbell():
    req = get_exercise_required_equipment("conventional_deadlift")
    assert req is not None
    assert "barbell" in req


def test_get_exercise_required_equipment_dumbbell():
    req = get_exercise_required_equipment("incline_dumbbell_press")
    assert req is not None
    assert "dumbbell" in req
    assert "bench" in req


def test_get_exercise_required_equipment_bodyweight():
    req = get_exercise_required_equipment("pushups_classic")
    assert req is not None
    assert req == {"bodyweight"}


def test_get_exercise_required_equipment_unknown():
    req = get_exercise_required_equipment("nieznane_cwiczenie_12345")
    assert req is None


# ── is_exercise_compatible ────────────────────────────────────────────────


def test_compatible_dumbbell_exercise_with_dumbbells():
    user = _MockUser(available_equipment=["dumbbell", "bench", "bodyweight"])
    result = is_exercise_compatible(user, "dumbbell_bench_press")
    assert isinstance(result, EquipmentCompatibilityResult)
    assert result.compatible is True
    assert result.missing_equipment == set()


def test_reject_barbell_without_barbell():
    user = _MockUser(available_equipment=["dumbbell", "bench", "bodyweight"])
    result = is_exercise_compatible(user, "conventional_deadlift")
    assert result.compatible is False
    assert "barbell" in result.missing_equipment
    assert result.reason is not None


def test_reject_pullup_without_pullup_bar():
    user = _MockUser(available_equipment=["dumbbell", "bench", "bodyweight"])
    result = is_exercise_compatible(user, "pullup_wide")
    assert result.compatible is False
    assert "pullup_bar" in result.missing_equipment


def test_accept_bodyweight_without_any_equipment():
    user = _MockUser(equipment="bodyweight", available_equipment=[])
    result = is_exercise_compatible(user, "pushups_classic")
    assert result.compatible is True
    assert result.required_equipment == {"bodyweight"}
    assert result.missing_equipment == set()


def test_reject_unknown_exercise():
    user = _MockUser(available_equipment=["dumbbell", "bench", "bodyweight"])
    result = is_exercise_compatible(user, "nieznane_cwiczenie_12345")
    assert result.compatible is False
    assert "nieznane" in result.reason.lower() or "bazie" in result.reason.lower()


def test_reject_custom_exercise_no_metadata():
    user = _MockUser(available_equipment=["dumbbell", "bench", "bodyweight"])
    result = is_exercise_compatible(user, "wlasne_cwiczenie_użytkownika")
    assert result.compatible is False
    assert result.reason is not None


def test_compatible_barbell_with_full_gym():
    user = _MockUser(equipment="gym_full", available_equipment=[])
    result = is_exercise_compatible(user, "conventional_deadlift")
    assert result.compatible is True


# ── validate_plan_exercises ───────────────────────────────────────────────


def test_validate_plan_exercises_mixed():
    user = _MockUser(available_equipment=["dumbbell", "bench", "bodyweight"])
    exercises = [
        {"name": "dumbbell_bench_press", "exercise_key": "dumbbell_bench_press"},
        {"name": "conventional_deadlift", "exercise_key": "conventional_deadlift"},
        {"name": "pushups_classic", "exercise_key": "pushups_classic"},
    ]
    results = validate_plan_exercises(user, exercises)
    assert len(results) == 3
    assert results[0].compatible is True
    assert results[1].compatible is False
    assert results[2].compatible is True


def test_incompatible_exercises_only():
    user = _MockUser(available_equipment=["dumbbell", "bench", "bodyweight"])
    exercises = [
        {"name": "conventional_deadlift", "exercise_key": "conventional_deadlift"},
        {"name": "pullup_wide", "exercise_key": "pullup_wide"},
    ]
    from app.plan.equipment_validator import incompatible_exercises

    bad = incompatible_exercises(user, exercises)
    assert len(bad) == 2
    assert all(not r.compatible for r in bad)


def test_plan_day_equipment_normalizes_location_catalog_ids_like_generator():
    from app.plan.generator_v2 import _equipment_aliases

    location_ids = ["pull-up-bar", "resistance-band", "dumbbells", "bench"]
    assert _equipment_aliases(location_ids) == {"pullup_bar", "bands", "dumbbell", "bench"}
    user = _MockUser(
        equipment="bodyweight",
        available_equipment=["bodyweight"],
        training_locations_json=[{
            "id": "home",
            "equipment": location_ids,
        }],
    )
    plan = {
        "days": [{"day": "Piątek", "day_type": "workout", "locations": [{"id": "home"}]}],
        "_planner": {"day_equipment_map": {
            "Piątek": ["pullup_bar", "bands", "dumbbell", "bench", "barbell"],
        }},
    }

    assert plan_equipment_by_day(user, plan) == {
        "Piątek": {"pullup_bar", "bands", "dumbbell", "bench"},
    }


def test_plan_day_equipment_does_not_leak_between_scheduled_locations():
    user = _MockUser(
        equipment="bodyweight",
        available_equipment=["bodyweight"],
        training_locations_json=[
            {"id": "gym", "equipment": ["dumbbells", "bench"], "days": ["Poniedziałek"]},
            {"id": "home", "equipment": ["bodyweight"], "days": ["Piątek"]},
        ],
    )
    plan = {
        "days": [
            {"day": "Poniedziałek", "day_type": "workout"},
            # Old plan metadata points to the gym, but current profile assigns Friday to home.
            {"day": "Piątek", "day_type": "workout", "locations": [{"id": "gym"}]},
        ],
        "_planner": {"day_equipment_map": {
            "Poniedziałek": ["dumbbell", "bench", "bodyweight"],
            "Piątek": ["dumbbell", "bench", "bodyweight"],
        }},
    }

    result = plan_equipment_by_day(user, plan)

    assert result == {
        "Poniedziałek": {"dumbbell", "bench"},
        "Piątek": {"bodyweight"},
    }
