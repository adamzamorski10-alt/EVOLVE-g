"""Wspólny walidator kompatybilności ćwiczeń ze sprzętem użytkownika.

Jedno źródło prawdy dla walidacji sprzętowej we wszystkich endpointach planu.
Wykorzystuje tę samą mapę presetów i aliasy co generator V2,
aby zachować spójne zachowanie.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.exercises.data import EQUIPMENT, get_exercise, list_exercises
from app.plan.generator_v2 import _equipment_aliases

# Mapa presetów sprzętowych (identyczna z generator_v2.py:1468-1476).
_PRESET_TO_POLISH: dict[str, list[str]] = {
    "gym_full": ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"],
    "gym_free": ["sztanga", "hantle", "ławka", "poręcze"],
    "dumbbells": ["hantle", "ławka"],
    "bodyweight": [],
    "court": ["piłka", "kosz"],
    "hybrid": ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia", "piłka", "kosz"],
}


@dataclass
class EquipmentCompatibilityResult:
    """Wynik walidacji kompatybilności ćwiczenia ze sprzętem."""

    compatible: bool
    exercise_key: str
    exercise_name: str
    required_equipment: set[str]
    user_equipment: set[str]
    missing_equipment: set[str]
    reason: str | None = None


def normalize_user_equipment(user: Any) -> set[str]:
    """Zwróć zbiór angielskich ID sprzętu dostępnego dla użytkownika.

    Priorytet:
    1. available_equipment_json (lista angielskich ID, już zsyntetyzowana)
    2. Jeśli pusta  -  preset `equipment` mapowany przez preset_map -> aliasy polskie -> angielskie
    3. Tylko wartości z EQUIPMENT są akceptowane (odrzucane są markery typu "gym", "piłka", "kosz")
    """
    raw = list(user.get_list("available_equipment_json") or [])
    if not raw:
        preset = str(getattr(user, "equipment", "") or "").strip()
        if preset:
            raw = _PRESET_TO_POLISH.get(preset, [])
    return {e for e in _equipment_aliases(raw) if e in EQUIPMENT}


def plan_equipment_by_day(user: Any, plan: dict[str, Any]) -> dict[str, set[str]] | None:
    """Resolve the plan's day map against canonical equipment configured by the user.

    Location IDs use catalog spellings (for example ``pull-up-bar``), while
    generator plans store canonical exercise IDs (``pullup_bar``). Normalize
    both sides before intersecting so configured equipment is not discarded.
    """
    locations = [
        location for location in (user.get_list("training_locations_json") or [])
        if isinstance(location, dict)
    ]
    configured = normalize_user_equipment(user)
    for location in locations:
        values = location.get("equipment") or []
        if isinstance(values, list):
            configured.update(_equipment_aliases([str(value) for value in values]))
    configured.intersection_update(EQUIPMENT)

    planner = plan.get("_planner") if isinstance(plan, dict) else None
    raw_map = planner.get("day_equipment_map") if isinstance(planner, dict) else None
    plan_days = plan.get("days", []) if isinstance(plan, dict) else []
    if not isinstance(plan_days, list):
        plan_days = []

    global_equipment = normalize_user_equipment(user)
    explicit_location_days = any(
        isinstance(location.get("days"), list) and bool(location["days"])
        for location in locations
    )
    configured_by_id = {str(location.get("id")): location for location in locations if location.get("id")}
    resolved: dict[str, set[str]] = {}
    training_day_index = 0
    for entry in plan_days:
        if not isinstance(entry, dict) or not isinstance(entry.get("day"), str):
            continue
        day = entry["day"]
        declared_locations = entry.get("locations")
        if explicit_location_days:
            # The user's current day assignment is authoritative over any
            # stale location snapshot embedded in a previously generated plan.
            selected_locations = [
                location for location in locations
                if isinstance(location.get("days"), list) and day in location["days"]
            ]
        else:
            selected_locations = [
                configured_by_id[str(location.get("id"))]
                for location in declared_locations or []
                if isinstance(location, dict) and str(location.get("id")) in configured_by_id
            ] if isinstance(declared_locations, list) else []
            if not selected_locations and locations:
                selected_locations = [locations[training_day_index % len(locations)]]

        location_equipment = set().union(*(
            _equipment_aliases([str(value) for value in (location.get("equipment") or [])])
            for location in selected_locations
            if isinstance(location.get("equipment") or [], list)
        )) if selected_locations else set()
        if selected_locations and not location_equipment:
            allowed = global_equipment
        elif selected_locations:
            allowed = location_equipment
        elif explicit_location_days:
            # Generator deliberately limits unassigned days to bodyweight.
            allowed = {"bodyweight"}
        else:
            allowed = global_equipment
        resolved[day] = allowed & configured
        if entry.get("day_type") == "workout" or (entry.get("workout") or {}).get("exercises"):
            training_day_index += 1

    if not isinstance(raw_map, dict):
        return resolved or None
    result: dict[str, set[str]] = {}
    for day, items in raw_map.items():
        if not isinstance(day, str) or not isinstance(items, list):
            continue
        # A persisted map narrows the actual scheduled location; it never
        # grants equipment from a different configured location.
        result[day] = _equipment_aliases([str(item) for item in items]) & resolved.get(day, global_equipment)
    return result


def get_exercise_required_equipment(exercise_key_or_name: str) -> set[str] | None:
    """Zwróć wymagany sprzęt ćwiczenia z bazy danych.

    Zwraca None gdy ćwiczenie nie istnieje w bazie (nieznane/własne).
    """
    ex = get_exercise(exercise_key_or_name)
    if ex is None:
        key = exercise_key_or_name.strip().lower()
        for candidate in list_exercises():
            if candidate.name_pl.strip().lower() == key:
                ex = candidate
                break
            if any(a.strip().lower() == key for a in candidate.aliases):
                ex = candidate
                break
    if ex is None:
        return None
    return set(ex.equipment or [])


def is_exercise_compatible(
    user: Any,
    exercise_key_or_name: str,
    available_equipment: set[str] | None = None,
) -> EquipmentCompatibilityResult:
    """Sprawdź czy ćwiczenie jest kompatybilne ze sprzętem użytkownika.

    Dla ćwiczeń nieznanych (brak w bazie) zwraca compatible=False z reason.
    Nie zakłada kompatybilności dla braku metadanych.
    """
    user_eq = (
        {item for item in available_equipment if item in EQUIPMENT}
        if available_equipment is not None
        else normalize_user_equipment(user)
    )
    required = get_exercise_required_equipment(exercise_key_or_name)

    ex = get_exercise(exercise_key_or_name)
    if ex is None:
        key = exercise_key_or_name.strip().lower()
        for candidate in list_exercises():
            if candidate.name_pl.strip().lower() == key:
                ex = candidate
                break
            if any(a.strip().lower() == key for a in candidate.aliases):
                ex = candidate
                break

    if ex is None:
        return EquipmentCompatibilityResult(
            compatible=False,
            exercise_key=str(exercise_key_or_name),
            exercise_name=str(exercise_key_or_name),
            required_equipment=set(),
            user_equipment=user_eq,
            missing_equipment=set(),
            reason="Ćwiczenie nieznane w bazie  -  nie można zweryfikować sprzętu.",
        )

    exercise_key = ex.id
    exercise_name = ex.name_pl
    required = set(ex.equipment or [])

    if not required or required <= {"bodyweight"}:
        # Ćwiczenie bez wymagań sprzętowych lub tylko własne ciało  -  zawsze kompatybilne.
        return EquipmentCompatibilityResult(
            compatible=True,
            exercise_key=exercise_key,
            exercise_name=exercise_name,
            required_equipment=required,
            user_equipment=user_eq,
            missing_equipment=set(),
        )

    missing = required - user_eq
    if missing:
        return EquipmentCompatibilityResult(
            compatible=False,
            exercise_key=exercise_key,
            exercise_name=exercise_name,
            required_equipment=required,
            user_equipment=user_eq,
            missing_equipment=missing,
            reason=(
                f"Ćwiczenie wymaga sprzętu: {', '.join(sorted(missing))}, "
                f"którego użytkownik nie posiada."
            ),
        )

    return EquipmentCompatibilityResult(
        compatible=True,
        exercise_key=exercise_key,
        exercise_name=exercise_name,
        required_equipment=required,
        user_equipment=user_eq,
        missing_equipment=set(),
    )


def validate_plan_exercises(
    user: Any,
    exercises: list[dict[str, Any]],
    equipment_by_day: dict[str, set[str]] | None = None,
) -> list[EquipmentCompatibilityResult]:
    """Waliduj wszystkie ćwiczenia w planie. Zwróć listę wyników (niezgodne i zgodne)."""
    results: list[EquipmentCompatibilityResult] = []
    for item in exercises:
        if not isinstance(item, dict):
            continue
        name = item.get("name") or item.get("exercise_name") or ""
        key = item.get("exercise_key") or item.get("id") or name
        day_equipment = None
        if equipment_by_day:
            day_equipment = equipment_by_day.get(str(item.get("day") or ""))
        results.append(is_exercise_compatible(user, key or name, day_equipment))
    return results


def incompatible_exercises(user: Any, exercises: list[dict[str, Any]]) -> list[EquipmentCompatibilityResult]:
    """Zwróć tylko niezgodne ćwiczenia z planu."""
    return [r for r in validate_plan_exercises(user, exercises) if not r.compatible]
