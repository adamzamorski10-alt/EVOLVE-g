"""Goals API and deterministic metric progress."""
from __future__ import annotations

from datetime import date, datetime
from math import isfinite
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from app.auth.dependencies import get_current_user
from app.database import get_session
from app.fitness.sport_scoring import calculate_sport_ratings
from app.models import DrillResultDB, GoalDB, SportAttemptDB, TrainingSessionDB, TrainingSetResultDB, UserDB
from app.sports.drills import get_basketball_drill
from app.schemas import GoalCreateRequest, GoalUpdateRequest
from app.goals.training_state import build_goal_training_state
from app.goals.service import (
    SUPPORTED_METRICS, calculate_progress, create_goal, get_goal_for_user,
    list_goals_for_user, transition_goal, validate_metric_key, validate_goal_type,
)

router = APIRouter(prefix="/app/goals", tags=["goals"])


def _parse_date(value: str | None, field: str) -> date | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail=f"Nieprawidłowa data: {field}")


def _serialize(goal: GoalDB) -> dict:
    return {
        "id": goal.id, "goal_type": goal.goal_type, "title": goal.title,
        "description": goal.description, "status": goal.status,
        "start_date": goal.start_date.isoformat(),
        "target_date": goal.target_date.isoformat() if goal.target_date else None,
        "completed_at": goal.completed_at.isoformat() if goal.completed_at else None,
        "archived_at": goal.archived_at.isoformat() if goal.archived_at else None,
        "priority": goal.priority, "metric_key": goal.metric_key,
        "baseline_value": goal.baseline_value, "target_value": goal.target_value,
        "metadata": goal.metadata_dict(),
        "created_at": goal.created_at.isoformat(), "updated_at": goal.updated_at.isoformat(),
    }




def _validate_metric_values(metric: str | None, baseline: float | None, target: float | None) -> None:
    if metric is None:
        if baseline is not None or target is not None:
            raise ValueError("metric_key is required for metric values")
        return
    if target is None:
        raise ValueError("target_value is required when metric_key is set")
    if metric in {"best_weight_kg", "total_volume_kg", "sessions", "training_days", "best_reps_at_best_weight"} and target < 0:
        raise ValueError("target_value cannot be negative for this metric")
    if metric == "average_rpe" and not 1 <= target <= 10:
        raise ValueError("average_rpe target must be between 1 and 10")
    if metric in {"sport_skill_rating", "sport_raw_pct"} and not 0 <= target <= 100:
        raise ValueError(f"{metric} target must be between 0 and 100")
    if metric == "sport_drill_reps" and target <= 0:
        raise ValueError("sport_drill_reps target must be greater than 0")

