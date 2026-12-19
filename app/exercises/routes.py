"""Exercise detail API endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth.dependencies import get_current_user
from app.database import get_session
from app.exercises.data import get_exercise, list_exercises
from app.plan.equipment_validator import is_exercise_compatible, normalize_user_equipment
from app.models import UserDB

router = APIRouter(prefix="/app", tags=["exercises"])

_CONTRAINDICATION_LABELS_PL = {
    "low_back": "dolny odcinek pleców",
    "shoulder": "bark",
    "knee": "kolano",
    "wrist": "nadgarstek",
    "elbow": "łokieć",
    "neck": "szyja",
}

_EQUIPMENT_LABELS_PL = {
    "barbell": "sztanga",
    "dumbbell": "hantle",
    "bench": "ławka",
    "machine": "maszyna",
    "cable": "wyciąg",
    "bodyweight": "masa własna",
    "box": "skrzynia",
    "jump_rope": "skakanka",
    "kettlebell": "kettlebell",
    "pullup_bar": "drążek",
    "dip_station": "poręcze",
    "ab_wheel": "koło ab wheel",
    "weight_plate": "talerz",
    "bands": "gumy oporowe",
    "table_or_low_bar": "stół lub niska poręcz",
}


def _contraindications_pl(contraindications: list[str]) -> list[str]:
    return [_CONTRAINDICATION_LABELS_PL.get(c, c) for c in contraindications]


def _equipment_labels_pl(equipment: list[str]) -> list[str]:
    return [_EQUIPMENT_LABELS_PL.get(e, e) for e in equipment]


def _exercise_response(ex) -> dict:
    desc = ex.description.model_dump() if ex.description is not None else {}
    summary = desc.get("summary") or ""
    if not summary:
        summary = ex.name_pl
    return {
        "id": ex.id,
        "name_pl": ex.name_pl,
        "summary": summary,
        "setup": desc.get("setup", ""),
        "execution": desc.get("execution", []),
        "cues": desc.get("cues", []),
        "common_mistakes": desc.get("common_mistakes", []),
        "easier_note": desc.get("easier_note", ""),
        "harder_note": desc.get("harder_note", ""),
        "breathing": desc.get("breathing", ""),
        "contraindications": _contraindications_pl(ex.contraindications or []),
        "equipment": _equipment_labels_pl(ex.equipment or []),
        "level": ex.level,
        "description_status": ex.description_status,
    }


@router.get("/exercises/catalog")
def get_exercise_catalog_for_plan(
    day: str = Query(..., min_length=1, max_length=40),
    q: str = Query(default="", max_length=100),
    limit: int = Query(default=50, ge=1, le=100),
    user: UserDB = Depends(get_current_user),
):
    """Search the canonical exercise Atlas filtered for the selected plan day."""
    plan = user.get_dict("weekly_plan_json") if user.weekly_plan_json else {}
    day_entry = next(
        (entry for entry in plan.get("days", []) if isinstance(entry, dict) and entry.get("day") == day),
        None,
    )
    if plan.get("days") and day_entry is None:
        raise HTTPException(status_code=404, detail="Dzień nie występuje w aktywnym planie.")
    raw_map = (plan.get("_planner") or {}).get("day_equipment_map", {})
    configured_equipment = {
        str(item).strip().lower()
        for location in user.get_list("training_locations_json")
        if isinstance(location, dict)
        for item in (location.get("equipment") or [])
    }
    configured_equipment.update(normalize_user_equipment(user))
    if isinstance(raw_map, dict) and isinstance(raw_map.get(day), list):
        day_equipment = {str(item).strip().lower() for item in raw_map[day]} & configured_equipment
    else:
        day_equipment = normalize_user_equipment(user)
    query = q.strip().casefold()
    user_level = str(user.strength_training_experience or user.training_experience or "beginner").lower()
    level_rank = {"beginner": 0, "początkujący": 0, "novice": 0,
                  "intermediate": 1, "średniozaawansowany": 1,
                  "advanced": 2, "zaawansowany": 2, "elite": 3}
    max_level = level_rank.get(user_level, 0)
    blocked_text = f"{user.injuries or ''} {user.health_limitations or ''}".casefold()
    results = []
    for exercise in list_exercises():
        if level_rank.get(exercise.level, 0) > max_level:
            continue
        if any(term in blocked_text for term in (exercise.contraindications or [])):
            continue
        if not is_exercise_compatible(user, exercise.id, day_equipment).compatible:
            continue
        searchable = " ".join([
            exercise.name_pl,
            exercise.name_en,
            *exercise.aliases,
            *exercise.primary_muscles,
            *exercise.secondary_muscles,
            *exercise.tags,
        ]).casefold()
        if query and query not in searchable:
            continue
        response = _exercise_response(exercise)
        response.update({
            "exercise_key": exercise.id,
            "name": exercise.name_pl,
            "primary_muscles": exercise.primary_muscles,
            "secondary_muscles": exercise.secondary_muscles,
            "movement_pattern": exercise.movement_pattern,
            "sets": int(exercise.sets_range.split("-")[0]),
            "reps": exercise.reps_range,
            "sets_range": exercise.sets_range,
            "reps_range": exercise.reps_range,
            "weight": 0,
            "desc": exercise.description.summary,
            "muscles": ", ".join(exercise.primary_muscles + exercise.secondary_muscles),
            "_group": exercise.primary_muscles[0] if exercise.primary_muscles else "all",
        })
        results.append(response)
        if len(results) >= limit:
            break
    return {"day": day, "equipment": sorted(day_equipment), "exercises": results}


@router.get("/exercises/by-name")
def get_exercise_by_name(
    name: str = Query(..., description="name_pl lub alias ćwiczenia"),
    user: UserDB = Depends(get_current_user),
    session=Depends(get_session),
):
    key = name.strip().lower()
    for ex in list_exercises():
        if ex.name_pl.strip().lower() == key:
            return _exercise_response(ex)
        for alias in ex.aliases or []:
            if alias.strip().lower() == key:
                return _exercise_response(ex)
    raise HTTPException(status_code=404, detail="Ćwiczenie nie znalezione")


@router.get("/exercises/{exercise_id}")
def get_exercise_by_id(
    exercise_id: str,
    user: UserDB = Depends(get_current_user),
    session=Depends(get_session),
):
    ex = get_exercise(exercise_id)
    if ex is None:
        raise HTTPException(status_code=404, detail="Ćwiczenie nie znalezione")
    return _exercise_response(ex)
