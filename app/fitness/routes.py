"""
Fitness Routes — Profile, dashboard, daily checkin, exercise/drill logging
"""

import json
from datetime import date, datetime, timedelta
from typing import Any, Optional
from uuid import uuid4
from zoneinfo import ZoneInfo

_TZ_WARSAW = ZoneInfo("Europe/Warsaw")


def _today_warsaw() -> date:
    """Return current date in Europe/Warsaw timezone."""
    return datetime.now(_TZ_WARSAW).date()

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlmodel import Session, select

from app.auth.dependencies import get_current_user
from app.decision_engine import training_execution_allowed
from app.decision_service import decision_for_user
from app.config import (
    _XP_CHECKIN,
    _XP_MEAL_LOGGED,
    _XP_STREAK_BONUS,
    _XP_WEIGHT_LOGGED,
    _XP_WORKOUT_LOGGED,
)
from app.database import engine, get_session
from app.sports.drills import (
    basketball_categories,
    get_basketball_drill,
    list_basketball_drills,
)
from app.fitness.calculations import (
    _XP_WATER_LOGGED,
    _xp_to_next_level,
    award_xp,
    calc_calories,
    calc_protein,
    calc_daily_macros,
    day_type,
    day_type_label,
    suggest_drill_progression,
    suggest_progression,
)
from app.fitness.dashboard import (
    build_dashboard,
    compute_streak_days_from_logs,
    get_user_logs,
)
from app.models import AssessmentDB, BasketballMeasurementDB, DailyLogDB, DrillResultDB, ExerciseResultDB, GoalDB, SportAttemptDB, TrainingSetResultDB, UserDB
from app.fitness.sport_scoring import calculate_sport_ratings
from app.schemas import (
    AppDailyCheckinRequest,
    AppOnboardingRequest,
    BasketballMeasurementBatchRequest,
    BasketballProfileUpdateRequest,
    DayItemAddRequest,
    DayItemSwapRequest,
    DayItemToggleRequest,
    DrillResultRequest,
    ExerciseResultRequest,
    GoalCreateRequest,
    NicknameChangeRequest,
    ProfileUpdateRequest,
    SportConfigRequest,
    SportAttemptBatchRequest,
    SportAttemptRequest,
    WaterLogRequest,
)
from app.fitness.utils import upsert_user_from_profile

router = APIRouter(prefix="/app", tags=["fitness"])

_SPORT_VALID_CATEGORIES = {"shot", "handle", "speed", "jump", "defense", "condition", "free", "mid", "three", "layup"}


def _legacy_sport_attempts(user: UserDB, session: Session) -> None:
    """Materialize the old assessment blob once, without deleting the source."""
    profile = user.get_dict("basketball_profile_json")
    if profile.get("legacy_attempts_materialized"):
        return
    assessment = profile.get("assessment")
    if not isinstance(assessment, dict):
        return
    deleted_legacy = set(profile.get("deleted_legacy_client_ids") or [])
    existing = {
        row.client_id
        for row in session.exec(select(SportAttemptDB).where(SportAttemptDB.user_id == user.id)).all()
    }
    today = str(profile.get("assessmentDate") or date.today())
    entries: list[dict] = []
    for key, category in (("three", "three"), ("mid", "mid"), ("free", "free"), ("layup", "layup")):
        item = assessment.get(key)
        if isinstance(item, dict) and item.get("attempts") is not None:
            entries.append({"category": category, "made": item.get("made", 0), "attempts": item["attempts"]})
    handle = assessment.get("inOut") or assessment.get("cross")
    if isinstance(handle, dict) and handle.get("attempts") is not None:
        entries.append({"category": "handle", "errors": handle.get("errors", 0), "attempts": handle["attempts"]})
    if isinstance(assessment.get("sprint"), dict) and assessment["sprint"].get("seconds") is not None:
        entries.append({"category": "speed", "value": assessment["sprint"]["seconds"], "unit": "seconds"})
    if isinstance(assessment.get("vertical"), dict) and assessment["vertical"].get("cm") is not None:
        entries.append({"category": "jump", "value": assessment["vertical"]["cm"], "unit": "cm"})
    added = False
    for index, entry in enumerate(entries):
        client_id = f"legacy-assessment:{user.id}:{today}:{index}"
        if client_id in existing or client_id in deleted_legacy:
            continue
        session.add(SportAttemptDB(
            user_id=user.id,
            attempt_date=date.fromisoformat(today) if len(today) == 10 else date.today(),
            source="test",
            test_run_id=f"legacy-assessment:{user.id}:{today}",
            client_id=client_id,
            **entry,
        ))
        added = True
    db_user = session.get(UserDB, user.id)
    if db_user:
        updated_profile = db_user.get_dict("basketball_profile_json")
        updated_profile["legacy_attempts_materialized"] = True
        db_user.set_dict("basketball_profile_json", updated_profile)
        session.add(db_user)
        user.basketball_profile_json = db_user.basketball_profile_json
    if added or db_user:
        session.commit()