def _owned_or_404(db: Session, user: UserDB, goal_id: str) -> GoalDB:
    row = get_goal_for_user(db, user, goal_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Cel nie istnieje")
    return row


@router.get("/metrics")
def get_goal_metrics(user: UserDB = Depends(get_current_user)):
    return {"metrics": [{"key": key, **value} for key, value in sorted(SUPPORTED_METRICS.items())]}


@router.post("")
def create_goal_api(
    payload: GoalCreateRequest,
    user: UserDB = Depends(get_current_user),
    db: Session = Depends(get_session),
):
    try:
        start = _parse_date(payload.start_date, "start_date") or date.today()
        target_date = _parse_date(payload.target_date, "target_date")
        metric = validate_metric_key(payload.metric_key)
        _validate_metric_values(metric, payload.baseline_value, payload.target_value)
        duplicate = db.exec(select(GoalDB).where(GoalDB.user_id == user.id).where(GoalDB.goal_type == payload.goal_type.strip().lower()).where(GoalDB.title == payload.title.strip()).where(GoalDB.status == "active")).first()
        if duplicate:
            raise HTTPException(status_code=409, detail="Aktywny cel o tej nazwie i typie już istnieje")
        goal = create_goal(db, user, goal_type=payload.goal_type, title=payload.title,
                           description=payload.description, start_date=start,
                           target_date=target_date, priority=payload.priority,
                           metadata=payload.metadata)
        goal.metric_key, goal.baseline_value, goal.target_value = metric, payload.baseline_value, payload.target_value
        goal.updated_at = datetime.now()
        db.add(goal); db.commit(); db.refresh(goal)
        return _serialize(goal)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.get("")
def list_goals_api(
    status: str | None = None,
    user: UserDB = Depends(get_current_user),
    db: Session = Depends(get_session),
):
    try:
        rows = list_goals_for_user(db, user, status=status)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return {"count": len(rows), "goals": [_serialize(row) for row in rows]}


@router.get("/{goal_id}")
def get_goal_api(goal_id: str, user: UserDB = Depends(get_current_user), db: Session = Depends(get_session)):
    return _serialize(_owned_or_404(db, user, goal_id))


@router.patch("/{goal_id}")
def update_goal_api(
    goal_id: str, payload: GoalUpdateRequest,
    user: UserDB = Depends(get_current_user),
    db: Session = Depends(get_session),
):
    goal = _owned_or_404(db, user, goal_id)
    data = payload.model_dump(exclude_unset=True)
    try:
        if "goal_type" in data: goal.goal_type = validate_goal_type(data["goal_type"])
        if "title" in data: goal.title = str(data["title"]).strip()
        if not goal.title or len(goal.title) > 200: raise ValueError("Goal title must contain 1-200 characters")
        if "description" in data: goal.description = data["description"] or ""
        if "start_date" in data: goal.start_date = _parse_date(data["start_date"], "start_date") or goal.start_date
        if "target_date" in data: goal.target_date = _parse_date(data["target_date"], "target_date")
        if goal.target_date and goal.target_date < goal.start_date: raise ValueError("Goal target_date cannot precede start_date")
        if "priority" in data: goal.priority = data["priority"]
        if "metric_key" in data: goal.metric_key = validate_metric_key(data["metric_key"])
        if "baseline_value" in data: goal.baseline_value = data["baseline_value"]
        if "target_value" in data: goal.target_value = data["target_value"]
        _validate_metric_values(goal.metric_key, goal.baseline_value, goal.target_value)
        if "metadata" in data: 
            import json
            goal.metadata_json = json.dumps(data["metadata"] or {}, ensure_ascii=False, sort_keys=True)
        if "status" in data: goal = transition_goal(db, user, goal.id, data["status"])
        goal.updated_at = datetime.now()
        db.add(goal); db.commit(); db.refresh(goal)
        return _serialize(goal)
    except (ValueError, LookupError) as exc:
        db.rollback()
        raise HTTPException(status_code=422 if isinstance(exc, ValueError) else 404, detail=str(exc))


@router.delete("/{goal_id}")
def delete_goal_api(goal_id: str, user: UserDB = Depends(get_current_user), db: Session = Depends(get_session)):
    goal = _owned_or_404(db, user, goal_id)
    try:
        goal = transition_goal(db, user, goal.id, "archived")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return {"archived": True, "goal": _serialize(goal)}


_CANONICAL_CATEGORY_ALIASES: dict[str, set[str]] = {
    "rzuty za 3 punkty": {"rzuty za 3 punkty", "three"},
    "three": {"rzuty za 3 punkty", "three"},
    "rzuty wolne": {"rzuty wolne", "free"},
    "free": {"rzuty wolne", "free"},
    "półdystans": {"półdystans", "mid"},
    "mid": {"półdystans", "mid"},
    "wykończenia spod kosza": {"wykończenia spod kosza", "layup"},
    "wykończenia kontaktowe": {"wykończenia kontaktowe", "layup"},
    "layup": {"wykończenia spod kosza", "wykończenia kontaktowe", "layup"},
    "ball handling": {"ball handling", "handle"},
    "zmiany kierunku i tempa": {"zmiany kierunku i tempa", "handle"},
    "handle": {"ball handling", "zmiany kierunku i tempa", "handle"},
    "obrona": {"obrona", "defense"},
    "defense": {"obrona", "defense"},
    "szybkość i zwinność": {"szybkość i zwinność", "speed"},
    "speed": {"szybkość i zwinność", "speed"},
    "wyskok i przygotowanie atletyczne": {"wyskok i przygotowanie atletyczne", "jump"},
    "jump": {"wyskok i przygotowanie atletyczne", "jump"},
}


def _category_matches(target_category: str, candidate_category: str | None, drill_id: str | None = None) -> bool:
    """Match strictly via canonical catalog drill category or explicit category aliases; never guess from names."""
    target_norm = target_category.strip().lower()
    if not target_norm:
        return False
    allowed = _CANONICAL_CATEGORY_ALIASES.get(target_norm, {target_norm})

    resolved_cat = None
    if drill_id:
        drill = get_basketball_drill(drill_id)
        if drill and drill.get("category"):
            resolved_cat = str(drill["category"]).strip().lower()
    if resolved_cat is None and candidate_category:
        resolved_cat = candidate_category.strip().lower()

    return bool(resolved_cat and resolved_cat in allowed)


def _drill_rep_snapshots(db: Session, user: UserDB, goal: GoalDB) -> list[dict[str, Any]]:
    """Build cumulative repetition snapshots for a basketball category or legacy drill goal."""
    meta = goal.metadata_dict()
    drill_category = str(meta.get("drill_category") or "").strip()
    drill_id = str(meta.get("drill_id") or "").strip()
    drill_name = str(meta.get("drill_name") or "").strip()
    if not drill_category and not drill_id and not drill_name:
        return []

    end_date = goal.target_date
    attempt_query = (
        select(SportAttemptDB)
        .where(SportAttemptDB.user_id == user.id)
        .where(SportAttemptDB.attempt_date >= goal.start_date)
    )
    if end_date:
        attempt_query = attempt_query.where(SportAttemptDB.attempt_date <= end_date)
    attempts = list(db.exec(attempt_query.order_by(SportAttemptDB.attempt_date.asc(), SportAttemptDB.created_at.asc())).all())

    session_ids = {row.session_id for row in attempts if row.session_id}
    completed_sessions: set[str] = set()
    if session_ids:
        completed_sessions = {
            s.id
            for s in db.exec(
                select(TrainingSessionDB)
                .where(TrainingSessionDB.user_id == user.id)
                .where(TrainingSessionDB.id.in_(session_ids))
                .where(TrainingSessionDB.status == "completed")
            ).all()
            if s.id
        }

    by_date: dict[date, int] = {}
    for row in attempts:
        # Exclude results from unfinished, cancelled, or discarded training sessions.
        if row.session_id and row.session_id not in completed_sessions:
            continue
        if drill_category:
            matches = _category_matches(drill_category, row.category, row.drill_id)
        elif drill_id and row.drill_id == drill_id:
            matches = True
        elif drill_name and (row.drill_name or "").strip().lower() == drill_name.lower():
            matches = True
        else:
            matches = False
        if not matches:
            continue
        reps = row.attempts if row.attempts is not None else row.made
        if reps is None or reps <= 0:
            continue
        by_date[row.attempt_date] = by_date.get(row.attempt_date, 0) + int(reps)

    if drill_category or drill_name:
        drill_query = (
            select(DrillResultDB)
            .where(DrillResultDB.user_id == user.id)
            .where(DrillResultDB.session_date >= goal.start_date)
        )
        if end_date:
            drill_query = drill_query.where(DrillResultDB.session_date <= end_date)
        for row in db.exec(drill_query.order_by(DrillResultDB.session_date.asc(), DrillResultDB.logged_at.asc())).all():
            if drill_category:
                matches = _category_matches(drill_category, row.drill_category)
            else:
                matches = (row.drill_name or "").strip().lower() == drill_name.lower()
            if not matches:
                continue
            reps = row.total_attempts if row.total_attempts else row.success_count
            if reps is None or reps <= 0:
                continue
            by_date[row.session_date] = by_date.get(row.session_date, 0) + int(reps)

    snapshots: list[dict[str, Any]] = []
    cumulative = 0
    for eval_date in sorted(by_date):
        cumulative += by_date[eval_date]
        snapshots.append({
            "date": eval_date.isoformat(),
            "value": float(cumulative),
            "session_id": f"drill:{eval_date.isoformat()}",
        })
    return snapshots


def _sport_metric_snapshots(db: Session, user: UserDB, goal: GoalDB) -> list[dict[str, Any]]:
    """Build deterministic progress snapshots for basketball goals from Part 1 SportAttemptDB."""
    metric = goal.metric_key
    if metric == "sport_drill_reps":
        return _drill_rep_snapshots(db, user, goal)
    if metric not in {"sport_skill_rating", "sport_raw_pct"}:
        return []
    rows = list(db.exec(
        select(SportAttemptDB)
        .where(SportAttemptDB.user_id == user.id)
        .order_by(SportAttemptDB.attempt_date.asc(), SportAttemptDB.created_at.asc())
    ).all())
    if not rows:
        return []
    skill_category = str(goal.metadata_dict().get("skill_category") or "overall").strip().lower()
    eval_dates = sorted({row.attempt_date for row in rows if row.attempt_date >= goal.start_date})
    if any(row.attempt_date < goal.start_date for row in rows) and goal.start_date not in eval_dates:
        eval_dates.insert(0, goal.start_date)

    snapshots: list[dict[str, Any]] = []
    for eval_date in eval_dates:
        scored = calculate_sport_ratings([row for row in rows if row.attempt_date <= eval_date], today=eval_date)
        if skill_category == "overall":
            value = scored.get("overall") if metric == "sport_skill_rating" else None
        else:
            detail = (scored.get("details") or {}).get(skill_category) or {}
            value = detail.get("rating") if metric == "sport_skill_rating" else detail.get("raw_pct")
        if value is None or not isfinite(float(value)):
            continue
        snapshots.append({
            "date": eval_date.isoformat(),
            "value": round(float(value), 2),
            "session_id": f"sport:{eval_date.isoformat()}",
        })
    return snapshots


def _metric_snapshots(db: Session, user: UserDB, goal: GoalDB) -> list[dict[str, Any]]:
    """Build cumulative goal metric snapshots from completed, metric-relevant evidence."""
    metric = goal.metric_key
    if not metric:
        return []
    if metric in {"sport_skill_rating", "sport_raw_pct", "sport_drill_reps"}:
        return _sport_metric_snapshots(db, user, goal)
    sessions = list(db.exec(
        select(TrainingSessionDB)
        .where(TrainingSessionDB.user_id == user.id)
        .where(TrainingSessionDB.status == "completed")
        .where(TrainingSessionDB.session_date >= goal.start_date)
        .order_by(TrainingSessionDB.session_date.asc(), TrainingSessionDB.completed_at.asc())
    ).all())
    exercise_key = goal.metadata_dict().get("exercise_key")
    snapshots: list[dict[str, Any]] = []
    cumulative_volume = 0.0
    cumulative_rpes: list[float] = []
    best_weight: float | None = None
    best_weight_with_reps: float | None = None
    best_reps_at_best_weight: int | None = None
    training_days: set[str] = set()

    for training in sessions:
        sets = list(db.exec(
            select(TrainingSetResultDB)
            .where(TrainingSetResultDB.session_id == training.id)
            .where(TrainingSetResultDB.user_id == user.id)
            .where(TrainingSetResultDB.completed == True)
        ).all())
        if exercise_key:
            sets = [row for row in sets if row.exercise_key == exercise_key]
        if not sets and (exercise_key or metric not in {"sessions", "training_days"}):
            continue

        session_has_volume = False
        session_has_weight = False
        session_has_weight_and_reps = False
        session_has_rpe = False
        for row in sets:
            weight = None
            reps = None
            rpe = None

            if row.actual_weight_kg is not None:
                try:
                    candidate_weight = float(row.actual_weight_kg)
                    if isfinite(candidate_weight) and candidate_weight >= 0:
                        weight = candidate_weight
                        session_has_weight = True
                except (TypeError, ValueError, OverflowError):
                    pass
            if row.actual_reps is not None:
                try:
                    candidate_reps = int(row.actual_reps)
                    if candidate_reps >= 0:
                        reps = candidate_reps
                except (TypeError, ValueError, OverflowError):
                    pass
            if row.actual_rpe is not None:
                try:
                    candidate_rpe = float(row.actual_rpe)
                    if isfinite(candidate_rpe) and 1 <= candidate_rpe <= 10:
                        rpe = candidate_rpe
                except (TypeError, ValueError, OverflowError):
                    pass

            if weight is not None:
                if best_weight is None or weight > best_weight:
                    best_weight = weight
            if weight is not None and reps is not None:
                cumulative_volume += weight * reps
                session_has_volume = True
                session_has_weight_and_reps = True
                if best_weight_with_reps is None or weight > best_weight_with_reps:
                    best_weight_with_reps = weight
                    best_reps_at_best_weight = reps
                elif weight == best_weight_with_reps:
                    best_reps_at_best_weight = max(best_reps_at_best_weight or 0, reps)
            if rpe is not None:
                cumulative_rpes.append(rpe)
                session_has_rpe = True

        training_days.add(training.session_date.isoformat())
        if metric == "sessions":
            value = float(len(snapshots) + 1)
        elif metric == "training_days":
            value = float(len(training_days))
        elif metric == "total_volume_kg":
            if not session_has_volume:
                continue
            value = cumulative_volume
        elif metric == "best_weight_kg":
            if not session_has_weight:
                continue
            value = best_weight
        elif metric == "best_reps_at_best_weight":
            if not session_has_weight_and_reps:
                continue
            value = best_reps_at_best_weight
        elif metric == "average_rpe":
            if not session_has_rpe or not cumulative_rpes:
                continue
            value = sum(cumulative_rpes) / len(cumulative_rpes)
        else:
            continue
        if value is None or not isfinite(float(value)):
            continue
        snapshots.append({
            "date": training.session_date.isoformat(),
            "value": round(float(value), 2),
            "session_id": training.id,
        })
    return snapshots


@router.get("/{goal_id}/training-state")
def get_goal_training_state(
    goal_id: str,
    user: UserDB = Depends(get_current_user),
    db: Session = Depends(get_session),
):
    """Return canonical read-only Goal ↔ completed Training state."""
    goal = _owned_or_404(db, user, goal_id)
    history = _metric_snapshots(db, user, goal)
    return build_goal_training_state(goal, history)

@router.get("/{goal_id}/progress")
def get_goal_progress(goal_id: str, user: UserDB = Depends(get_current_user), db: Session = Depends(get_session)):
    """Return the legacy progress response backed by canonical Goal ↔ Training state."""
    goal = _owned_or_404(db, user, goal_id)
    history = _metric_snapshots(db, user, goal)
    state = build_goal_training_state(goal, history)
    return {
        "goal": _serialize(goal),
        "metric": state["metric"],
        "current_value": state["current_value"],
        "target_value": state["target_value"],
        "remaining": state["remaining"],
        "progress_pct": state["progress_pct"],
        "trend": state["trend"],
        "on_track": state["on_track"],
        "last_updated": state["latest_supporting_training_date"],
        "deadline": state["goal"]["target_date"],
        "history": history,
    }