def _save_sport_attempt(req: SportAttemptRequest, user: UserDB, session: Session) -> SportAttemptDB:
    try:
        req.validate_measurement()
        attempt_date = date.fromisoformat(req.date) if req.date else date.today()
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    existing = session.exec(
        select(SportAttemptDB).where(
            SportAttemptDB.user_id == user.id,
            SportAttemptDB.client_id == req.client_id,
        )
    ).first()
    if existing:
        return existing
    row = SportAttemptDB(
        user_id=user.id,
        attempt_date=attempt_date,
        source=req.source,
        test_run_id=req.test_run_id,
        category=req.category,
        zone=req.zone,
        made=req.made,
        attempts=req.attempts,
        errors=req.errors,
        value=req.value,
        unit=req.unit,
        drill_name=req.drill_name,
        notes=req.notes,
        client_id=req.client_id,
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


_DAY_LABELS_PL = {0: "Pon", 1: "Wt", 2: "Śr", 3: "Czw", 4: "Pt", 5: "Sob", 6: "Niedz"}
_DAY_FULL_NAMES_PL = {
    0: "Poniedziałek",
    1: "Wtorek",
    2: "Środa",
    3: "Czwartek",
    4: "Piątek",
    5: "Sobota",
    6: "Niedziela",
}
_DAY_ALIASES_PL = {
    "pon": 0,
    "poniedzialek": 0,
    "poniedziałek": 0,
    "wt": 1,
    "wto": 1,
    "wtorek": 1,
    "sr": 2,
    "śr": 2,
    "sroda": 2,
    "środa": 2,
    "czw": 3,
    "czwartek": 3,
    "pt": 4,
    "piatek": 4,
    "piątek": 4,
    "sob": 5,
    "sobota": 5,
    "niedz": 6,
    "nd": 6,
    "ndz": 6,
    "niedziela": 6,
}

def _web_user_key(identity_id: str) -> str:
    return f"web:{identity_id}"


def _round_float(value: Optional[float]) -> Optional[float]:
    return None if value is None else round(float(value), 1)


def _planned_items_count(day_plan) -> int:
    if isinstance(day_plan, list):
        return len(day_plan)
    if isinstance(day_plan, dict):
        total = 0
        for item in day_plan.values():
            total += _planned_items_count(item) if isinstance(item, (list, dict)) else int(bool(item))
        return total
    return 0


def _daily_log_has_data(log: DailyLogDB) -> bool:
    return any([
        bool((log.food or "").strip()),
        bool((log.workout or "").strip()),
        bool((log.mood or "").strip()),
        log.weight is not None,
        log.water_liters is not None,
        log.sleep_hours is not None,
        log.sleep_quality is not None,
        log.energy_level is not None,
        log.stress_level is not None,
        log.mood_score is not None,
        log.fatigue_score is not None,
        log.rpe is not None,
        log.meals_eaten is not None,
        log.workouts_done is not None,
        bool((log.notes or "").strip()),
    ])


def _latest_non_null(logs: list[DailyLogDB], field_name: str):
    for log in sorted(logs, key=lambda item: item.logged_at, reverse=True):
        value = getattr(log, field_name, None)
        if value is not None:
            return value
    return None


def _safe_weekly_plan(weekly_plan_json: Optional[str]) -> dict:
    try:
        return json.loads(weekly_plan_json or "{}") if weekly_plan_json else {}
    except json.JSONDecodeError:
        return {}


def _resolve_log_date(log_date: Optional[str]) -> date:
    if not log_date:
        return date.today()
    try:
        target_date = date.fromisoformat(log_date)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Nieprawidłowy format log_date") from exc
    if target_date > date.today():
        raise HTTPException(status_code=422, detail="log_date nie może być z przyszłości")
    return target_date


def _resolve_session_date(session_date: Optional[str]) -> date:
    today = _today_warsaw()
    if not session_date:
        return today
    try:
        target_date = date.fromisoformat(str(session_date).strip())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Nieprawidłowy format session_date") from exc
    if target_date > today:
        raise HTTPException(status_code=422, detail="session_date nie może być z przyszłości")
    return target_date


def _today_day_labels(target_date: date) -> tuple[str, str]:
    return _DAY_LABELS_PL[target_date.weekday()], _DAY_FULL_NAMES_PL[target_date.weekday()]


def _normalize_day_key(value: Any) -> str:
    return str(value or "").strip().lower().rstrip(".")


def _plan_day_matches(value: Any, target_date: date) -> bool:
    normalized = _normalize_day_key(value)
    if not normalized:
        return False
    if normalized == target_date.isoformat():
        return True
    alias_weekday = _DAY_ALIASES_PL.get(normalized)
    return alias_weekday == target_date.weekday()


def _append_missing_plan_items(existing: list[dict[str, Any]], planned: list[dict[str, Any]], normalizer) -> list[dict[str, Any]]:
    merged = list(existing or [])
    existing_ids = {str(item.get("item_id") or item.get("id") or "") for item in merged}
    existing_names = {str(item.get("name") or item.get("exercise_name") or "").strip().lower() for item in merged}

    for item in planned or []:
        normalized = normalizer(item, source="plan")
        item_id = str(normalized.get("item_id") or "")
        name = str(normalized.get("name") or "").strip().lower()
        if (item_id and item_id in existing_ids) or (name and name in existing_names):
            continue
        merged.append(normalized)
        if item_id:
            existing_ids.add(item_id)
        if name:
            existing_names.add(name)
    return merged


def _ensure_day_log(session: Session, user_id: str, target_date: date) -> DailyLogDB:
    log = session.exec(
        select(DailyLogDB)
        .where(DailyLogDB.user_id == user_id)
        .where(DailyLogDB.log_date == target_date)
    ).first()
    if log:
        return log

    log = DailyLogDB(user_id=user_id, log_date=target_date)
    session.add(log)
    session.commit()
    session.refresh(log)
    return log


def _normalize_day_meal(item: dict[str, Any], source: str = "custom") -> dict[str, Any]:
    name = str(item.get("name") or item.get("title") or "Posiłek").strip()
    meal_type = str(item.get("meal_type") or item.get("category") or item.get("slot") or "inne").strip() or "inne"
    return {
        "item_id": str(item.get("item_id") or item.get("id") or uuid4()),
        "item_type": "meal",
        "name": name,
        "source": str(item.get("source") or source or "custom"),
        "kcal": int(item.get("kcal") or 0),
        "protein": float(item.get("protein") or 0),
        "carbs": float(item.get("carbs") or 0),
        "fat": float(item.get("fat") or 0),
        "meal_type": meal_type,
        "checked": bool(item.get("checked") or item.get("done") or item.get("status") == "done"),
        "notes": item.get("notes"),
    }


def _normalize_day_workout(item: dict[str, Any], source: str = "custom") -> dict[str, Any]:
    name = str(item.get("name") or item.get("exercise_name") or "Ćwiczenie").strip()
    weight_kg = item.get("weight_kg")
    if weight_kg is None:
        weight_kg = item.get("weight")
    return {
        "item_id": str(item.get("item_id") or item.get("id") or uuid4()),
        "item_type": "workout",
        "name": name,
        "source": str(item.get("source") or source or "custom"),
        "sets": int(item.get("sets") or 0),
        "reps": int(item.get("reps") or 0),
        "weight_kg": float(weight_kg or 0),
        "rpe": int(item.get("rpe") or 0) if item.get("rpe") is not None else None,
        "checked": bool(item.get("checked") or item.get("done") or item.get("status") == "done"),
        "notes": item.get("notes"),
    }


def _extract_plan_items_for_day(weekly_plan: dict, target_date: date) -> tuple[list[dict], list[dict]]:
    if not isinstance(weekly_plan, dict):
        return [], []

    day_label, day_full = _today_day_labels(target_date)
    plan_meals: list[dict] = []
    plan_workouts: list[dict] = []

    days = weekly_plan.get("days", [])
    if isinstance(days, list):
        for day_entry in days:
            if not isinstance(day_entry, dict):
                continue
            if not _plan_day_matches(day_entry.get("day"), target_date):
                continue
            plan_meals = list(day_entry.get("meals", []) or [])
            workout = day_entry.get("workout", {}) or {}
            if isinstance(workout, dict):
                plan_workouts = list(workout.get("exercises", []) or [])
            elif isinstance(workout, list):
                plan_workouts = list(workout)
            break

    if not plan_meals:
        diet = weekly_plan.get("diet", {})
        if isinstance(diet, dict):
            plan_meals = list(
                diet.get(day_label)
                or diet.get(day_full)
                or next((items for key, items in diet.items() if _plan_day_matches(key, target_date)), [])
                or []
            )

    if not plan_workouts:
        training = weekly_plan.get("training", {})
        if isinstance(training, dict):
            day_training = (
                training.get(day_label)
                or training.get(day_full)
                or next((items for key, items in training.items() if _plan_day_matches(key, target_date)), [])
                or []
            )
            if isinstance(day_training, dict):
                plan_workouts = list(day_training.get("exercises", []) or [])
            elif isinstance(day_training, list):
                plan_workouts = list(day_training)

    return plan_meals, plan_workouts


def _find_day_item(log: DailyLogDB, item_id: str, item_type: str) -> tuple[Optional[str], Optional[dict[str, Any]], Optional[int]]:
    lookup = [
        ("meals_json", log.get_meals()),
        ("custom_meals_json", log.get_custom_meals()),
    ] if item_type == "meal" else [("workouts_json", log.get_workouts())]

    for field_name, items in lookup:
        for index, item in enumerate(items):
            if str(item.get("item_id")) == str(item_id):
                return field_name, item, index
    return None, None, None


def _set_day_items(log: DailyLogDB, field_name: str, items: list[dict[str, Any]]) -> None:
    if field_name == "meals_json":
        log.set_meals(items)
    elif field_name == "custom_meals_json":
        log.set_custom_meals(items)
    elif field_name == "workouts_json":
        log.set_workouts(items)


def _sync_day_log_fields(log: DailyLogDB) -> tuple[int, float, float, float]:
    meals = [*log.get_meals(), *log.get_custom_meals()]
    workouts = log.get_workouts()

    checked_meals = [item for item in meals if item.get("checked")]
    checked_workouts = [item for item in workouts if item.get("checked")]

    kcal_consumed = int(sum(float(item.get("kcal") or 0) for item in checked_meals))
    protein_consumed = round(sum(float(item.get("protein") or 0) for item in checked_meals), 1)
    carbs_consumed = round(sum(float(item.get("carbs") or 0) for item in checked_meals), 1)
    fat_consumed = round(sum(float(item.get("fat") or 0) for item in checked_meals), 1)

    log.food = " | ".join(item.get("name", "") for item in checked_meals if item.get("name"))
    log.workout = " | ".join(item.get("name", "") for item in checked_workouts if item.get("name"))
    log.meals_eaten = len(checked_meals)
    log.workouts_done = len(checked_workouts)

    return kcal_consumed, protein_consumed, carbs_consumed, fat_consumed


def _log_workout_result(user: UserDB, target_date: date, workout_item: dict[str, Any], session: Session) -> ExerciseResultDB:
    result = ExerciseResultDB(
        user_id=user.id,
        exercise_name=str(workout_item.get("name") or "Ćwiczenie"),
        session_date=target_date,
        sets=int(workout_item.get("sets") or 1),
        reps=int(workout_item.get("reps") or 1),
        weight_kg=float(workout_item.get("weight_kg") or 0),
        rpe=int(workout_item.get("rpe") or 1),
        notes=str(workout_item.get("notes") or ""),
    )
    session.add(result)
    session.commit()
    session.refresh(result)
    return result


@router.get("/day/today")
def get_today_day_tracker(
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    target_date = date.today()
    log = _ensure_day_log(session, user.id, target_date)

    weekly_plan = _safe_weekly_plan(user.weekly_plan_json)
    plan_meals_raw, plan_workouts_raw = _extract_plan_items_for_day(weekly_plan, target_date)

    if plan_meals_raw:
        log.set_meals(_append_missing_plan_items(log.get_meals(), plan_meals_raw, _normalize_day_meal))
    if plan_workouts_raw:
        log.set_workouts(_append_missing_plan_items(log.get_workouts(), plan_workouts_raw, _normalize_day_workout))

    kcal_consumed, protein_consumed, carbs_consumed, fat_consumed = _sync_day_log_fields(log)
    session.add(log)
    session.commit()
    session.refresh(log)

    return {
        "log": log.to_dict(),
        "plan_meals": [_normalize_day_meal(item, source="plan") for item in plan_meals_raw],
        "plan_workouts": [_normalize_day_workout(item, source="plan") for item in plan_workouts_raw],
        "kcal_consumed": kcal_consumed,
        "protein_consumed": protein_consumed,
        "carbs_consumed": carbs_consumed,
        "fat_consumed": fat_consumed,
    }


@router.post("/day/item/toggle")
def toggle_day_item(
    payload: DayItemToggleRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    target_date = _resolve_log_date(payload.log_date)
    log = _ensure_day_log(session, user.id, target_date)

    field_name, item, index = _find_day_item(log, payload.item_id, payload.item_type)
    if not item or field_name is None or index is None:
        raise HTTPException(status_code=404, detail="Nie znaleziono elementu dnia")

    previous_checked = bool(item.get("checked"))
    if payload.item_type == "workout" and payload.checked and not previous_checked:
        decision = decision_for_user(user=user, db=session, target_date=target_date)
        if not training_execution_allowed(decision):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "TRAINING_EXECUTION_BLOCKED",
                    "decision": decision["decision"],
                    "priority": decision["priority"],
                    "action": decision["action"],
                    "reason_codes": decision["reason_codes"],
                },
            )
    item["checked"] = bool(payload.checked)
    item["updated_at"] = datetime.now().isoformat()

    items = log.get_meals() if field_name == "meals_json" else log.get_custom_meals() if field_name == "custom_meals_json" else log.get_workouts()
    items[index] = item
    _set_day_items(log, field_name, items)

    xp_earned = 0
    if payload.checked and not previous_checked:
        if payload.item_type == "meal":
            xp_earned = 10
        elif payload.item_type == "workout":
            xp_earned = 20
            _log_workout_result(user, target_date, item, session)

    kcal_consumed, protein_consumed, carbs_consumed, fat_consumed = _sync_day_log_fields(log)
    session.add(log)

    if xp_earned:
        db_user = session.get(UserDB, user.id)
        if db_user:
            db_user.total_xp = (db_user.total_xp or 0) + xp_earned
            db_user.updated_at = datetime.now()
            session.add(db_user)

    session.commit()
    session.refresh(log)

    return {
        "status": "ok",
        "kcal_consumed": kcal_consumed,
        "protein_consumed": protein_consumed,
        "carbs_consumed": carbs_consumed,
        "fat_consumed": fat_consumed,
        "xp_earned": xp_earned,
    }


@router.post("/day/item/add")
def add_day_item(
    payload: DayItemAddRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    target_date = _resolve_log_date(payload.log_date)
    log = _ensure_day_log(session, user.id, target_date)
    item_type = payload.item_type.strip().lower()

    if item_type not in {"meal", "workout"}:
        raise HTTPException(status_code=422, detail="item_type musi mieć wartość meal albo workout")

    item_id = str(uuid4())
    source = (payload.source or "custom").strip().lower() or "custom"

    if item_type == "meal":
        item = {
            "item_id": item_id,
            "item_type": "meal",
            "name": payload.name,
            "source": source,
            "kcal": int(payload.kcal or 0),
            "protein": float(payload.protein or 0),
            "carbs": float(payload.carbs or 0),
            "fat": float(payload.fat or 0),
            "meal_type": payload.meal_type or "inne",
            "checked": False,
        }
        if source == "custom":
            items = log.get_custom_meals()
            items.append(item)
            log.set_custom_meals(items)
        else:
            items = log.get_meals()
            items.append(item)
            log.set_meals(items)
    else:
        item = {
            "item_id": item_id,
            "item_type": "workout",
            "name": payload.name,
            "source": source,
            "sets": int(payload.sets or 0),
            "reps": int(payload.reps or 0),
            "weight_kg": float(payload.weight_kg or 0),
            "rpe": int(payload.rpe or 0) if payload.rpe is not None else None,
            "checked": False,
        }
        items = log.get_workouts()
        items.append(item)
        log.set_workouts(items)

    kcal_consumed, protein_consumed, carbs_consumed, fat_consumed = _sync_day_log_fields(log)
    session.add(log)
    session.commit()
    session.refresh(log)

    return {
        "status": "ok",
        "log": log.to_dict(),
        "kcal_consumed": kcal_consumed,
        "protein_consumed": protein_consumed,
        "carbs_consumed": carbs_consumed,
        "fat_consumed": fat_consumed,
    }


@router.post("/day/item/swap")
def swap_day_item(
    payload: DayItemSwapRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    target_date = _resolve_log_date(payload.log_date)
    log = _ensure_day_log(session, user.id, target_date)

    field_name, item, index = _find_day_item(log, payload.item_id, payload.item_type)
    if not item or field_name is None or index is None:
        raise HTTPException(status_code=404, detail="Nie znaleziono elementu dnia")

    item["name"] = payload.new_name
    if payload.item_type == "meal":
        if payload.new_kcal is not None:
            item["kcal"] = int(payload.new_kcal)
        if payload.new_protein is not None:
            item["protein"] = float(payload.new_protein)
        if payload.new_carbs is not None:
            item["carbs"] = float(payload.new_carbs)
        if payload.new_fat is not None:
            item["fat"] = float(payload.new_fat)
    else:
        if payload.new_kcal is not None:
            item["kcal"] = int(payload.new_kcal)
        if payload.new_protein is not None:
            item["protein"] = float(payload.new_protein)
        if payload.sets is not None:
            item["sets"] = int(payload.sets)
        if payload.reps is not None:
            item["reps"] = int(payload.reps)
        if payload.weight_kg is not None:
            item["weight_kg"] = float(payload.weight_kg)
        if payload.rpe is not None:
            item["rpe"] = int(payload.rpe)
    item["updated_at"] = datetime.now().isoformat()

    items = log.get_meals() if field_name == "meals_json" else log.get_custom_meals() if field_name == "custom_meals_json" else log.get_workouts()
    items[index] = item
    _set_day_items(log, field_name, items)

    kcal_consumed, protein_consumed, carbs_consumed, fat_consumed = _sync_day_log_fields(log)
    session.add(log)
    session.commit()
    session.refresh(log)

    return {
        "status": "ok",
        "log": log.to_dict(),
        "kcal_consumed": kcal_consumed,
        "protein_consumed": protein_consumed,
        "carbs_consumed": carbs_consumed,
        "fat_consumed": fat_consumed,
    }


@router.get("/weekly-analysis")
def get_weekly_analysis(
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Zwraca spójny tygodniowy przegląd wszystkich modułów użytkownika."""
    try:
        today = date.today()
        week_start = today - timedelta(days=6)

        daily_logs = list(
            session.exec(
                select(DailyLogDB)
                .where(DailyLogDB.user_id == user.id)
                .where(DailyLogDB.log_date >= week_start)
                .where(DailyLogDB.log_date <= today)
                .order_by(DailyLogDB.log_date)
            ).all()
        )
        exercise_results = list(
            session.exec(
                select(ExerciseResultDB)
                .where(ExerciseResultDB.user_id == user.id)
                .where(ExerciseResultDB.session_date >= week_start)
                .where(ExerciseResultDB.session_date <= today)
                .order_by(ExerciseResultDB.session_date)
            ).all()
        )
        drill_results = list(
            session.exec(
                select(DrillResultDB)
                .where(DrillResultDB.user_id == user.id)
                .where(DrillResultDB.session_date >= week_start)
                .where(DrillResultDB.session_date <= today)
                .order_by(DrillResultDB.session_date)
            ).all()
        )
        weekly_plan = _safe_weekly_plan(user.weekly_plan_json)
        training_plan = weekly_plan.get("training", {}) if isinstance(weekly_plan, dict) else {}

        daily_logs_by_date: dict[date, list[DailyLogDB]] = {}
        for log in daily_logs:
            daily_logs_by_date.setdefault(log.log_date, []).append(log)

        exercise_by_date: dict[date, list[ExerciseResultDB]] = {}
        for result in exercise_results:
            exercise_by_date.setdefault(result.session_date, []).append(result)

        drill_by_date: dict[date, list[DrillResultDB]] = {}
        for result in drill_results:
            drill_by_date.setdefault(result.session_date, []).append(result)

        days_list = []
        all_rpe_values: list[float] = []
        weight_points: list[float] = []

        for offset in range(7):
            current_date = week_start + timedelta(days=offset)
            day_label = _DAY_LABELS_PL[current_date.weekday()]
            day_full = _DAY_FULL_NAMES_PL[current_date.weekday()]
            day_logs = daily_logs_by_date.get(current_date, [])
            day_exercises = exercise_by_date.get(current_date, [])
            day_drills = drill_by_date.get(current_date, [])

            planned_exercises = _planned_items_count(training_plan.get(day_label, [])) if isinstance(training_plan, dict) else 0
            exercises_logged = len(day_exercises)
            exercise_completion_pct = int(round((exercises_logged / planned_exercises) * 100)) if planned_exercises else 0
            total_volume_kg = round(
                sum((result.sets or 0) * (result.reps or 0) * float(result.weight_kg or 0) for result in day_exercises),
                1,
            )
            exercise_rpe_values = [result.rpe for result in day_exercises if result.rpe is not None]
            avg_exercise_rpe = round(sum(exercise_rpe_values) / len(exercise_rpe_values), 1) if exercise_rpe_values else None
            if exercise_rpe_values:
                all_rpe_values.extend(exercise_rpe_values)

            drill_accuracy_values = [
                round((result.success_count / result.total_attempts) * 100, 1)
                for result in day_drills
                if result.total_attempts and result.total_attempts > 0
            ]
            drill_rpe_values = [result.rpe for result in day_drills if result.rpe is not None]
            avg_drill_accuracy_pct = round(sum(drill_accuracy_values) / len(drill_accuracy_values), 1) if drill_accuracy_values else None
            avg_drill_rpe = round(sum(drill_rpe_values) / len(drill_rpe_values), 1) if drill_rpe_values else None
            if drill_rpe_values:
                all_rpe_values.extend(drill_rpe_values)

            food_logged = any(bool((log.food or "").strip()) for log in day_logs)
            meals_values = [log.meals_eaten for log in day_logs if log.meals_eaten is not None]
            meals_eaten = meals_values[-1] if meals_values else None
            water_liters = sum(float(log.water_liters or 0) for log in day_logs)
            water_ml = round(water_liters * 1000) if water_liters > 0 else 0
            water_pct = min(100, int(round((water_ml / 2500) * 100))) if water_ml else 0

            checkin_done = any(_daily_log_has_data(log) for log in day_logs)
            sleep_hours = _latest_non_null(day_logs, "sleep_hours")
            sleep_quality = _latest_non_null(day_logs, "sleep_quality")
            energy_level = _latest_non_null(day_logs, "energy_level")
            stress_level = _latest_non_null(day_logs, "stress_level")
            mood_score = _latest_non_null(day_logs, "mood_score")
            daily_rpe = _latest_non_null(day_logs, "rpe")
            weight = _latest_non_null(day_logs, "weight")
            if daily_rpe is not None:
                all_rpe_values.append(daily_rpe)
            if weight is not None:
                weight_points.append(float(weight))

            days_list.append({
                "date": current_date.isoformat(),
                "day_label": day_label,
                "day_full": day_full,
                "is_today": current_date == today,
                "exercises_logged": exercises_logged,
                "exercises_planned": planned_exercises,
                "exercise_completion_pct": exercise_completion_pct,
                "total_volume_kg": total_volume_kg,
                "avg_exercise_rpe": avg_exercise_rpe,
                "drills_logged": len(day_drills),
                "avg_drill_accuracy_pct": avg_drill_accuracy_pct,
                "avg_drill_rpe": avg_drill_rpe,
                "food_logged": food_logged,
                "meals_eaten": meals_eaten,
                "water_ml": water_ml,
                "water_pct": water_pct,
                "checkin_done": checkin_done,
                "sleep_hours": _round_float(sleep_hours),
                "sleep_quality": sleep_quality,
                "energy_level": energy_level,
                "stress_level": stress_level,
                "mood_score": mood_score,
                "daily_rpe": daily_rpe,
                "weight": _round_float(weight),
            })

        plan_days = [day for day in days_list if day["exercises_planned"] > 0]
        water_days = [day["water_ml"] for day in days_list if day["water_ml"] > 0]
        summary = {
            "active_days": len([day for day in days_list if day["exercises_logged"] > 0 or day["drills_logged"] > 0]),
            "checkin_days": len([day for day in days_list if day["checkin_done"]]),
            "total_exercises": sum(day["exercises_logged"] for day in days_list),
            "total_drills": sum(day["drills_logged"] for day in days_list),
            "total_volume_kg": round(sum(day["total_volume_kg"] for day in days_list), 1),
            "weekly_plan_completion_pct": int(round(sum(day["exercise_completion_pct"] for day in plan_days) / len(plan_days))) if plan_days else 0,
            "best_training_day": max(plan_days, key=lambda day: (day["exercise_completion_pct"], day["exercises_logged"]))["day_label"] if plan_days else None,
            "food_logged_days": len([day for day in days_list if day["food_logged"]]),
            "avg_water_ml": int(round(sum(water_days) / len(water_days))) if water_days else 0,
            "water_goal_days": len([day for day in days_list if day["water_ml"] >= 2000]),
            "avg_sleep_hours": round(sum(day["sleep_hours"] for day in days_list if day["sleep_hours"] is not None) / len([day for day in days_list if day["sleep_hours"] is not None]), 1) if any(day["sleep_hours"] is not None for day in days_list) else None,
            "avg_sleep_quality": round(sum(day["sleep_quality"] for day in days_list if day["sleep_quality"] is not None) / len([day for day in days_list if day["sleep_quality"] is not None]), 1) if any(day["sleep_quality"] is not None for day in days_list) else None,
            "avg_energy_level": round(sum(day["energy_level"] for day in days_list if day["energy_level"] is not None) / len([day for day in days_list if day["energy_level"] is not None]), 1) if any(day["energy_level"] is not None for day in days_list) else None,
            "avg_stress_level": round(sum(day["stress_level"] for day in days_list if day["stress_level"] is not None) / len([day for day in days_list if day["stress_level"] is not None]), 1) if any(day["stress_level"] is not None for day in days_list) else None,
            "avg_mood_score": round(sum(day["mood_score"] for day in days_list if day["mood_score"] is not None) / len([day for day in days_list if day["mood_score"] is not None]), 1) if any(day["mood_score"] is not None for day in days_list) else None,
            "avg_rpe": round(sum(all_rpe_values) / len(all_rpe_values), 1) if all_rpe_values else None,
            "streak_days": user.streak_days,
            "xp_this_week": len([day for day in days_list if day["exercises_logged"] > 0 or day["drills_logged"] > 0]) * 50 + len([day for day in days_list if day["checkin_done"]]) * 10,
            "weight_change": round(weight_points[-1] - weight_points[0], 1) if len(weight_points) >= 2 else None,
        }

        return {"days": days_list, "summary": summary}
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=500, detail="Database error") from exc


@router.post("/onboarding")
def app_onboarding(
    payload: AppOnboardingRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    db_user = session.get(UserDB, user.id)
    if not db_user:
        raise HTTPException(
            status_code=404,
            detail="Użytkownik nie znaleziony. Zarejestruj się przez /auth/register.",
        )

    payload_dict = payload.model_dump()
    update_fields = [
        "name",
        "age",
        "height",
        "weight",
        "target_weight",
        "gender",
        "goal",
        "frequency",
        "diet",
        "allergies",
        "meals_per_day",
        "notes",
        "strength_training_experience",
        "health_limitations",
        "dumbbell_type",
        "dumbbell_max_kg_per_dumbbell",
        "dumbbell_increment_kg",
    ]
    for field in update_fields:
        if field in payload_dict and payload_dict[field] is not None:
            setattr(db_user, field, payload_dict[field])

    for list_field, key in [
        ("sports_json", "sports"),
        ("training_focus_json", "training_focus"),
        ("improvement_areas_json", "improvement_areas"),
        ("preferred_foods_json", "preferred_foods"),
        ("avoid_foods_json", "avoid_foods"),
        ("available_equipment_json", "available_equipment"),
        ("avoid_exercises_json", "avoid_exercises"),
    ]:
        if key in payload_dict and payload_dict[key]:
            db_user.set_list(list_field, payload_dict[key])

    db_user.calories_target = calc_calories(db_user)
    db_user.protein_target = calc_protein(db_user)
    db_user.updated_at = datetime.now()

    try:
        session.add(db_user)
        session.commit()
        session.refresh(db_user)
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail="Błąd zapisu profilu") from exc

    return {
        "status": "ok",
        "user_id": db_user.id,
        "nickname": db_user.nickname,
        "plan": db_user.plan,
        "role": db_user.role,
    }


@router.get("/profile")
def get_profile(user: UserDB = Depends(get_current_user)):
    """Zwraca pełny profil zalogowanego użytkownika."""
    result = user.to_profile_dict()
    result["basketball_profile"] = _canonical_basketball_profile(user)
    return result


def _canonical_basketball_profile(user: UserDB) -> dict:
    """Expose legacy profile values through the canonical fields without deleting them."""
    profile = user.get_dict("basketball_profile_json")
    position = profile.get("primary_position") if "primary_position" in profile else (profile.get("position") or user.basketball_position)
    if isinstance(position, str):
        code = position.split("—", 1)[0].strip().upper()
        if code in {"PG", "SG", "SF", "PF", "C"}:
            profile["primary_position"] = code
    hand = profile.get("dominant_hand") if "dominant_hand" in profile else profile.get("hand")
    if hand in {"Prawa", "Lewa", "Oburęczny"}:
        profile["dominant_hand"] = {"Prawa": "right", "Lewa": "left", "Oburęczny": "both"}[hand]
    elif hand in {"right", "left", "both"}:
        profile["dominant_hand"] = hand
    if "team" not in profile and profile.get("club"):
        profile["team"] = profile["club"]
    # Legacy verticalJump/reach semantics vary across old editors. Preserve these
    # source values as legacy fields; do not silently reinterpret them as reach data.
    legacy_jump = profile.get("legacy_vertical_jump_cm")
    if legacy_jump is None:
        legacy_jump = profile.get("verticalJump", profile.get("jump"))
    if isinstance(legacy_jump, (int, float)) and not isinstance(legacy_jump, bool):
        profile["legacy_vertical_jump_cm"] = legacy_jump
    return profile


@router.get("/basketball/profile", tags=["sport"])
def get_basketball_profile(user: UserDB = Depends(get_current_user)):
    return {"basketball_profile": _canonical_basketball_profile(user)}


@router.put("/basketball/profile", tags=["sport"])
def update_basketball_profile(
    payload: BasketballProfileUpdateRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    db_user = session.get(UserDB, user.id)
    if not db_user:
        raise HTTPException(status_code=404, detail="Użytkownik nie znaleziony")
    patch = payload.model_dump(exclude_unset=True)
    if not patch:
        raise HTTPException(status_code=422, detail="Nie podano żadnego pola do aktualizacji")
    profile = _canonical_basketball_profile(db_user)
    profile.update(patch)
    if "primary_position" in patch:
        db_user.basketball_position = patch["primary_position"]
        profile["position"] = patch["primary_position"]
    if "dominant_hand" in patch:
        profile["hand"] = {"right": "Prawa", "left": "Lewa", "both": "Oburęczny"}.get(patch["dominant_hand"])
    if "team" in patch:
        profile["club"] = patch["team"]
    db_user.set_dict("basketball_profile_json", profile)
    db_user.updated_at = datetime.now()
    session.add(db_user)
    session.commit()
    session.refresh(db_user)
    return {"status": "ok", "basketball_profile": _canonical_basketball_profile(db_user)}


@router.get("/basketball/measurements", tags=["sport"])
def get_basketball_measurements(
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    rows = session.exec(
        select(BasketballMeasurementDB)
        .where(BasketballMeasurementDB.user_id == user.id)
        .order_by(BasketballMeasurementDB.measured_on.desc(), BasketballMeasurementDB.created_at.desc())
    ).all()
    history = [row.to_dict() for row in rows]
    run_values: dict[str, dict[str, float]] = {}
    for row in rows:
        run_values.setdefault(row.test_run_id, {}).setdefault(row.measurement_type, row.value)
    for item in history:
        values = run_values[item["test_run_id"]]
        basis = values.get("standing_reach")
        item["jump_height_cm"] = round(values[item["measurement_type"]] - basis, 1) if (
            basis is not None and item["measurement_type"] in {"standing_jump_reach", "approach_jump_reach"}
        ) else None
    latest = {}
    for item in history:
        latest.setdefault(item["measurement_type"], item)
    return {"measurements": history, "latest": latest}


@router.post("/basketball/measurements", tags=["sport"])
def create_basketball_measurements(
    payload: BasketballMeasurementBatchRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    try:
        measured_on = date.fromisoformat(payload.date)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Nieprawidłowa data pomiaru") from exc
    types = [item.measurement_type for item in payload.measurements]
    if len(set(types)) != len(types):
        raise HTTPException(status_code=422, detail="Typ pomiaru może wystąpić tylko raz w jednym teście")
    values_by_type = {item.measurement_type: item.value for item in payload.measurements}
    standing_reach = values_by_type.get("standing_reach")
    has_jump_reach = any(key in values_by_type for key in ("standing_jump_reach", "approach_jump_reach"))
    if has_jump_reach and standing_reach is None:
        raise HTTPException(status_code=422, detail="Aby obliczyć wysokość wyskoku, zapisz w tym samym teście również zasięg stojąc")
    if standing_reach is not None:
        for jump_type in ("standing_jump_reach", "approach_jump_reach"):
            jump_reach = values_by_type.get(jump_type)
            if jump_reach is not None and not 0 <= jump_reach - standing_reach <= 150:
                raise HTTPException(status_code=422, detail="Zasięg wyskoku musi być co najmniej równy zasięgowi stojąc, a różnica nie może przekraczać 150 cm")
    rows = []
    for item in payload.measurements:
        if item.measurement_type == "standing_reach" and not 100 <= item.value <= 350:
            raise HTTPException(status_code=422, detail="Zasięg stojąc musi mieścić się w zakresie 100–350 cm")
        if item.measurement_type != "standing_reach" and not 100 <= item.value <= 450:
            raise HTTPException(status_code=422, detail="Zasięg wyskoku musi mieścić się w zakresie 100–450 cm")
        existing = session.exec(select(BasketballMeasurementDB).where(
            BasketballMeasurementDB.user_id == user.id,
            BasketballMeasurementDB.client_id == item.client_id,
        )).first()
        if existing:
            rows.append(existing)
            continue
        row = BasketballMeasurementDB(
            user_id=user.id, test_run_id=payload.test_run_id,
            measurement_type=item.measurement_type, value=item.value,
            unit=item.unit, measured_on=measured_on, source="manual",
            notes=item.notes, client_id=item.client_id,
        )
        session.add(row)
        rows.append(row)
    try:
        session.commit()
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail="Nie udało się zapisać pomiarów") from exc
    for row in rows:
        session.refresh(row)
    return {"status": "ok", "measurements": [row.to_dict() for row in rows]}


@router.put("/profile")
def update_profile(
    payload: ProfileUpdateRequest,
    user: UserDB = Depends(get_current_user),
):
    """Update only the authenticated user's profile and planning constraints."""
    with Session(engine) as session:
        db_user = session.get(UserDB, user.id)
        if not db_user:
            raise HTTPException(status_code=404, detail="Użytkownik nie znaleziony")

        scalar_fields = (
            "name", "age", "height", "weight", "target_weight", "gender",
            "goal", "frequency", "diet", "allergies", "meals_per_day", "notes",
        "sport_focus", "sport_specialization",
        "basketball_position", "training_experience", "strength_training_experience",
        "dumbbell_type", "dumbbell_max_kg_per_dumbbell", "dumbbell_increment_kg",
        "equipment", "health_limitations",
    )
        changed = False
        should_recalc_macros = False
        for field in scalar_fields:
            value = getattr(payload, field, None)
            if value is None:
                continue
            setattr(db_user, field, value)
            changed = True
            if field in {"age", "height", "weight", "goal", "frequency", "gender", "diet"}:
                should_recalc_macros = True

        list_fields = (
            "sports", "training_focus", "improvement_areas",
            "available_equipment", "avoid_exercises", "sport_training_days",
        )
        json_field_map = {
            "sports": "sports_json",
            "training_focus": "training_focus_json",
            "improvement_areas": "improvement_areas_json",
            "available_equipment": "available_equipment_json",
            "avoid_exercises": "avoid_exercises_json",
            "sport_training_days": "sport_training_days_json",
        }
        for field in list_fields:
            value = getattr(payload, field, None)
            if value is not None:
                if field in ("training_focus", "improvement_areas"):
                    # Zachowaj strukturę obiektów {name, score} dla priorytetów
                    # oraz kompatybilność ze starszymi profilami (zwykłe stringi).
                    # Pydantic konwertuje obiekty {name, score} na MusclePriority,
                    # więc obsługujemy zarówno dict, jak i instancje modelu.
                    # Zwykłe stringi pozostają stringami (wsteczna kompatybilność).
                    cleaned = []
                    for item in value:
                        if isinstance(item, str):
                            name = item.strip().lower()
                            if name:
                                cleaned.append(name)
                        elif isinstance(item, dict):
                            name = str(item.get("name") or item.get("area") or "").strip().lower()
                            score = item.get("score", item.get("priority", 0))
                            try:
                                score = int(score)
                            except (TypeError, ValueError):
                                score = 0
                            score = max(0, min(10, score))
                            if name:
                                cleaned.append({"name": name, "score": score})
                        elif hasattr(item, "name") and hasattr(item, "score"):
                            name = str(item.name or "").strip().lower()
                            score = item.score
                            try:
                                score = int(score)
                            except (TypeError, ValueError):
                                score = 0
                            score = max(0, min(10, score))
                            if name:
                                cleaned.append({"name": name, "score": score})
                else:
                    cleaned = [str(item).strip() for item in value if str(item).strip()]
                db_user.set_list(json_field_map[field], cleaned)
                changed = True

        if payload.training_locations is not None:
            db_user.set_list("training_locations_json", payload.training_locations)
            changed = True

        if payload.basketball_profile is not None:
            if not isinstance(payload.basketball_profile, dict):
                raise HTTPException(status_code=422, detail="Nieprawidłowy profil koszykarski")
            # Legacy athlete editor updates only its known keys. Merge them so
            # canonical profile fields and future additions survive old clients.
            existing_basketball_profile = db_user.get_dict("basketball_profile_json")
            existing_basketball_profile.update(payload.basketball_profile)
            db_user.set_dict("basketball_profile_json", existing_basketball_profile)
            changed = True

        if not changed:
            raise HTTPException(status_code=422, detail="Nie podano żadnego pola do aktualizacji")

        if should_recalc_macros:
            db_user.calories_target = calc_calories(db_user)
            db_user.protein_target = calc_protein(db_user)

        db_user.updated_at = datetime.now()
        session.add(db_user)
        session.commit()
        session.refresh(db_user)
        return {"status": "ok", "message": "Profil zaktualizowany", "profile": db_user.to_profile_dict()}

@router.put("/profile/nickname")
def change_nickname(
    payload: NicknameChangeRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    import re

    normalized = payload.new_nickname.strip().lower()
    if not re.match(r"^[a-z0-9_\-.]+$", normalized) or len(normalized) < 3:
        raise HTTPException(status_code=422, detail="Nieprawidłowy nick")

    existing = session.exec(select(UserDB).where(UserDB.nickname == normalized)).first()
    if existing and existing.id != user.id:
        raise HTTPException(status_code=409, detail="Ten nick jest już zajęty")

    db_user = session.get(UserDB, user.id)
    if not db_user:
        raise HTTPException(status_code=404, detail="Użytkownik nie znaleziony")

    old_nickname = db_user.nickname
    db_user.nickname = normalized
    db_user.user_key = f"native:nick:{normalized}"
    db_user.updated_at = datetime.now()
    session.add(db_user)
    try:
        session.commit()
        session.refresh(db_user)
    except IntegrityError:
        session.rollback()
        raise HTTPException(status_code=409, detail="Nick zajęty")

    return {"status": "ok", "old_nickname": old_nickname, "new_nickname": normalized}

@router.get("/dashboard")
def get_dashboard(user: UserDB = Depends(get_current_user)):
    """Zwraca pełny dashboard użytkownika — stats, macros, weight trend, streak."""
    with Session(engine) as session:
        logs = get_user_logs(user, session)
        return build_dashboard(user, logs)


@router.post("/checkin")
def daily_checkin(
    log: AppDailyCheckinRequest,
    user: UserDB = Depends(get_current_user),
):
    """
    Daily check-in — zaloguj posiłek, trening, nastrój, wagę.
    Automatycznie przyznaje XP, oblicza streak, przelicza macros.
    """
    with Session(engine) as session:
        today = date.today()  # ← Use date object instead of string
        existing = session.exec(
            select(DailyLogDB)
            .where(DailyLogDB.user_id == user.id)
            .where(DailyLogDB.log_date == today)
        ).first()

        if existing:
            # UPSERT — Update istniejący wpis
            if log.food:
                existing.food = log.food
            if log.workout:
                existing.workout = log.workout
            if log.mood:
                existing.mood = log.mood
            if log.weight is not None:
                existing.weight = log.weight
            if log.waist_cm is not None:
                existing.waist_cm = log.waist_cm
            if log.chest_cm is not None:
                existing.chest_cm = log.chest_cm
            # Nowe pola — aktualizuj tylko jeśli podane
            if log.sleep_hours is not None:
                existing.sleep_hours = log.sleep_hours
            if log.sleep_quality is not None:
                existing.sleep_quality = log.sleep_quality
            if log.sleep_start is not None:
                existing.sleep_start = log.sleep_start
            if log.sleep_end is not None:
                existing.sleep_end = log.sleep_end
            if log.energy_level is not None:
                existing.energy_level = log.energy_level
            # energy_score to alias energy_level
            if log.energy_score is not None:
                existing.energy_level = log.energy_score
            if log.stress_level is not None:
                existing.stress_level = log.stress_level
            if log.fatigue_score is not None:
                existing.fatigue_score = log.fatigue_score
            if log.mood_score is not None:
                existing.mood_score = log.mood_score
            if log.rpe is not None:
                existing.rpe = log.rpe
            if log.meals_eaten is not None:
                existing.meals_eaten = log.meals_eaten
            if log.workouts_done is not None:
                existing.workouts_done = log.workouts_done
            if log.notes is not None:
                existing.notes = log.notes
            # Woda — jeśli podana w ml, dodaj do water_liters
            if log.water_ml is not None:
                existing.water_liters = round(
                    (existing.water_liters or 0) + log.water_ml / 1000, 4
                )
            existing.logged_at = datetime.now()  # ← Use datetime object
            entry = existing
        else:
            # Nowy wpis
            entry = DailyLogDB(
                user_id=user.id,
                log_date=today,  # ← Use date object
                food=log.food,
                workout=log.workout,
                mood=log.mood,
                weight=log.weight,
                waist_cm=log.waist_cm,
                chest_cm=log.chest_cm,
                sleep_hours=log.sleep_hours,
                sleep_quality=log.sleep_quality,
                sleep_start=log.sleep_start,
                sleep_end=log.sleep_end,
                energy_level=log.energy_level or log.energy_score,
                stress_level=log.stress_level,
                fatigue_score=log.fatigue_score,
                mood_score=log.mood_score,
                rpe=log.rpe,
                meals_eaten=log.meals_eaten,
                workouts_done=log.workouts_done,
                notes=log.notes,
                water_liters=round(log.water_ml / 1000, 4) if log.water_ml else None,
            )

        session.add(entry)

        # ── XP awards ────────────────────────────────────────────────────────
        # ANTI-SPAM: Track czy to nowy wpis czy update
        is_new_entry = existing is None
        had_previous_workout = existing and existing.workout

        xp_earned = _XP_CHECKIN

        if log.water_ml is not None and log.water_ml >= 500:
            xp_earned += _XP_WATER_LOGGED
        
        if log.weight is not None:
            xp_earned += _XP_WEIGHT_LOGGED
            # Update last_weight_change
            prev_log = session.exec(
                select(DailyLogDB)
                .where(DailyLogDB.user_id == user.id)
                .where(DailyLogDB.log_date < today)
                .where(DailyLogDB.weight != None)
                .order_by(DailyLogDB.log_date.desc())
            ).first()
            if prev_log and prev_log.weight:
                user.last_weight_change = round(log.weight - prev_log.weight, 2)
            user.weight = log.weight
            user.calories_target = calc_calories(user)
            user.protein_target = calc_protein(user)

        # ANTI-SPAM: Award XP for workout ONLY once per day
        if log.workout and (is_new_entry or (not had_previous_workout)):
            xp_earned += _XP_WORKOUT_LOGGED

        if log.meals_eaten:
            xp_earned += min(log.meals_eaten * _XP_MEAL_LOGGED, 25)

        user.total_xp = (user.total_xp or 0) + xp_earned

        # Compute streak
        all_logs = list(session.exec(select(DailyLogDB).where(DailyLogDB.user_id == user.id)).all())
        all_logs.append(entry)
        user.streak_days = compute_streak_days_from_logs(all_logs)
        
        # Streak bonus
        if user.streak_days > 1:
            streak_bonus = min(user.streak_days * _XP_STREAK_BONUS, 100)
            user.total_xp += streak_bonus
            xp_earned += streak_bonus

        user.updated_at = datetime.now()  # ← Use datetime object
        session.add(user)
        session.commit()

        return {
            "status": "ok",
            "log": entry.to_dict(),
            "streak_days": user.streak_days,
            "xp_earned": xp_earned,
            "total_xp": user.total_xp,
            "level": __import__("app.fitness.calculations", fromlist=["_xp_to_level"])._xp_to_level(
                user.total_xp
            ),
        }



@router.get("/checkin-history")
def get_checkin_history(
    limit: int = 30,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """
    Zwraca historię check-inów użytkownika (ostatnie N dni).
    Używane do statystyk, wykresów i generowania planów.
    """
    logs = list(
        session.exec(
            select(DailyLogDB)
            .where(DailyLogDB.user_id == user.id)
            .order_by(DailyLogDB.log_date.desc())
        ).all()
    )[:max(1, min(limit, 365))]

    logs_with_data = [l for l in logs if any([
        l.sleep_hours, l.energy_level, l.stress_level,
        l.weight, l.mood_score, l.fatigue_score, l.rpe
    ])]

    avg_sleep = None
    avg_energy = None
    avg_stress = None
    avg_rpe = None

    sleep_vals = [l.sleep_hours for l in logs if l.sleep_hours is not None]
    energy_vals = [l.energy_level for l in logs if l.energy_level is not None]
    stress_vals = [l.stress_level for l in logs if l.stress_level is not None]
    rpe_vals = [l.rpe for l in logs if l.rpe is not None]

    if sleep_vals:
        avg_sleep = round(sum(sleep_vals) / len(sleep_vals), 1)
    if energy_vals:
        avg_energy = round(sum(energy_vals) / len(energy_vals), 1)
    if stress_vals:
        avg_stress = round(sum(stress_vals) / len(stress_vals), 1)
    if rpe_vals:
        avg_rpe = round(sum(rpe_vals) / len(rpe_vals), 1)

    return {
        "logs": [l.to_dict() for l in logs],
        "stats": {
            "total_checkins": len(logs),
            "checkins_with_data": len(logs_with_data),
            "avg_sleep_hours": avg_sleep,
            "avg_energy_level": avg_energy,
            "avg_stress_level": avg_stress,
            "avg_rpe": avg_rpe,
            "streak_days": user.streak_days,
        }
    }


@router.post("/exercise-result")
def log_exercise_result(
    req: ExerciseResultRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Zaloguj wynik ćwiczenia — nazwa, serie, powtórzenia, ciężar, RPE."""
    session_date = req.session_date or date.today()  # ← Use date object
    decision = decision_for_user(user=user, db=session, target_date=session_date)
    if not training_execution_allowed(decision):
        raise HTTPException(
            status_code=409,
            detail={
                "code": "TRAINING_EXECUTION_BLOCKED",
                "decision": decision["decision"],
                "priority": decision["priority"],
                "action": decision["action"],
                "reason_codes": decision["reason_codes"],
            },
        )

    result = ExerciseResultDB(
        user_id=user.id,
        exercise_name=req.exercise_name,
        session_date=session_date,  # ← date object
        sets=req.sets,
        reps=req.reps,
        weight_kg=req.weight_kg,
        rpe=req.rpe,
        notes=req.notes,
    )

    with Session(engine) as session:
        session.add(result)
        session.commit()
        session.refresh(result)

    return {
        "status": "ok",
        "result": result.to_dict(),
        "message": f"Ćwiczenie '{req.exercise_name}' zalogowane",
    }


@router.get("/exercise-history", tags=["exercise"])
def get_exercise_history(
    exercise_name: Optional[str] = None,
    limit: int = 20,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Zwraca historię wyników ćwiczeń z sugestią progresji."""
    try:
        query = select(ExerciseResultDB).where(ExerciseResultDB.user_id == user.id)
        if exercise_name:
            query = query.where(ExerciseResultDB.exercise_name == exercise_name)
        results = list(
            session.exec(query.order_by(ExerciseResultDB.session_date.desc())).all()
        )[:limit]

        progression = None
        if exercise_name and results:
            progression = suggest_progression(exercise_name, results)

        return {
            "results": [result.to_dict() for result in results],
            "progression": progression,
        }
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=500, detail="Database error — please try again later") from exc


@router.get("/progression-summary", tags=["exercise"])
def get_progression_summary(
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Zwraca podsumowanie progresji dla wszystkich ćwiczeń użytkownika."""
    try:
        all_results = list(
            session.exec(
                select(ExerciseResultDB)
                .where(ExerciseResultDB.user_id == user.id)
                .order_by(ExerciseResultDB.session_date.desc())
            ).all()
        )

        by_exercise: dict[str, list[ExerciseResultDB]] = {}
        for result in all_results:
            by_exercise.setdefault(result.exercise_name, []).append(result)

        summary = []
        for name, history in by_exercise.items():
            summary.append(
                {
                    "exercise_name": name,
                    "total_sessions": len(history),
                    "last_session": history[0].to_dict(),
                    "progression": suggest_progression(name, history),
                }
            )

        return {"exercises": summary, "total_exercises_tracked": len(summary)}
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=500, detail="Database error — please try again later") from exc


@router.post("/water", tags=["checkin"])
def app_log_water(
    body: WaterLogRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """
    Inkrementuje spożycie wody w DailyLogDB dla bieżącego dnia.
    Body: {"ml": 250}
    """
    ml = int(body.ml)
    if ml <= 0:
        raise HTTPException(status_code=400, detail="Ilość wody musi być większa niż 0 ml.")
    if ml > 5000:
        raise HTTPException(status_code=400, detail="Maksymalna jednorazowa porcja to 5000 ml.")

    liters_to_add = round(ml / 1000, 4)
    today = date.today()

    try:
        db_user = session.get(UserDB, user.id)
        if not db_user:
            raise HTTPException(status_code=404, detail="Użytkownik nie znaleziony")

        existing = session.exec(
            select(DailyLogDB)
            .where(DailyLogDB.user_id == db_user.id)
            .where(DailyLogDB.log_date == today)
        ).first()

        prev_total = existing.water_liters if existing else 0
        if existing:
            existing.water_liters = round((existing.water_liters or 0) + liters_to_add, 4)
            existing.logged_at = datetime.now()
            session.add(existing)
            total_liters = existing.water_liters
        else:
            entry = DailyLogDB(
                user_id=db_user.id,
                log_date=today,
                water_liters=liters_to_add,
            )
            session.add(entry)
            total_liters = liters_to_add

        xp_info = {}
        if prev_total == 0:
            db_user.total_xp = (db_user.total_xp or 0) + _XP_WATER_LOGGED
            session.add(db_user)
            xp_info = {"xp_earned": _XP_WATER_LOGGED, "total_xp": db_user.total_xp}

        session.commit()
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail="Database error — please try again later") from exc

    return {
        "status": "ok",
        "added_ml": ml,
        "water_liters_today": total_liters,
        "water_ml_today": round(total_liters * 1000),
        **xp_info,
    }


@router.get("/xp", tags=["gamification"])
def get_xp(user: UserDB = Depends(get_current_user)):
    """Zwraca poziom XP, level i postęp do następnego poziomu."""
    return {
        "total_xp": user.total_xp,
        **_xp_to_next_level(user.total_xp),
        "injuries": [item.strip() for item in (user.injuries or "").split(",") if item.strip()],
    }


@router.post("/sport/attempt", tags=["sport"])
def create_sport_attempt(
    payload: SportAttemptRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    row = _save_sport_attempt(payload, user, session)
    return {"status": "ok", "attempt": row.to_dict(), "idempotent": row.client_id == payload.client_id}


@router.post("/sport/attempts", tags=["sport"])
def create_sport_attempts(
    payload: SportAttemptBatchRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    rows = [_save_sport_attempt(item, user, session) for item in payload.attempts]
    return {"status": "ok", "attempts": [row.to_dict() for row in rows]}


@router.post("/sport/test-run", tags=["sport"])
def create_sport_test_run(
    payload: SportAttemptBatchRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    test_run_id = f"test_{uuid4().hex}"
    rows = []
    for item in payload.attempts:
        item.test_run_id = item.test_run_id or test_run_id
        item.source = "test"
        rows.append(_save_sport_attempt(item, user, session))
    return {"status": "ok", "test_run_id": test_run_id, "attempts": [row.to_dict() for row in rows]}


@router.get("/sport/attempts", tags=["sport"])
def get_sport_attempts(
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    _legacy_sport_attempts(user, session)
    rows = session.exec(
        select(SportAttemptDB)
        .where(SportAttemptDB.user_id == user.id)
        .order_by(SportAttemptDB.attempt_date.desc(), SportAttemptDB.created_at.desc())
    ).all()
    return {"attempts": [row.to_dict() for row in rows]}


@router.delete("/sport/attempt/{attempt_id}", tags=["sport"])
def delete_sport_attempt(
    attempt_id: str,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    row = session.get(SportAttemptDB, attempt_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Próba nie istnieje")
    if row.client_id and row.client_id.startswith("legacy-assessment:"):
        db_user = session.get(UserDB, user.id)
        if db_user:
            profile = db_user.get_dict("basketball_profile_json")
            deleted = list(profile.get("deleted_legacy_client_ids") or [])
            if row.client_id not in deleted:
                deleted.append(row.client_id)
            profile["deleted_legacy_client_ids"] = deleted
            profile["legacy_attempts_materialized"] = True
            db_user.set_dict("basketball_profile_json", profile)
            session.add(db_user)
    session.delete(row)
    session.commit()
    return {"status": "ok", "deleted_id": attempt_id}


@router.post("/sport/logs/bulk-delete", tags=["sport"])
def bulk_delete_sport_logs(
    payload: dict,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Safely delete selected or all Sport history entries (SportAttemptDB & DrillResultDB) for the current user."""
    delete_all = bool(payload.get("delete_all"))
    raw_ids = payload.get("ids") or []
    if not isinstance(raw_ids, list):
        raise HTTPException(status_code=422, detail="Nieprawidłowa lista identyfikatorów")
    target_ids = {str(item).strip() for item in raw_ids if str(item).strip()}
    if not delete_all and not target_ids:
        raise HTTPException(status_code=422, detail="Nie wybrano żadnych wpisów do usunięcia")

    if delete_all:
        attempts = list(session.exec(select(SportAttemptDB).where(SportAttemptDB.user_id == user.id)).all())
        drills = list(session.exec(select(DrillResultDB).where(DrillResultDB.user_id == user.id)).all())
    else:
        attempts = list(session.exec(
            select(SportAttemptDB)
            .where(SportAttemptDB.user_id == user.id)
            .where(SportAttemptDB.id.in_(target_ids))
        ).all())
        drills = list(session.exec(
            select(DrillResultDB)
            .where(DrillResultDB.user_id == user.id)
            .where(DrillResultDB.id.in_(target_ids))
        ).all())

    legacy_ids_to_record: list[str] = []
    deleted_count = 0
    for row in attempts:
        if row.client_id and row.client_id.startswith("legacy-assessment:"):
            legacy_ids_to_record.append(row.client_id)
        session.delete(row)
        deleted_count += 1
    for row in drills:
        session.delete(row)
        deleted_count += 1

    if legacy_ids_to_record:
        db_user = session.get(UserDB, user.id)
        if db_user:
            profile = db_user.get_dict("basketball_profile_json")
            deleted_legacy = list(profile.get("deleted_legacy_client_ids") or [])
            for cid in legacy_ids_to_record:
                if cid not in deleted_legacy:
                    deleted_legacy.append(cid)
            profile["deleted_legacy_client_ids"] = deleted_legacy
            profile["legacy_attempts_materialized"] = True
            db_user.set_dict("basketball_profile_json", profile)
            session.add(db_user)

    session.commit()
    return {"status": "ok", "deleted_count": deleted_count}


@router.get("/sport/ratings", tags=["sport"])
def get_sport_ratings(
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    _legacy_sport_attempts(user, session)
    rows = session.exec(select(SportAttemptDB).where(SportAttemptDB.user_id == user.id)).all()
    return calculate_sport_ratings(rows, basketball_profile=_canonical_basketball_profile(user))


@router.post("/drill-result")
def log_drill_result(
    req: DrillResultRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Zaloguj wynik drilla sportowego — nazwa, sukces/próby, czas, dystans, RPE."""
    session_date = _resolve_session_date(req.session_date)
    eff_success = req.effective_success_count
    eff_attempts = req.effective_total_attempts
    accuracy_pct = round(eff_success / eff_attempts * 100) if eff_attempts > 0 else None
    target_reached = bool(
        accuracy_pct is not None
        and req.target_pct is not None
        and accuracy_pct >= req.target_pct
    )
    xp_earned = 20 + (15 if target_reached else 0)

    try:
        db_user = session.get(UserDB, user.id)
        if not db_user:
            raise HTTPException(status_code=404, detail="Użytkownik nie znaleziony")

        drill = DrillResultDB(
            user_id=db_user.id,
            drill_name=req.drill_name,
            drill_category=req.drill_category,
            drill_sport=req.drill_sport,
            target_pct=req.target_pct,
            session_date=session_date,
            success_count=eff_success,
            total_attempts=eff_attempts,
            rpe=req.rpe,
            notes=req.notes,
            time_seconds=req.time_seconds,
            distance_meters=req.distance_meters,
            duration_seconds=req.duration_seconds,
            weight_kg=req.weight_kg,
        )
        session.add(drill)
        db_user.total_xp = (db_user.total_xp or 0) + xp_earned
        db_user.updated_at = datetime.now()
        session.add(db_user)
        session.commit()
        session.refresh(drill)
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail="Database error — please try again later") from exc

    return {
        "status": "ok",
        "drill": drill.to_dict(),
        "accuracy_pct": accuracy_pct,
        "target_reached": target_reached,
        "xp_earned": xp_earned,
        "message": f"Drill '{req.drill_name}' zalogowany",
    }


@router.get("/drills/catalog", tags=["sport"])
def get_drill_catalog(
    sport: Optional[str] = None,
    category: Optional[str] = None,
    level: Optional[str] = None,
    q: Optional[str] = None,
    user: UserDB = Depends(get_current_user),
):
    """Browse the canonical basketball drill catalog."""
    sport_norm = (sport or "").strip().lower()
    if sport_norm and sport_norm not in {"koszykówka", "basketball"}:
        return {"sport": sport, "categories": [], "drills": []}

    drills = list_basketball_drills(q=q, category=category, level=level)
    return {
        "sport": "koszykówka",
        "categories": basketball_categories(),
        "drills": drills,
    }


@router.get("/drills/catalog/{drill_id}", tags=["sport"])
def get_drill_detail(drill_id: str, user: UserDB = Depends(get_current_user)):
    """Open one canonical drill by stable ID."""
    drill = get_basketball_drill(drill_id)
    if not drill:
        raise HTTPException(status_code=404, detail="Drill not found")
    return drill


@router.get("/drills/search", tags=["sport"])
def search_drills(
    sport: Optional[str] = None,
    category: Optional[str] = None,
    level: Optional[str] = None,
    q: Optional[str] = None,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Wyszukuje drille z historii użytkownika i kanonicznego katalogu."""
    try:
        q_norm = (q or "").strip().lower()
        sport_norm = (sport or "").strip().lower()
        category_norm = (category or "").strip().lower()

        rows = list(
            session.exec(
                select(DrillResultDB)
                .where(DrillResultDB.user_id == user.id)
                .order_by(DrillResultDB.logged_at.desc())
            ).all()
        )
        user_drills_map: dict[str, dict[str, Any]] = {}
        for row in rows:
            name_key = row.drill_name.strip().lower()
            if q_norm and q_norm not in name_key:
                continue
            if name_key not in user_drills_map:
                user_drills_map[name_key] = {
                    "name": row.drill_name,
                    "last_session": row.session_date.isoformat(),
                    "total_sessions": 0,
                }
            user_drills_map[name_key]["total_sessions"] += 1

        catalog_drills = (
            list_basketball_drills(q=q, category=category, level=level)
            if not sport_norm or sport_norm in {"koszykówka", "basketball"}
            else []
        )

        return {
            "user_drills": list(user_drills_map.values()),
            "catalog_drills": catalog_drills,
        }
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=500, detail="Database error — please try again later") from exc


@router.get("/drill-history", tags=["sport"])
def get_drill_history(
    drill_name: Optional[str] = None,
    limit: int = 20,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """
    GET /app/drill-history?drill_name=...&limit=20

    Zawsze zwraca HTTP 200.
    Pusty wynik → {"results": [], "progressions": {}} zamiast 500.
    """
    limit = max(1, min(limit, 200))

    try:
        query = select(DrillResultDB).where(DrillResultDB.user_id == user.id)
        if drill_name and drill_name.strip():
            query = query.where(DrillResultDB.drill_name == drill_name.strip())

        query = query.order_by(DrillResultDB.session_date.desc())
        results = list(session.exec(query).all())[:limit]

        if not results:
            print(
                f"[FitAI][get_drill_history] user_id={user.id} drill='{drill_name}' "
                f"— brak wyników w bazie, zwracam []"
            )
            return {"results": [], "progressions": {}}

        by_name: dict[str, list] = {}
        for result in results:
            by_name.setdefault(result.drill_name, []).append(result)

        progressions = {}
        for name, history in by_name.items():
            try:
                progressions[name] = suggest_drill_progression(name, history)
            except Exception as prog_exc:
                print(
                    f"[FitAI][get_drill_history] WARN progresja drill='{name}' "
                    f"— {type(prog_exc).__name__}: {prog_exc}"
                )
                progressions[name] = {"tip": "Brak danych do analizy progresji."}

        print(
            f"[FitAI][get_drill_history] user_id={user.id} drill='{drill_name}' "
            f"— wyniki={len(results)} unique_drills={len(by_name)}"
        )
        return {
            "results": [result.to_dict() for result in results],
            "progressions": progressions,
        }
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=500, detail="Database error — please try again later") from exc


    except Exception as exc:
        print(
            f"[FitAI][get_drill_history] ERROR user_id={user.id} drill='{drill_name}' "
            f"— {type(exc).__name__}: {exc}"
        )
        return {"results": [], "progressions": {}}


@router.delete("/drill-result/{drill_id}", tags=["sport"])
def delete_drill_result(
    drill_id: str,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Usuń wyłącznie własny wynik drilla."""
    drill = session.get(DrillResultDB, drill_id)
    if not drill or drill.user_id != user.id:
        raise HTTPException(status_code=404, detail="Wynik drilla nie został znaleziony")
    try:
        session.delete(drill)
        session.commit()
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail="Błąd usuwania wyniku drilla") from exc
    return {"status": "ok", "deleted_id": drill_id}


@router.post("/sport-config")
def configure_sport(
    req: SportConfigRequest,
    user: UserDB = Depends(get_current_user),
):
    from app.plan.deterministic import _normalize_weekday
    """Konfiguruj sport, dni treningowe i opcjonalne zarezerwowane godziny."""
    normalized_days = [_normalize_weekday(day) for day in req.sport_training_days]
    if any(day is None for day in normalized_days):
        raise HTTPException(status_code=422, detail="Podaj prawidłowe dni tygodnia po polsku.")
    canonical_days = list(dict.fromkeys(day for day in normalized_days if day is not None))
    canonical_windows = {}
    for raw_day, window in req.sport_training_windows.items():
        day = _normalize_weekday(raw_day)
        if day is None or day not in canonical_days:
            raise HTTPException(
                status_code=422,
                detail="Godziny treningu sportowego muszą należeć do skonfigurowanego dnia sportowego.",
            )
        canonical_windows[day] = window.model_dump()

    # Intensities are optional per declared sport day. Unknown/missing intensity
    # means "not declared" — never inferred from position or sport type.
    canonical_intensities: dict[str, str] = {}
    for day in canonical_days:
        raw_int = (req.sport_training_intensities or {}).get(day, "")
        if raw_int in {"light", "moderate", "demanding"}:
            canonical_intensities[day] = raw_int

    with Session(engine) as session:
        db_user = upsert_user_from_profile(
            user.user_key,
            {
                "sport_focus": req.sport_focus,
                "sport_specialization": req.sport_specialization,
                "sport_training_days": canonical_days,
            },
            session,
        )
        db_user.set_dict("sport_training_schedule_json", {
            "windows": canonical_windows,
            "intensities": canonical_intensities,
        })
        db_user.updated_at = datetime.now()
        session.add(db_user)
        session.commit()
        session.refresh(db_user)
        return {
            "status": "ok",
            "message": "Sport konfiguracja zaktualizowana",
            "sport_focus": db_user.sport_focus,
            "sport_specialization": db_user.sport_specialization,
            "sport_training_days": db_user.get_list("sport_training_days_json"),
            "sport_training_windows": db_user.get_dict("sport_training_schedule_json").get("windows", {}),
            "sport_training_intensities": db_user.get_dict("sport_training_schedule_json").get("intensities", {}),
        }


# ────────────────────────────────────────────────────────────────────────────
# Etap E — Postępy: Cele i agregacje statystyk
# ────────────────────────────────────────────────────────────────────────────




def _estimate_1rm(weight_kg: float, reps: int) -> float:
    """Epley formula: 1RM ≈ weight * (1 + reps/30)."""
    if reps <= 0:
        return weight_kg
    return round(weight_kg * (1 + reps / 30), 1)


@router.get("/stats")
def get_progress_stats(
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Agregacje postępów użytkownika: siła, rzuty, assessments, cele."""
    uid = user.id

    # ── 1. Siła: agregacja po exercise_key z TrainingSetResultDB ─────────────
    strength_raw = list(
        session.exec(
            select(TrainingSetResultDB)
            .where(TrainingSetResultDB.user_id == uid)
            .where(TrainingSetResultDB.completed == True)  # noqa: E712
            .order_by(TrainingSetResultDB.logged_at)
        ).all()
    )
    strength_by_key: dict[str, dict] = {}
    for row in strength_raw:
        key = row.exercise_key
        if key not in strength_by_key:
            strength_by_key[key] = {
                "exercise_key": key,
                "exercise_name": getattr(row, "exercise_name", key),
                "best_weight_kg": 0.0,
                "best_reps": 0,
                "estimated_1rm": 0.0,
            }
        entry = strength_by_key[key]
        w = row.actual_weight_kg or 0.0
        r = row.actual_reps or 0
        if w > entry["best_weight_kg"] or (w == entry["best_weight_kg"] and r > entry["best_reps"]):
            entry["best_weight_kg"] = w
            entry["best_reps"] = r
            entry["estimated_1rm"] = _estimate_1rm(w, r)

    strength_progression = list(strength_by_key.values())

    # ── 2. Rzuty: agregacja z DrillResultDB ──────────────────────────────────
    drill_rows = list(
        session.exec(
            select(DrillResultDB)
            .where(DrillResultDB.user_id == uid)
            .where(DrillResultDB.total_attempts > 0)
            .order_by(DrillResultDB.session_date)
        ).all()
    )
    total_attempts = sum(r.total_attempts for r in drill_rows)
    total_made = sum(r.success_count for r in drill_rows)
    accuracy_pct = round(total_made / total_attempts * 100, 1) if total_attempts > 0 else 0.0
    shooting_history = [
        {
            "date": r.session_date.isoformat(),
            "drill_name": r.drill_name,
            "attempts": r.total_attempts,
            "made": r.success_count,
            "accuracy_pct": round(r.success_count / r.total_attempts * 100, 1),
        }
        for r in drill_rows
    ]
    shooting_stats = {
        "total_attempts": total_attempts,
        "total_made": total_made,
        "accuracy_pct": accuracy_pct,
        "history": shooting_history,
    }

    # ── 3. Assessment history ─────────────────────────────────────────────────
    assessment_rows = list(
        session.exec(
            select(AssessmentDB)
            .where(AssessmentDB.user_id == uid)
            .order_by(AssessmentDB.assessment_date)
        ).all()
    )
    assessment_history = [
        {
            "id": a.id,
            "version": a.assessment_version,
            "date": a.assessment_date.isoformat(),
            "training_level": a.training_level,
            "vertical_jump_cm": a.vertical_jump_cm,
            "sprint_30m_seconds": a.sprint_30m_seconds,
            "shooting_pct": a.shooting_pct,
            "free_throw_pct": a.free_throw_pct,
            "recovery_score": a.recovery_score,
        }
        for a in assessment_rows
    ]

    # ── 4. Cele z obliczonym postępem ─────────────────────────────────────────
    goal_rows = list(
        session.exec(
            select(GoalDB)
            .where(GoalDB.user_id == uid)
            .where(GoalDB.status == "active")
            .order_by(GoalDB.priority.desc())
        ).all()
    )

    def _current_value_for_goal(goal: GoalDB) -> Optional[float]:
        """Wyciąga aktualną wartość metryki na podstawie metric_key."""
        if not goal.metric_key:
            return None
        mk = goal.metric_key
        # Szukaj w TrainingSetResultDB
        if mk in ("best_weight_kg", "best_reps", "estimated_1rm"):
            if not goal.goal_type:
                return None
            # Próbuj znaleźć rekord dla ćwiczenia pasującego do goal_type
            matching = [e for e in strength_progression
                        if goal.goal_type.lower() in e["exercise_key"].lower()
                        or goal.goal_type.lower() in e["exercise_name"].lower()]
            if not matching:
                matching = strength_progression  # fallback: weź globalnie najlepszy
            if not matching:
                return None
            vals = [e[mk] for e in matching if mk in e]
            return max(vals) if vals else None
        if mk == "accuracy_pct":
            return accuracy_pct if total_attempts > 0 else None
        if mk == "vertical_jump_cm":
            last = next((a["vertical_jump_cm"] for a in reversed(assessment_history)
                         if a["vertical_jump_cm"] is not None), None)
            return last
        return None

    def _progress_pct(baseline: Optional[float], target: Optional[float], current: Optional[float]) -> Optional[float]:
        if baseline is None or target is None or current is None:
            return None
        span = target - baseline
        if span == 0:
            return 100.0 if current >= target else 0.0
        return round(min(max((current - baseline) / span * 100, 0), 100), 1)

    goals_out = []
    for g in goal_rows:
        current = _current_value_for_goal(g)
        progress = _progress_pct(g.baseline_value, g.target_value, current)
        goals_out.append({
            "id": g.id,
            "goal_type": g.goal_type,
            "title": g.title,
            "metric_key": g.metric_key,
            "baseline_value": g.baseline_value,
            "target_value": g.target_value,
            "current_value": current,
            "progress_pct": progress,
            "priority": g.priority,
            "status": g.status,
        })

    return {
        "strength_progression": strength_progression,
        "shooting_stats": shooting_stats,
        "assessment_history": assessment_history,
        "goals": goals_out,
    }
