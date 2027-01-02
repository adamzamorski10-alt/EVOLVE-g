"""
Training Execution — deterministic session lifecycle for planned workouts.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

_TZ_WARSAW = ZoneInfo("Europe/Warsaw")


def _today_warsaw() -> date:
    """Return the current date in Europe/Warsaw timezone."""
    return datetime.now(_TZ_WARSAW).date()

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlmodel import Session, select, update

from app.auth.dependencies import get_current_user
from app.database import get_session
from app.decision_engine import training_start_allowed
from app.decision_service import decision_for_user
from app.models import AdaptivePlanRevisionDB, AssessmentDB, BasketballDevelopmentPlanDB, DailyLogDB, ExerciseProgressionDB, ExerciseResultDB, SportAttemptDB, TrainingSessionDB, TrainingSetResultDB, UserDB
from app.plan.routes import _assessment_inputs, _fingerprint, _profile_inputs
from app.recovery.routes import evaluate_recovery, recovery_for_date
from app.schemas import TrainingCompleteRequest, TrainingSetResultRequest
from app.sports.drills import get_basketball_drill
from app.training.adaptation import ADAPTATION_ALGORITHM, adapt_exercise
from app.training.evaluation import evaluate_exercise

# ─── EVOLVE Training Intelligence Lab — pasywna instrumentacja adaptacji ───
from app.diagnostics.capture import _event  # noqa: E402
from app.diagnostics.context import capture as _diag_capture, DiagnosticContext as _DiagCtx
from app.diagnostics.storage import save_trace as _diag_save_trace
from app.diagnostics.types import TraceStatus, build_adaptation_trace

router = APIRouter(prefix="/app/training", tags=["training-execution"])


_DAY_LABELS = {0: "Pon", 1: "Wt", 2: "Śr", 3: "Czw", 4: "Pt", 5: "Sob", 6: "Niedz"}
_DAY_FULL = {
    0: "Poniedziałek", 1: "Wtorek", 2: "Środa", 3: "Czwartek",
    4: "Piątek", 5: "Sobota", 6: "Niedziela",
}

# Aliasy nazw dni tygodnia -> indeks weekday() (0=Poniedziałek ... 6=Niedziela).
_WEEKDAY_ALIASES = {
    "pon": 0, "poniedzialek": 0, "poniedziałek": 0,
    "wt": 1, "wto": 1, "wtorek": 1,
    "sr": 2, "śr": 2, "sroda": 2, "środa": 2,
    "czw": 3, "czwartek": 3,
    "pt": 4, "piatek": 4, "piątek": 4,
    "sob": 5, "sobota": 5,
    "niedz": 6, "nd": 6, "ndz": 6, "niedziela": 6,
}


def _weekday_for_day(value: Any) -> int | None:
    """Zwraca indektor dnia tygodnia (0-6) dla nazwy dnia, lub None gdy nie rozpoznano."""
    if value is None:
        return None
    key = str(value).strip().lower().rstrip(".")
    return _WEEKDAY_ALIASES.get(key)


def _day_matches(value: Any, target: date) -> bool:
    if value is None:
        return False
    raw = str(value)
    if raw == target.isoformat():
        return True
    wd = _weekday_for_day(value)
    return wd is not None and wd == target.weekday()


def _extract_workout(plan: dict, target: date) -> list[dict[str, Any]]:
    if not isinstance(plan, dict):
        return []

    day_label = _DAY_LABELS[target.weekday()]
    day_full = _DAY_FULL[target.weekday()]

    days = plan.get("days")
    if isinstance(days, list):
        for entry in days:
            if isinstance(entry, dict) and _day_matches(entry.get("day"), target):
                workout = entry.get("workout") or {}
                if isinstance(workout, dict):
                    return list(workout.get("exercises") or [])
                if isinstance(workout, list):
                    return list(workout)

    training = plan.get("training")
    if isinstance(training, dict):
        raw = (
            training.get(day_label)
            or training.get(day_full)
            or next(
                (items for key, items in training.items() if _day_matches(key, target)),
                [],
            )
        )
        if isinstance(raw, dict):
            return list(raw.get("exercises") or [])
        if isinstance(raw, list):
            return list(raw)

    return []


def _plan_item_key(item: dict[str, Any], index: int = 0) -> str:
    explicit = (
        item.get("exercise_key")
        or item.get("exercise_id")
        or item.get("id")
        or item.get("item_id")
    )
    if explicit:
        return str(explicit)
    name = str(item.get("name") or item.get("exercise_name") or "").strip().lower()
    normalized = "".join(char if char.isalnum() else "-" for char in name).strip("-")
    return normalized or f"exercise-{index + 1}"


def _normalize_plan_item(item: dict[str, Any], index: int) -> dict[str, Any]:
    import re

    name = str(item.get("name") or item.get("exercise_name") or "Ćwiczenie").strip()
    key = _plan_item_key(item, index)

    def _numeric(value: Any, default: int = 0) -> int:
        if isinstance(value, bool):
            return int(value)
        match = re.search(r"\d+", str(value or ""))
        return int(match.group()) if match else default

    raw_reps = str(item.get("reps") or "").strip()
    rep_numbers = [int(value) for value in re.findall(r"\d+", raw_reps)]
    reps = max(0, rep_numbers[0] if rep_numbers else 0)
    reps_label = raw_reps or str(reps)

    weight = item.get("weight_kg", item.get("weight", 0))
    try:
        weight = float(weight or 0)
    except (TypeError, ValueError):
        weight = 0.0

    normalized = {
        "exercise_key": key,
        "exercise_id": str(item.get("exercise_id") or key),
        "exercise_name": name,
        "sets": max(0, _numeric(item.get("sets"))),
        "reps": reps,
        "reps_label": reps_label,
        "reps_range": str(item.get("reps_range") or raw_reps),
        "weight_kg": max(0.0, weight),
        "rpe": _numeric(item.get("rpe"), 0) if item.get("rpe") is not None else None,
        "notes": str(item.get("notes") or ""),
    }
    for meta_key in ("target_rir", "target_rpe", "rest_seconds", "tempo", "progression_rule", "effort"):
        if item.get(meta_key) is not None:
            normalized[meta_key] = item[meta_key]
    return normalized


def _serialize_session(
    session: TrainingSessionDB,
    sets: list[TrainingSetResultDB],
    drill_results: Optional[list[SportAttemptDB]] = None,
) -> dict:
    planned = session.planned_snapshot()
    session_type = planned.get("session_type") or "strength"
    payload = {
        "id": session.id,
        "session_type": session_type,
        "session_date": session.session_date.isoformat(),
        "status": session.status,
        "started_at": session.started_at.isoformat(),
        "completed_at": session.completed_at.isoformat() if session.completed_at else None,
        "final_rpe": session.final_rpe,
        "notes": session.notes,
        "planned": planned,
        "sets": [
            {
                "id": item.id,
                "client_id": item.client_id,
                "exercise_key": item.exercise_key,
                "exercise_name": item.exercise_name,
                "set_number": item.set_number,
                "planned_reps": item.planned_reps,
                "planned_weight_kg": item.planned_weight_kg,
                "actual_reps": item.actual_reps,
                "actual_weight_kg": item.actual_weight_kg,
                "actual_rpe": item.actual_rpe,
                "completed": item.completed,
                "note": item.note,
                "logged_at": item.logged_at.isoformat(),
            }
            for item in sets
        ],
    }
    if drill_results is not None:
        payload["drill_results"] = [item.to_dict() for item in drill_results]
    return payload


def _session_drill_results(session: Session, user_id: str, session_id: str) -> list[SportAttemptDB]:
    return list(
        session.exec(
            select(SportAttemptDB)
            .where(SportAttemptDB.session_id == session_id)
            .where(SportAttemptDB.user_id == user_id)
            .order_by(SportAttemptDB.created_at.asc())
        ).all()
    )


class BasketballSessionStartRequest(BaseModel):
    drill_id: str = Field(min_length=1, max_length=120)
    development_plan_id: Optional[str] = Field(default=None, max_length=120)
    scheduled_activity_id: Optional[str] = Field(default=None, max_length=120)
    scheduled_day: Optional[str] = Field(default=None, max_length=40)
    scheduled_title: Optional[str] = Field(default=None, max_length=240)


class BasketballDrillResultRequest(BaseModel):
    drill_id: str = Field(min_length=1, max_length=120)
    client_id: str = Field(min_length=1, max_length=120)
    attempt_date: Optional[str] = Field(default=None, max_length=20)
    made: Optional[int] = Field(default=None, ge=0, le=5000)
    attempts: Optional[int] = Field(default=None, ge=0, le=5000)
    errors: Optional[int] = Field(default=None, ge=0, le=1000)
    time_seconds: Optional[float] = Field(default=None, ge=0, le=36000)
    distance_meters: Optional[float] = Field(default=None, ge=0, le=50000)
    duration_seconds: Optional[int] = Field(default=None, ge=0, le=36000)
    value: Optional[float] = Field(default=None, ge=0, le=100000)
    unit: Optional[str] = Field(default=None, max_length=30)
    metrics: Optional[dict[str, Any]] = None
    spots: Optional[list[dict[str, Any]]] = None
    rpe: Optional[int] = Field(default=None, ge=1, le=10)
    notes: str = Field(default="", max_length=1000)


def _load_base_plan(user: UserDB) -> dict:
    try:
        value = json.loads(user.weekly_plan_json or "{}")
        return value if isinstance(value, dict) else {}
    except (TypeError, json.JSONDecodeError):
        return {}


def _base_plan_is_stale(user: UserDB, session: Session, base: dict) -> bool:
    """Return True when a provenance-aware plan no longer matches current inputs."""
    provenance = base.get("_evolve_core") if isinstance(base, dict) else None
    if not isinstance(provenance, dict):
        return False

    latest_assessment = session.exec(
        select(AssessmentDB)
        .where(AssessmentDB.user_id == user.id)
        .order_by(AssessmentDB.assessment_version.desc(), AssessmentDB.created_at.desc())
    ).first()
    current_assessment = _assessment_inputs(latest_assessment)

    if provenance.get("assessment_id") != (latest_assessment.id if latest_assessment else None):
        return True
    if provenance.get("assessment_version") != (latest_assessment.assessment_version if latest_assessment else None):
        return True

    expected_assessment_fp = provenance.get("assessment_fingerprint")
    if expected_assessment_fp and expected_assessment_fp != _fingerprint(current_assessment):
        return True

    expected_profile_fp = provenance.get("profile_fingerprint")
    if expected_profile_fp and expected_profile_fp != _fingerprint(_profile_inputs(user)):
        return True

    return False


def _latest_adaptive_revision(user_id: str, session: Session) -> AdaptivePlanRevisionDB | None:
    return session.exec(
        select(AdaptivePlanRevisionDB)
        .where(AdaptivePlanRevisionDB.user_id == user_id)
        .order_by(AdaptivePlanRevisionDB.version.desc(), AdaptivePlanRevisionDB.created_at.desc())
    ).first()


def _plan_fingerprint(plan: dict) -> str:
    canonical = json.dumps(plan, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _planned_training_weekdays(plan: dict) -> set[int] | None:
    """Zwraca zbiór dni tygodnia (0-6), które harmonogram planuje jako treningowe.

    Wyciągane z `plan.days[*].day`. Zwraca None gdy brak danych o harmonogramie,
    by wywołujący mógł użyć zachowania awaryjnego (przerwa > 7 dni).
    """
    if not isinstance(plan, dict):
        return None
    days = plan.get("days")
    if not isinstance(days, list):
        return None
    weekdays: set[int] = set()
    for entry in days:
        if not isinstance(entry, dict):
            continue
        wd = _weekday_for_day(entry.get("day"))
        if wd is not None:
            weekdays.add(wd)
    return weekdays or None


def _apply_recovery_constraint(
    plan: dict,
    recovery: dict,
    target_day: str | None = None,
) -> tuple[dict, str]:
    """Apply a transient, bounded volume constraint without mutating the stored plan.

    When ``target_day`` is specified, only that weekday's session is reduced so
    single-day low readiness does not penalize the rest of the week.
    """
    constraint = str(recovery.get("constraint") or "none")
    if constraint == "none" or not isinstance(plan, dict):
        return plan, "none"
    factor = 0.75 if constraint == "reduce_volume_25" else 0.5 if constraint == "reduce_volume_50" else 1.0
    if factor >= 1.0:
        return plan, "none"

    constrained = json.loads(json.dumps(plan, ensure_ascii=False))
    days = constrained.get("days")
    if isinstance(days, list):
        # Jeśli target_day podany, ogranicz tylko ten dzień; jeśli żaden dzień
        # nie pasuje (np. niepasujące nazwy dni), ogranicz wszystkie —
        # bezpieczeństwo przed pominięciem ograniczenia regeneracyjnego.
        if target_day is not None:
            matching_days = [d for d in days if isinstance(d, dict) and d.get("day") == target_day]
            days_to_constrain = matching_days if matching_days else days
        else:
            days_to_constrain = days
        for day in days_to_constrain:
            if not isinstance(day, dict):
                continue
            workout = day.get("workout") if isinstance(day, dict) else None
            exercises = workout.get("exercises") if isinstance(workout, dict) else None
            if isinstance(exercises, list):
                indexed: list[tuple[dict, int, str]] = []
                has_catalog_meta = False
                for exercise in exercises:
                    if not isinstance(exercise, dict):
                        continue
                    try:
                        sets = max(0, int(exercise.get("sets") or 0))
                    except (TypeError, ValueError):
                        sets = 0
                    if not sets:
                        continue
                    explicit_type = str(exercise.get("type") or "").strip().lower()
                    if exercise.get("exercise_id") or explicit_type in {"compound", "isolation"}:
                        has_catalog_meta = True
                    ex_type = explicit_type
                    if not ex_type and exercise.get("exercise_id"):
                        ex_obj = _resolve_exercise_obj(exercise)
                        ex_type = str(getattr(ex_obj, "type", "") or "").lower()
                    indexed.append((exercise, sets, ex_type))

                has_compound = any(t == "compound" for _, _, t in indexed)
                has_isolation = any(t == "isolation" for _, _, t in indexed)

                if has_catalog_meta and has_compound and has_isolation:
                    target_sum = sum(max(1, round(s * factor)) for _, s, _ in indexed)
                    working = [s for _, s, _ in indexed]
                    to_cut = sum(working) - target_sum
                    iso_order = [i for i, (_, _, t) in enumerate(indexed) if t == "isolation"]
                    comp_order = [i for i in range(len(indexed) - 1, -1, -1) if indexed[i][2] != "isolation"]
                    for group_order in (iso_order, comp_order):
                        while to_cut > 0:
                            reduced = False
                            for i in group_order:
                                if working[i] > 1 and to_cut > 0:
                                    working[i] -= 1
                                    to_cut -= 1
                                    reduced = True
                            if not reduced:
                                break
                    for i, (exercise, _, _) in enumerate(indexed):
                        exercise["sets"] = working[i]
                else:
                    for exercise, sets, _ in indexed:
                        exercise["sets"] = max(1, round(sets * factor))

                if constraint != "none" and has_catalog_meta:
                    _rir_steps = 1 if constraint == "reduce_volume_25" else 2
                    _rir_map = {
                        "1-2": "2-3", "1": "2", "2-3": "3", "2": "2-3",
                        "8.0-8.5": "7.5-8.0", "7.5-8.0": "7.0-7.5",
                        "8.5-9.0": "8.0-8.5", "7.0-8.0": "7.0-7.5",
                    }
                    for exercise, _, ex_type in indexed:
                        if not isinstance(exercise, dict):
                            continue
                        if ex_type == "isolation":
                            continue
                        is_compound = ex_type == "compound"
                        if not is_compound:
                            ex_obj = _resolve_exercise_obj(exercise)
                            is_compound = (
                                ex_obj is not None
                                and str(getattr(ex_obj, "type", "") or "").lower()
                                == "compound"
                            )
                        if not is_compound:
                            continue
                        current_rir = exercise.get("target_rir")
                        if not current_rir:
                            continue
                        current_rir = str(current_rir)
                        new_rir = current_rir
                        for _ in range(_rir_steps):
                            nxt = _rir_map.get(new_rir)
                            if nxt is None:
                                break
                            new_rir = nxt
                        if new_rir != current_rir:
                            exercise["target_rir"] = new_rir
                            exercise["intensity_reduced"] = True
                            _rc = list(exercise.get("reason_codes") or [])
                            if "LOW_RECOVERY_INTENSITY" not in _rc:
                                _rc.append("LOW_RECOVERY_INTENSITY")
                            exercise["reason_codes"] = _rc
    return constrained, constraint


def _effective_plan(
    user: UserDB,
    session: Session,
    *,
    apply_recovery: bool = True,
) -> tuple[dict, dict]:
    """Resolve the effective plan; optionally omit today's transient recovery constraint."""
    base = _load_base_plan(user)
    revision = _latest_adaptive_revision(user.id, session)
    resolved = base
    meta = {
        "source": "base",
        "version": 0,
        "created_at": None,
        "source_session_ids": [],
        "algorithm": None,
    }
    if revision and isinstance(base, dict) and base:
        try:
            adapted = json.loads(revision.applied_plan_json or "{}")
        except (TypeError, json.JSONDecodeError):
            adapted = {}
        metadata = adapted.get("_evolve_adaptation") if isinstance(adapted, dict) else None
        if (
            isinstance(adapted, dict)
            and isinstance(adapted.get("days"), list)
            and isinstance(metadata, dict)
            and metadata.get("base_plan_fingerprint") == _plan_fingerprint(base)
        ):
            resolved = adapted
            meta = {
                "source": "adaptive",
                "version": revision.version,
                "created_at": revision.created_at.isoformat(),
                "source_session_ids": revision.source_session_ids(),
                "algorithm": metadata.get("algorithm", "deterministic-v1"),
            }

    if apply_recovery:
        today = _today_warsaw()
        recovery = recovery_for_date(session, user.id, today)
        resolved, recovery_constraint = _apply_recovery_constraint(
            resolved,
            recovery,
            target_day=_DAY_FULL.get(today.weekday()),
        )
        meta["recovery_constraint"] = recovery_constraint
        meta["recovery_status"] = recovery.get("status")
        meta["readiness_score"] = recovery.get("readiness_score")
        meta["chronic_fatigue_detected"] = bool(recovery.get("chronic_fatigue_detected"))
    else:
        meta["recovery_constraint"] = "not_applied_to_horizon"
    return resolved, meta

def _owned_session(session: Session, user: UserDB, session_id: str) -> TrainingSessionDB:
    row = session.exec(
        select(TrainingSessionDB)
        .where(TrainingSessionDB.id == session_id)
        .where(TrainingSessionDB.user_id == user.id)
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail="Sesja treningowa nie istnieje")
    return row


@router.get("/sessions/history")
def get_training_history(
    limit: int = 20,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Return the authenticated user's completed training history with compact results."""
    limit = max(1, min(limit, 100))
    rows = list(
        session.exec(
            select(TrainingSessionDB)
            .where(TrainingSessionDB.user_id == user.id)
            .where(TrainingSessionDB.status == "completed")
            .order_by(TrainingSessionDB.session_date.desc(), TrainingSessionDB.completed_at.desc())
            .limit(limit)
        ).all()
    )
    result = []
    for row in rows:
        planned = row.planned_snapshot()
        session_type = planned.get("session_type") or "strength"
        if session_type == "basketball":
            attempts = _session_drill_results(session, user.id, row.id)
            drill_info = planned.get("drill") or {}
            drill_names = sorted({item.drill_name for item in attempts if item.drill_name})
            if not drill_names and drill_info.get("name"):
                drill_names = [str(drill_info["name"])]
            result.append({
                "session_id": row.id,
                "session_type": "basketball",
                "session_date": row.session_date.isoformat(),
                "completed_at": row.completed_at.isoformat() if row.completed_at else None,
                "final_rpe": row.final_rpe,
                "planned_sets": max(1, len(attempts)),
                "completed_sets": len(attempts),
                "completion_pct": 100.0 if attempts else 0,
                "exercise_count": len(drill_names),
                "exercises": drill_names,
                "notes": row.notes,
                "drill_results": [item.to_dict() for item in attempts],
            })
            continue
        sets = list(
            session.exec(
                select(TrainingSetResultDB)
                .where(TrainingSetResultDB.session_id == row.id)
                .where(TrainingSetResultDB.user_id == user.id)
                .where(TrainingSetResultDB.completed == True)
            ).all()
        )
        planned_sets = sum(max(0, int(item.get("sets") or 0)) for item in planned.get("exercises", []) if isinstance(item, dict))
        exercise_names = sorted({item.exercise_name for item in sets})
        result.append({
            "session_id": row.id,
            "session_type": "strength",
            "session_date": row.session_date.isoformat(),
            "completed_at": row.completed_at.isoformat() if row.completed_at else None,
            "final_rpe": row.final_rpe,
            "planned_sets": planned_sets,
            "completed_sets": len(sets),
            "completion_pct": round((len(sets) / planned_sets) * 100, 1) if planned_sets else 0,
            "exercise_count": len(exercise_names),
            "exercises": exercise_names,
            "notes": row.notes,
        })
    return {"limit": limit, "count": len(result), "sessions": result}


@router.get("/progress/consistency")
def get_training_consistency(
    limit: int = 52,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Return deterministic consistency metrics from completed training."""
    limit = max(1, min(limit, 52))
    rows = list(session.exec(
        select(TrainingSessionDB)
        .where(TrainingSessionDB.user_id == user.id)
        .where(TrainingSessionDB.status == "completed")
        .order_by(TrainingSessionDB.session_date.desc(), TrainingSessionDB.completed_at.desc())
        .limit(limit)
    ).all())
    if not rows:
        return {
            "limit": limit, "sessions": 0, "training_days": 0,
            "average_completion_pct": 0, "average_sessions_per_week": 0,
            "current_streak_days": 0, "longest_streak_days": 0, "history": [],
        }

    history = []
    days = []
    for row in rows:
        sets = list(session.exec(
            select(TrainingSetResultDB)
            .where(TrainingSetResultDB.session_id == row.id)
            .where(TrainingSetResultDB.user_id == user.id)
            .where(TrainingSetResultDB.completed == True)
        ).all())
        planned = row.planned_snapshot()
        planned_sets = sum(max(0, int(item.get("sets") or 0)) for item in planned.get("exercises", []) if isinstance(item, dict))
        completion_pct = round((len(sets) / planned_sets) * 100, 1) if planned_sets else 0
        history.append({
            "session_id": row.id, "session_date": row.session_date.isoformat(),
            "completed_sets": len(sets), "planned_sets": planned_sets,
            "completion_pct": completion_pct,
        })
        days.append(row.session_date)
    unique_days = sorted(set(days), reverse=True)
    streaks = []
    for day in unique_days:
        if not streaks or (streaks[-1][-1] - day).days != 1:
            streaks.append([day])
        else:
            streaks[-1].append(day)
    longest = max((len(group) for group in streaks), default=0)
    current = len(streaks[0]) if streaks and streaks[0][0] == _today_warsaw() else 0
    if len(unique_days) >= 2:
        span_days = max(1, (unique_days[0] - unique_days[-1]).days + 1)
        weeks = max(1 / 7, span_days / 7)
        sessions_per_week = round(len(rows) / weeks, 2)
    else:
        sessions_per_week = float(len(rows))
    return {
        "limit": limit,
        "sessions": len(rows),
        "training_days": len(unique_days),
        "average_completion_pct": round(sum(item["completion_pct"] for item in history) / len(history), 1),
        "average_sessions_per_week": sessions_per_week,
        "current_streak_days": current,
        "longest_streak_days": longest,
        "history": history,
    }


@router.get("/sessions/history/{session_id}")
def get_training_history_detail(
    session_id: str,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Return one completed training session with owned execution details."""
    row = session.exec(
        select(TrainingSessionDB)
        .where(TrainingSessionDB.id == session_id)
        .where(TrainingSessionDB.user_id == user.id)
    ).first()
    if not row or row.status != "completed":
        raise HTTPException(status_code=404, detail="Ukończona sesja treningowa nie istnieje")
    if (row.planned_snapshot().get("session_type") or "strength") == "basketball":
        attempts = _session_drill_results(session, user.id, row.id)
        return _serialize_session(row, [], drill_results=attempts)
    sets = list(session.exec(
        select(TrainingSetResultDB)
        .where(TrainingSetResultDB.session_id == row.id)
        .where(TrainingSetResultDB.user_id == user.id)
        .order_by(TrainingSetResultDB.exercise_key, TrainingSetResultDB.set_number)
    ).all())
    return _serialize_session(row, sets)


@router.get("/progress/exercises/{exercise_key}")
def get_exercise_progress(
    exercise_key: str,
    limit: int = 12,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Detailed progress for one exercise, sourced only from completed execution."""
    limit = max(1, min(limit, 52))
    rows = list(session.exec(
        select(TrainingSetResultDB, TrainingSessionDB)
        .join(TrainingSessionDB, TrainingSetResultDB.session_id == TrainingSessionDB.id)
        .where(TrainingSetResultDB.user_id == user.id)
        .where(TrainingSetResultDB.exercise_key == exercise_key)
        .where(TrainingSetResultDB.completed == True)
        .where(TrainingSessionDB.user_id == user.id)
        .where(TrainingSessionDB.status == "completed")
        .order_by(TrainingSessionDB.session_date.desc(), TrainingSetResultDB.set_number.desc())
    ).all())
    session_order = []
    seen = set()
    for item, training in rows:
        if training.id not in seen:
            seen.add(training.id)
            session_order.append(training)
        if len(session_order) >= limit:
            break
    allowed = {training.id for training in session_order}
    rows = [(item, training) for item, training in rows if training.id in allowed]
    weights = [float(item.actual_weight_kg or 0) for item, _ in rows]
    rpes = [float(item.actual_rpe) for item, _ in rows if item.actual_rpe is not None]
    best_weight = max(weights, default=0.0)
    best_reps_at_best_weight = max(
        (int(item.actual_reps or 0) for item, _ in rows if float(item.actual_weight_kg or 0) == best_weight),
        default=0,
    )
    history = []
    for training in session_order:
        items = [item for item, row in rows if row.id == training.id]
        if not items:
            continue
        volume = round(sum(float(item.actual_weight_kg or 0) * int(item.actual_reps or 0) for item in items), 2)
        history.append({
            "session_id": training.id,
            "session_date": training.session_date.isoformat(),
            "sets": len(items),
            "total_volume_kg": volume,
            "best_weight_kg": round(max(float(item.actual_weight_kg or 0) for item in items), 2),
            "best_reps_at_best_weight": max(
                (int(item.actual_reps or 0) for item in items if float(item.actual_weight_kg or 0) == max(float(item.actual_weight_kg or 0) for item in items)),
                default=0,
            ),
            "average_rpe": round(sum(float(item.actual_rpe) for item in items if item.actual_rpe is not None) / len([item for item in items if item.actual_rpe is not None]), 2) if any(item.actual_rpe is not None for item in items) else None,
        })
    return {
        "exercise_key": exercise_key,
        "exercise_name": rows[0][0].exercise_name if rows else None,
        "limit": limit,
        "sessions": len(history),
        "best_weight_kg": round(best_weight, 2),
        "best_reps_at_best_weight": best_reps_at_best_weight,
        "total_volume_kg": round(sum(weights[i] * int(rows[i][0].actual_reps or 0) for i in range(len(rows))), 2),
        "average_rpe": round(sum(rpes) / len(rpes), 2) if rpes else None,
        "history": history,
    }


@router.get("/progress/trends")
def get_training_trends(
    limit: int = 12,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Return deterministic exercise trends from completed execution data."""
    limit = max(2, min(limit, 52))
    rows = list(session.exec(
        select(TrainingSetResultDB, TrainingSessionDB)
        .join(TrainingSessionDB, TrainingSetResultDB.session_id == TrainingSessionDB.id)
        .where(TrainingSetResultDB.user_id == user.id)
        .where(TrainingSetResultDB.completed == True)
        .where(TrainingSessionDB.user_id == user.id)
        .where(TrainingSessionDB.status == "completed")
        .order_by(TrainingSessionDB.session_date.desc(), TrainingSetResultDB.set_number.desc())
    ).all())
    by_exercise = {}
    for item, training in rows:
        by_exercise.setdefault(item.exercise_key, {}).setdefault(training.id, {"session": training, "sets": []})["sets"].append(item)

    trends = []
    for exercise_key, session_map in by_exercise.items():
        sessions = sorted(
            session_map.values(),
            key=lambda value: (value["session"].session_date, value["session"].completed_at or datetime.min),
            reverse=True,
        )[:limit]
        points = []
        for value in sessions:
            items = value["sets"]
            volume = sum(float(item.actual_weight_kg or 0) * int(item.actual_reps or 0) for item in items)
            best_weight = max((float(item.actual_weight_kg or 0) for item in items), default=0.0)
            planned_weight = max((float(item.planned_weight_kg or 0) for item in items), default=0.0)
            planned_reps = max((int(item.planned_reps or 0) for item in items), default=0)
            rpes = [float(item.actual_rpe) for item in items if item.actual_rpe is not None]
            points.append({
                "session_id": value["session"].id,
                "session_date": value["session"].session_date.isoformat(),
                "volume_kg": round(volume, 2),
                "best_weight_kg": round(best_weight, 2),
                "planned_weight_kg": round(planned_weight, 2),
                "planned_reps": planned_reps,
                "average_rpe": round(sum(rpes) / len(rpes), 2) if rpes else None,
            })
        latest = points[0]
        previous = points[1:]
        def trend(metric):
            if len(points) < 2:
                return "new_baseline", None
            baseline = sum(point[metric] for point in previous) / len(previous)
            if baseline == 0:
                if latest[metric] > 0:
                    return "up", None
                return "stable", 0.0
            change_pct = round((latest[metric] - baseline) / baseline * 100, 1)
            if change_pct >= 2:
                return "up", change_pct
            if change_pct <= -2:
                return "down", change_pct
            return "stable", change_pct
        weight_trend, weight_change = trend("best_weight_kg")
        volume_trend, volume_change = trend("volume_kg")
        rpe_points = [point["average_rpe"] for point in points if point["average_rpe"] is not None]
        if len(rpe_points) < 2:
            rpe_trend, rpe_change = "new_baseline", None
        else:
            latest_rpe = rpe_points[0]
            baseline_rpe = sum(rpe_points[1:]) / len(rpe_points[1:])
            rpe_change = round(latest_rpe - baseline_rpe, 2)
            rpe_trend = "up" if rpe_change >= 0.5 else "down" if rpe_change <= -0.5 else "stable"
        trends.append({
            "exercise_key": exercise_key,
            "exercise_name": sessions[0]["sets"][0].exercise_name,
            "sessions": len(points),
            "latest": latest,
            "weight": {"trend": weight_trend, "change_pct": weight_change},
            "volume": {"trend": volume_trend, "change_pct": volume_change},
            "rpe": {"trend": rpe_trend, "change": rpe_change},
            "history": points,
        })
    trends.sort(key=lambda item: item["exercise_name"])
    return {"limit": limit, "exercises": trends}


@router.get("/progress/records")
def get_training_records(
    limit: int = 52,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Return deterministic personal records from completed execution data."""
    limit = max(1, min(limit, 52))
    rows = list(session.exec(
        select(TrainingSetResultDB, TrainingSessionDB)
        .join(TrainingSessionDB, TrainingSetResultDB.session_id == TrainingSessionDB.id)
        .where(TrainingSetResultDB.user_id == user.id)
        .where(TrainingSetResultDB.completed == True)
        .where(TrainingSessionDB.user_id == user.id)
        .where(TrainingSessionDB.status == "completed")
        .order_by(TrainingSessionDB.session_date.desc(), TrainingSetResultDB.set_number.desc())
    ).all())
    grouped = {}
    for item, training in rows:
        grouped.setdefault(item.exercise_key, []).append((item, training))
    records = []
    for exercise_key, items in grouped.items():
        session_ids = []
        seen_sessions = set()
        for item, training in sorted(items, key=lambda pair: (pair[1].session_date, pair[1].completed_at or datetime.min), reverse=True):
            if training.id not in seen_sessions:
                seen_sessions.add(training.id)
                session_ids.append(training.id)
            if len(session_ids) >= limit:
                break
        allowed_sessions = set(session_ids)
        items = [(item, training) for item, training in items if training.id in allowed_sessions]
        best_weight = max((float(item.actual_weight_kg or 0) for item, _ in items), default=0.0)
        best_weight_rows = [(item, training) for item, training in items if float(item.actual_weight_kg or 0) == best_weight]
        best_reps = max((int(item.actual_reps or 0) for item, _ in items), default=0)
        best_rep_rows = [(item, training) for item, training in items if int(item.actual_reps or 0) == best_reps]
        planned_best_weight = max((float(item.planned_weight_kg or 0) for item, _ in items), default=0.0)
        planned_best_weight_rows = (
            [(item, training) for item, training in items if float(item.planned_weight_kg or 0) == planned_best_weight]
            if planned_best_weight > 0 else []
        )
        planned_best_reps = max((int(item.planned_reps or 0) for item, _ in items), default=0)
        planned_best_reps_rows = (
            [(item, training) for item, training in items if int(item.planned_reps or 0) == planned_best_reps]
            if planned_best_reps > 0 else []
        )
        session_volumes = {}
        for item, training in items:
            session_volumes.setdefault(training.id, {"session": training, "volume": 0.0})
            session_volumes[training.id]["volume"] += float(item.actual_weight_kg or 0) * int(item.actual_reps or 0)
        best_volume = max((value["volume"] for value in session_volumes.values()), default=0.0)
        best_volume_row = next((value for value in session_volumes.values() if value["volume"] == best_volume), None)
        records.append({
            "exercise_key": exercise_key,
            "exercise_name": items[0][0].exercise_name,
            "best_weight": {
                "value_kg": round(best_weight, 2),
                "session_id": best_weight_rows[0][1].id if best_weight_rows else None,
                "session_date": best_weight_rows[0][1].session_date.isoformat() if best_weight_rows else None,
            },
            "best_reps": {
                "value": best_reps,
                "weight_kg": round(float(best_rep_rows[0][0].actual_weight_kg or 0), 2) if best_rep_rows else 0,
                "session_id": best_rep_rows[0][1].id if best_rep_rows else None,
                "session_date": best_rep_rows[0][1].session_date.isoformat() if best_rep_rows else None,
            },
            "best_session_volume": {
                "value_kg": round(best_volume, 2),
                "session_id": best_volume_row["session"].id if best_volume_row else None,
                "session_date": best_volume_row["session"].session_date.isoformat() if best_volume_row else None,
            },
            "planned_best_weight": {
                "value_kg": round(planned_best_weight, 2),
                "session_id": planned_best_weight_rows[0][1].id if planned_best_weight_rows else None,
                "session_date": planned_best_weight_rows[0][1].session_date.isoformat() if planned_best_weight_rows else None,
            },
            "planned_best_reps": {
                "value": planned_best_reps,
                "weight_kg": round(float(planned_best_reps_rows[0][0].planned_weight_kg or 0), 2) if planned_best_reps_rows else 0,
                "session_id": planned_best_reps_rows[0][1].id if planned_best_reps_rows else None,
                "session_date": planned_best_reps_rows[0][1].session_date.isoformat() if planned_best_reps_rows else None,
            },
        })
    records.sort(key=lambda item: item["exercise_name"])
    return {"limit": limit, "exercises": records}


@router.get("/exercises/{exercise_key}/history")
def get_exercise_history(
    exercise_key: str,
    limit: int = 20,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Return chronological performance history for one exercise owned by the user."""
    limit = max(1, min(limit, 100))
    rows = list(
        session.exec(
            select(TrainingSetResultDB, TrainingSessionDB)
            .join(TrainingSessionDB, TrainingSetResultDB.session_id == TrainingSessionDB.id)
            .where(TrainingSetResultDB.user_id == user.id)
            .where(TrainingSetResultDB.exercise_key == exercise_key)
            .where(TrainingSetResultDB.completed == True)
            .where(TrainingSessionDB.user_id == user.id)
            .where(TrainingSessionDB.status == "completed")
            .order_by(TrainingSessionDB.session_date.desc(), TrainingSetResultDB.set_number.desc())
            .limit(limit)
        ).all()
    )
    return {
        "exercise_key": exercise_key,
        "count": len(rows),
        "results": [
            {
                "session_id": training.id,
                "session_date": training.session_date.isoformat(),
                "set_number": item.set_number,
                "exercise_name": item.exercise_name,
                "reps": item.actual_reps,
                "weight_kg": item.actual_weight_kg,
                "rpe": item.actual_rpe,
            }
            for item, training in rows
        ],
    }


@router.get("/progress")
def get_training_progress(
    limit: int = 12,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Return deterministic, user-scoped progress aggregates from completed execution data."""
    limit = max(1, min(limit, 52))
    sessions = list(
        session.exec(
            select(TrainingSessionDB)
            .where(TrainingSessionDB.user_id == user.id)
            .where(TrainingSessionDB.status == "completed")
            .order_by(TrainingSessionDB.session_date.desc(), TrainingSessionDB.completed_at.desc())
            .limit(limit)
        ).all()
    )
    session_ids = [row.id for row in sessions]
    completed_sets: list[TrainingSetResultDB] = []
    if session_ids:
        completed_sets = list(
            session.exec(
                select(TrainingSetResultDB)
                .where(TrainingSetResultDB.user_id == user.id)
                .where(TrainingSetResultDB.session_id.in_(session_ids))
                .where(TrainingSetResultDB.completed == True)
                .order_by(TrainingSetResultDB.logged_at.desc())
            ).all()
        )

    by_exercise: dict[str, list[TrainingSetResultDB]] = {}
    for item in completed_sets:
        by_exercise.setdefault(item.exercise_key, []).append(item)

    exercise_summaries = []
    for key, items in by_exercise.items():
        weights = [float(item.actual_weight_kg or 0) for item in items]
        reps = [int(item.actual_reps or 0) for item in items]
        volume = sum(weight * rep for weight, rep in zip(weights, reps))
        best_weight = max(weights) if weights else 0.0
        best_reps_at_weight = max(
            (item.actual_reps for item in items if float(item.actual_weight_kg or 0) == best_weight),
            default=0,
        )
        rpes = [float(item.actual_rpe) for item in items if item.actual_rpe is not None]
        exercise_summaries.append({
            "exercise_key": key,
            "exercise_name": items[0].exercise_name,
            "sets": len(items),
            "sessions": len({item.session_id for item in items}),
            "total_volume_kg": round(volume, 2),
            "best_weight_kg": round(best_weight, 2),
            "best_reps_at_best_weight": best_reps_at_weight,
            "average_rpe": round(sum(rpes) / len(rpes), 2) if rpes else None,
            "latest_date": max(
                (training.session_date for training in sessions if training.id in {item.session_id for item in items}),
                default=None,
            ).isoformat() if items else None,
        })

    exercise_summaries.sort(key=lambda item: (-item["total_volume_kg"], item["exercise_name"]))
    total_volume = round(sum(item["total_volume_kg"] for item in exercise_summaries), 2)
    total_sets = len(completed_sets)
    training_days = len({row.session_date for row in sessions})
    completion_rates = []
    for row in sessions:
        planned = row.planned_snapshot()
        planned_sets = sum(max(0, int(item.get("sets") or 0)) for item in planned.get("exercises", []) if isinstance(item, dict))
        actual = sum(1 for item in completed_sets if item.session_id == row.id)
        if planned_sets:
            completion_rates.append(actual / planned_sets * 100)

    return {
        "limit": limit,
        "period_sessions": len(sessions),
        "training_days": training_days,
        "total_completed_sets": total_sets,
        "total_volume_kg": total_volume,
        "average_session_completion_pct": round(sum(completion_rates) / len(completion_rates), 1) if completion_rates else 0,
        "latest_session_date": sessions[0].session_date.isoformat() if sessions else None,
        "exercises": exercise_summaries,
        "sessions": [
            {
                "session_id": row.id,
                "date": row.session_date.isoformat(),
                "final_rpe": row.final_rpe,
                "completed_sets": sum(1 for item in completed_sets if item.session_id == row.id),
            }
            for row in sessions
        ],
    }


@router.get("/today")
def get_training_today(
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Return the authenticated user's effective training plan for today."""
    target = _today_warsaw()
    base_plan = _load_base_plan(user)
    plan_stale = _base_plan_is_stale(user, session, base_plan)
    plan, meta = _effective_plan(user, session)
    raw = _extract_workout(plan, target)
    exercises = [
        _normalize_plan_item(item, index)
        for index, item in enumerate(raw)
        if isinstance(item, dict)
    ]
    exercises = _enrich_plan_with_progressions(exercises, user.id, session, user)

    active = session.exec(
        select(TrainingSessionDB)
        .where(TrainingSessionDB.user_id == user.id)
        .where(TrainingSessionDB.session_date == target)
        .where(TrainingSessionDB.status == "active")
    ).first()

    active_sets = 0
    if active:
        active_sets = len(
            session.exec(
                select(TrainingSetResultDB)
                .where(TrainingSetResultDB.session_id == active.id)
                .where(TrainingSetResultDB.user_id == user.id)
                .where(TrainingSetResultDB.completed == True)
            ).all()
        )

    planned_sets = sum(
        max(0, int(item.get("sets") or 0))
        for item in exercises
    )

    decision = decision_for_user(user=user, db=session)
    execution_allowed = training_start_allowed(decision)

    return {
        "date": target.isoformat(),
        "day_label": _DAY_LABELS[target.weekday()],
        "has_workout": bool(exercises),
        "plan_stale": plan_stale,
        "can_start": execution_allowed and ((bool(exercises) and not plan_stale) or bool(active)),
        "plan": meta,
        "exercises": exercises,
        "session": {
            "id": active.id if active else None,
            "status": active.status if active else None,
            "completed_sets": active_sets,
            "planned_sets": planned_sets,
            "completion_pct": (
                round((active_sets / planned_sets) * 100, 1)
                if planned_sets else 0
            ),
        },
        "active_session_id": active.id if active else None,
        "message": (
            "Plan jest nieaktualny względem profilu lub assessmentu. Wygeneruj aktualny plan przed rozpoczęciem nowego treningu."
            if plan_stale and not active
            else "Dzisiejszy trening pochodzi z zastosowanej adaptacji planu."
            if meta["source"] == "adaptive"
            else "Dzisiejszy trening pochodzi z bazowego planu tygodniowego."
        ),
    }


@router.post("/sessions/start")
def start_training_session(
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    target_date = _today_warsaw()

    decision = decision_for_user(user=user, db=session)
    execution_allowed = training_start_allowed(decision)

    # Serialize session creation for this user. The UPDATE takes a database
    # row lock until the transaction commits, so concurrent starts re-check
    # for an active session only after the preceding start has committed.
    # This avoids relying on an application-level SELECT-then-INSERT check.
    try:
        claimed_user = session.exec(
            update(UserDB)
            .where(UserDB.id == user.id)
            .values(updated_at=UserDB.updated_at)
        ).rowcount
    except SQLAlchemyError as exc:
        # A concurrent SQLite/Postgres writer can reject the claim before the
        # lock is acquired. Roll back the read transaction and fail closed;
        # never continue into the SELECT-then-INSERT path without the claim.
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail="Rozpoczęcie treningu jest chwilowo zablokowane — spróbuj ponownie",
        ) from exc
    if claimed_user != 1:
        session.rollback()
        raise HTTPException(status_code=409, detail="Nie udało się zarezerwować rozpoczęcia treningu")

    active = session.exec(
        select(TrainingSessionDB)
        .where(TrainingSessionDB.user_id == user.id)
        .where(TrainingSessionDB.session_date == target_date)
        .where(TrainingSessionDB.status == "active")
    ).first()
    if active:
        sets = list(
            session.exec(
                select(TrainingSetResultDB)
                .where(TrainingSetResultDB.session_id == active.id)
                .where(TrainingSetResultDB.user_id == user.id)
                .order_by(TrainingSetResultDB.exercise_key, TrainingSetResultDB.set_number)
            ).all()
        )
        serialized = _serialize_session(active, sets)
        serialized["execution_blocked"] = not execution_allowed
        serialized["execution_block_reason"] = (
            decision.get("action") if not execution_allowed else None
        )
        return {"status": "resumed", "session": serialized}

    if not execution_allowed:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "TRAINING_START_BLOCKED",
                "decision": decision["decision"],
                "priority": decision["priority"],
                "action": decision["action"],
                "reason_codes": decision["reason_codes"],
            },
        )

    base_plan = _load_base_plan(user)
    if _base_plan_is_stale(user, session, base_plan):
        raise HTTPException(status_code=409, detail="Plan jest nieaktualny względem profilu lub assessmentu — wygeneruj go ponownie.")

    plan, plan_meta = _effective_plan(user, session)

    # Blokuj rozpoczęcie treningu na planie z błędami walidacji krytycznymi.
    # Stare plany bez metadanych walidacji (passed niewystępujące) nie są blokowane.
    plan_validation = plan.get("_planner", {}).get("plan_validation", {})
    if plan_validation.get("passed") is False:
        blocking_errors = plan_validation.get("errors", [])
        raise HTTPException(
            status_code=409,
            detail={
                "code": "PLAN_VALIDATION_BLOCKED",
                "errors": blocking_errors,
                "message": "Plan nie przeszedł walidacji końcowej i nie może zostać rozpoczęty: " + "; ".join(blocking_errors),
            },
        ) from None

    exercises = [
        _normalize_plan_item(item, index)
        for index, item in enumerate(_extract_workout(plan, target_date))
        if isinstance(item, dict)
    ]
    if not exercises:
        raise HTTPException(status_code=404, detail="Brak zaplanowanego treningu na dziś")

    # Uzupełnij ćwiczenia wagami i powtórzeniami z progression engine
    exercises = _enrich_plan_with_progressions(exercises, user.id, session, user)

    snapshot = {
        "session_date": target_date.isoformat(),
        "day_label": _DAY_LABELS[target_date.weekday()],
        "exercises": exercises,
        "plan_source": plan_meta["source"],
        "plan_version": plan_meta["version"],
        "plan_source_session_ids": plan_meta["source_session_ids"],
    }
    new_session = TrainingSessionDB(
        user_id=user.id,
        session_date=target_date,
        status="active",
        planned_snapshot_json=json.dumps(snapshot, ensure_ascii=False),
    )
    session.add(new_session)
    try:
        session.commit()
        session.refresh(new_session)
    except SQLAlchemyError as exc:
        session.rollback()
        active = session.exec(select(TrainingSessionDB).where(TrainingSessionDB.user_id == user.id).where(TrainingSessionDB.session_date == target_date).where(TrainingSessionDB.status == "active")).first()
        if active:
            sets = list(session.exec(select(TrainingSetResultDB).where(TrainingSetResultDB.session_id == active.id).where(TrainingSetResultDB.user_id == user.id).order_by(TrainingSetResultDB.exercise_key, TrainingSetResultDB.set_number)).all())
            return {"status": "resumed", "session": _serialize_session(active, sets)}
        raise HTTPException(status_code=500, detail="Nie udało się rozpocząć sesji") from exc

    return {"status": "started", "session": _serialize_session(new_session, [])}


def _find_active_basketball_session(session: Session, user_id: str) -> Optional[TrainingSessionDB]:
    """Return the newest active basketball session for this user (if any)."""
    rows = list(
        session.exec(
            select(TrainingSessionDB)
            .where(TrainingSessionDB.user_id == user_id)
            .where(TrainingSessionDB.status == "active")
            .order_by(TrainingSessionDB.created_at.desc())
        ).all()
    )
    for row in rows:
        if (row.planned_snapshot().get("session_type") or "strength") == "basketball":
            return row
    return None


@router.get("/sessions/basketball/active")
def get_active_basketball_session(
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    active = _find_active_basketball_session(session, user.id)
    if not active:
        return {"has_active": False, "session": None}
    attempts = _session_drill_results(session, user.id, active.id)
    return {
        "has_active": True,
        "session": _serialize_session(active, [], drill_results=attempts),
    }


@router.post("/sessions/{session_id}/cancel")
def cancel_training_session(
    session_id: str,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    row = _owned_session(session, user, session_id)
    if row.status != "active":
        raise HTTPException(status_code=409, detail="Można anulować tylko aktywną sesję")
    is_basketball = (row.planned_snapshot().get("session_type") or "strength") == "basketball"
    if is_basketball:
        attempts = _session_drill_results(session, user.id, row.id)
        if attempts:
            raise HTTPException(
                status_code=409,
                detail="Sesja ma już zapisane wyniki — zakończ ją zamiast anulować, aby nie utracić danych.",
            )
    else:
        sets = list(
            session.exec(
                select(TrainingSetResultDB)
                .where(TrainingSetResultDB.session_id == row.id)
                .where(TrainingSetResultDB.user_id == user.id)
            ).all()
        )
        if sets:
            raise HTTPException(
                status_code=409,
                detail="Sesja ma już zapisane serie — zakończ ją zamiast anulować.",
            )
    row.status = "cancelled"
    row.updated_at = datetime.now()
    session.add(row)
    try:
        session.commit()
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail="Nie udało się anulować sesji") from exc
    return {"status": "cancelled", "session_id": row.id}


@router.post("/sessions/basketball/start")
def start_basketball_session(
    payload: BasketballSessionStartRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    drill = get_basketball_drill(payload.drill_id.strip())
    if not drill:
        raise HTTPException(status_code=404, detail="Nie znaleziono drilla w kanonicznym katalogu")

    target_date = _today_warsaw()
    try:
        claimed_user = session.exec(
            update(UserDB)
            .where(UserDB.id == user.id)
            .values(updated_at=UserDB.updated_at)
        ).rowcount
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail="Rozpoczęcie sesji jest chwilowo zablokowane — spróbuj ponownie",
        ) from exc
    if claimed_user != 1:
        session.rollback()
        raise HTTPException(status_code=409, detail="Nie udało się zarezerwować rozpoczęcia sesji")

    active = session.exec(
        select(TrainingSessionDB)
        .where(TrainingSessionDB.user_id == user.id)
        .where(TrainingSessionDB.session_date == target_date)
        .where(TrainingSessionDB.status == "active")
    ).first()
    if not active:
        active = _find_active_basketball_session(session, user.id)
    if active:
        active_planned = active.planned_snapshot()
        if (active_planned.get("session_type") or "strength") != "basketball":
            raise HTTPException(
                status_code=409,
                detail="Masz już aktywną sesję siłową na dziś — zakończ ją przed rozpoczęciem drilla koszykarskiego.",
            )
        active_drill = active_planned.get("drill") or {}
        if active_drill.get("id") == drill["id"]:
            attempts = _session_drill_results(session, user.id, active.id)
            return {"status": "resumed", "session": _serialize_session(active, [], drill_results=attempts)}
        raise HTTPException(
            status_code=409,
            detail=f"Masz już aktywną sesję koszykarską ({active_drill.get('name') or 'drill'}) — zakończ ją przed rozpoczęciem kolejnego drilla.",
        )

    drill_snapshot = dict(drill)
    if payload.development_plan_id and payload.scheduled_activity_id:
        dev_plan_row = session.exec(
            select(BasketballDevelopmentPlanDB)
            .where(BasketballDevelopmentPlanDB.id == payload.development_plan_id)
            .where(BasketballDevelopmentPlanDB.user_id == user.id)
        ).first()
        if dev_plan_row and dev_plan_row.plan_json:
            try:
                plan_data = json.loads(dev_plan_row.plan_json)
            except (TypeError, ValueError):
                plan_data = {}
            for act in (plan_data.get("weekly_schedule") or []):
                if isinstance(act, dict) and str(act.get("activity_id") or "") == str(payload.scheduled_activity_id):
                    matched_drill = next(
                        (
                            pd for pd in (act.get("drills") or [])
                            if isinstance(pd, dict) and str(pd.get("drill_id") or "") == drill["id"]
                        ),
                        None,
                    )
                    if matched_drill:
                        for field in (
                            "sets",
                            "repetitions",
                            "duration",
                            "estimated_duration_minutes",
                            "target_criteria",
                            "variant_note",
                            "participant_variant_applied",
                            "selected_difficulty_variant",
                        ):
                            if matched_drill.get(field) is not None:
                                drill_snapshot[field] = matched_drill[field]
                    break

    snapshot = {
        "session_type": "basketball",
        "session_date": target_date.isoformat(),
        "day_label": _DAY_LABELS[target_date.weekday()],
        "drill": drill_snapshot,
        "exercises": [],
    }
    if payload.scheduled_activity_id or payload.development_plan_id:
        snapshot["development_plan_link"] = {
            "development_plan_id": payload.development_plan_id,
            "scheduled_activity_id": payload.scheduled_activity_id,
            "scheduled_day": payload.scheduled_day,
            "scheduled_title": payload.scheduled_title,
        }
    new_session = TrainingSessionDB(
        user_id=user.id,
        session_date=target_date,
        status="active",
        planned_snapshot_json=json.dumps(snapshot, ensure_ascii=False),
    )
    session.add(new_session)
    try:
        session.commit()
        session.refresh(new_session)
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail="Nie udało się rozpocząć sesji koszykarskiej") from exc

    return {"status": "started", "session": _serialize_session(new_session, [], drill_results=[])}


@router.post("/sessions/{session_id}/basketball-results")
def log_basketball_session_result(
    session_id: str,
    payload: BasketballDrillResultRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    row = _owned_session(session, user, session_id)
    if row.status != "active":
        raise HTTPException(status_code=409, detail="Zakończona sesja nie może być edytowana")
    planned = row.planned_snapshot()
    if (planned.get("session_type") or "strength") != "basketball":
        raise HTTPException(status_code=409, detail="Ta sesja nie jest sesją koszykarską")

    drill = get_basketball_drill(payload.drill_id.strip())
    if not drill:
        raise HTTPException(status_code=404, detail="Nie znaleziono drilla w kanonicznym katalogu")
    planned_drill = planned.get("drill") or {}
    if planned_drill.get("id") and planned_drill["id"] != drill["id"]:
        raise HTTPException(status_code=422, detail="Drill nie pasuje do rozpoczętej sesji")

    schema = drill.get("result_schema") or {}
    schema_fields = schema.get("fields") or []
    field_map = {f["name"]: f for f in schema_fields}
    top_level_metric_names = ("made", "attempts", "errors", "time_seconds", "distance_meters", "duration_seconds", "value", "unit")

    merged_metrics: dict[str, Any] = {}
    for fname in top_level_metric_names:
        fval = getattr(payload, fname)
        if fval is not None:
            merged_metrics[fname] = fval
    raw_spots = payload.spots
    if payload.metrics:
        for k, v in payload.metrics.items():
            if k == "spots":
                if raw_spots is None:
                    raw_spots = v
                continue
            if v is not None:
                merged_metrics[k] = v

    validated_metrics: dict[str, Any] = {}
    for fname, raw_val in merged_metrics.items():
        if fname not in field_map:
            raise HTTPException(
                status_code=422,
                detail=f"Metryka '{fname}' nie pasuje do typu wyniku '{drill['result_type']}' dla tego drilla",
            )
        fdef = field_map[fname]
        ftype = fdef.get("type", "float")
        if ftype == "str":
            if not isinstance(raw_val, str):
                raise HTTPException(status_code=422, detail=f"Pole '{fdef['label']}' musi być tekstem")
            cleaned = raw_val.strip()
            if not cleaned:
                continue
            validated_metrics[fname] = cleaned[:30]
        elif ftype == "int":
            if isinstance(raw_val, bool) or not isinstance(raw_val, (int, float)) or float(raw_val) != int(raw_val):
                raise HTTPException(status_code=422, detail=f"Pole '{fdef['label']}' musi być liczbą całkowitą")
            num_val = int(raw_val)
            if fdef.get("min") is not None and num_val < fdef["min"]:
                raise HTTPException(status_code=422, detail=f"Pole '{fdef['label']}' nie może być mniejsze niż {fdef['min']}")
            if fdef.get("max") is not None and num_val > fdef["max"]:
                raise HTTPException(status_code=422, detail=f"Pole '{fdef['label']}' nie może być większe niż {fdef['max']}")
            validated_metrics[fname] = num_val
        else:
            if isinstance(raw_val, bool) or not isinstance(raw_val, (int, float)):
                raise HTTPException(status_code=422, detail=f"Pole '{fdef['label']}' musi być liczbą")
            num_val = float(raw_val)
            if fdef.get("min") is not None and num_val < fdef["min"]:
                raise HTTPException(status_code=422, detail=f"Pole '{fdef['label']}' nie może być mniejsze niż {fdef['min']}")
            if fdef.get("max") is not None and num_val > fdef["max"]:
                raise HTTPException(status_code=422, detail=f"Pole '{fdef['label']}' nie może być większe niż {fdef['max']}")
            validated_metrics[fname] = num_val

    validated_spots: list[dict[str, Any]] = []
    if raw_spots is not None:
        allowed_spots = {s["spot_id"]: s for s in (schema.get("spots") or []) if isinstance(s, dict) and s.get("spot_id")}
        if not allowed_spots:
            raise HTTPException(
                status_code=422,
                detail="Ten drill nie obsługuje szczegółowego podziału na pozycje",
            )
        if not isinstance(raw_spots, list):
            raise HTTPException(status_code=422, detail="Szczegółowe pozycje muszą być listą")
        seen_spot_ids: set[str] = set()
        for item in raw_spots:
            if not isinstance(item, dict):
                raise HTTPException(status_code=422, detail="Każda pozycja musi być obiektem")
            spot_id = str(item.get("spot_id") or "").strip()
            if spot_id not in allowed_spots:
                raise HTTPException(
                    status_code=422,
                    detail=f"Nieznana pozycja '{spot_id}' dla tego drilla",
                )
            if spot_id in seen_spot_ids:
                raise HTTPException(status_code=422, detail=f"Zduplikowana pozycja '{spot_id}'")
            seen_spot_ids.add(spot_id)
            spot_label = str(allowed_spots[spot_id].get("label") or spot_id)
            raw_made = item.get("made", 0)
            raw_attempts = item.get("attempts", 0)
            if (
                isinstance(raw_made, bool)
                or not isinstance(raw_made, (int, float))
                or float(raw_made) != int(raw_made)
                or isinstance(raw_attempts, bool)
                or not isinstance(raw_attempts, (int, float))
                or float(raw_attempts) != int(raw_attempts)
            ):
                raise HTTPException(status_code=422, detail=f"Wynik dla pozycji '{spot_label}' musi być liczbą całkowitą")
            spot_made = int(raw_made)
            spot_attempts = int(raw_attempts)
            if spot_made < 0 or spot_attempts < 0 or spot_made > 5000 or spot_attempts > 5000:
                raise HTTPException(status_code=422, detail=f"Nieprawidłowy zakres wartości dla pozycji '{spot_label}'")
            if spot_made > spot_attempts:
                raise HTTPException(
                    status_code=422,
                    detail=f"Liczba trafień w pozycji '{spot_label}' nie może przekraczać liczby prób",
                )
            if spot_attempts == 0:
                continue
            validated_spots.append({
                "spot_id": spot_id,
                "label": spot_label,
                "made": spot_made,
                "attempts": spot_attempts,
            })
        if not validated_spots:
            raise HTTPException(
                status_code=422,
                detail="Podaj wynik przynajmniej dla jednej pozycji lub zapisz sam wynik ogólny",
            )
        sum_made = sum(s["made"] for s in validated_spots)
        sum_attempts = sum(s["attempts"] for s in validated_spots)
        if "made" in validated_metrics and validated_metrics["made"] != sum_made:
            raise HTTPException(
                status_code=422,
                detail=f"Suma trafień z pozycji ({sum_made}) nie zgadza się z ogólną liczbą trafień ({validated_metrics['made']})",
            )
        if "attempts" in validated_metrics and validated_metrics["attempts"] != sum_attempts:
            raise HTTPException(
                status_code=422,
                detail=f"Suma prób z pozycji ({sum_attempts}) nie zgadza się z ogólną liczbą prób ({validated_metrics['attempts']})",
            )
        validated_metrics.setdefault("made", sum_made)
        validated_metrics.setdefault("attempts", sum_attempts)
        validated_metrics["spots"] = validated_spots

    for fdef in schema_fields:
        fname = fdef["name"]
        if fdef.get("required") and fname not in validated_metrics:
            raise HTTPException(
                status_code=422,
                detail=f"Pole '{fdef['label']}' jest wymagane dla tego drilla",
            )

    def _check_pair(num_key: str, den_key: str, label: str) -> None:
        if num_key in validated_metrics and den_key in validated_metrics:
            if validated_metrics[num_key] > validated_metrics[den_key]:
                raise HTTPException(status_code=422, detail=f"{label} nie może przekraczać liczby prób")

    _check_pair("made", "attempts", "Liczba trafień/wykonań")
    _check_pair("left_made", "left_attempts", "Liczba trafień z lewej strony")
    _check_pair("right_made", "right_attempts", "Liczba trafień z prawej strony")
    _check_pair("correct_decisions", "decision_attempts", "Liczba trafnych decyzji")
    if drill["result_type"] == "decisions":
        _check_pair("correct_decisions", "attempts", "Liczba trafnych decyzji")

    has_metric = any(k != "unit" for k in validated_metrics)
    if not has_metric and not payload.notes.strip():
        raise HTTPException(status_code=422, detail="Podaj przynajmniej jedną metrykę wykonania lub notatkę")

    resolved_unit = validated_metrics.get("unit")
    if resolved_unit is None and drill["result_type"] in ("vertical_jump", "vertical_jump_stability"):
        resolved_unit = "cm"

    existing = session.exec(
        select(SportAttemptDB)
        .where(SportAttemptDB.user_id == user.id)
        .where(SportAttemptDB.client_id == payload.client_id)
    ).first()
    if existing:
        if existing.session_id != row.id:
            raise HTTPException(status_code=409, detail="Ten client_id został już użyty w innej sesji")
        return {"status": "ok", "idempotent": True, "result": existing.to_dict()}

    resolved_attempt_date = row.session_date
    if payload.attempt_date:
        try:
            parsed_date = date.fromisoformat(payload.attempt_date.strip())
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Nieprawidłowy format daty wykonania (YYYY-MM-DD)") from exc
        if parsed_date > _today_warsaw():
            raise HTTPException(status_code=422, detail="Data wykonania drilla nie może być z przyszłości")
        resolved_attempt_date = parsed_date

    attempt = SportAttemptDB(
        user_id=user.id,
        session_id=row.id,
        drill_id=drill["id"],
        result_type=drill["result_type"],
        attempt_date=resolved_attempt_date,
        source="training_basketball",
        category=drill["category"],
        made=validated_metrics.get("made"),
        attempts=validated_metrics.get("attempts"),
        errors=validated_metrics.get("errors"),
        time_seconds=validated_metrics.get("time_seconds"),
        distance_meters=validated_metrics.get("distance_meters"),
        duration_seconds=validated_metrics.get("duration_seconds"),
        rpe=payload.rpe,
        value=validated_metrics.get("value"),
        unit=resolved_unit,
        metrics_json=json.dumps(validated_metrics, ensure_ascii=False) if validated_metrics else None,
        drill_name=drill["name"],
        notes=payload.notes.strip(),
        client_id=payload.client_id,
    )
    session.add(attempt)
    try:
        session.commit()
        session.refresh(attempt)
    except IntegrityError:
        session.rollback()
        existing = session.exec(
            select(SportAttemptDB)
            .where(SportAttemptDB.user_id == user.id)
            .where(SportAttemptDB.client_id == payload.client_id)
        ).first()
        if existing and existing.session_id == row.id:
            return {"status": "ok", "idempotent": True, "result": existing.to_dict()}
        raise HTTPException(status_code=409, detail="Konflikt zapisu wyniku drilla")
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail="Nie udało się zapisać wyniku drilla") from exc

    return {"status": "ok", "idempotent": False, "result": attempt.to_dict()}


@router.get("/sessions/{session_id}")
def get_training_session(
    session_id: str,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    row = _owned_session(session, user, session_id)
    if (row.planned_snapshot().get("session_type") or "strength") == "basketball":
        attempts = _session_drill_results(session, user.id, row.id)
        return {"session": _serialize_session(row, [], drill_results=attempts)}
    sets = list(
        session.exec(
            select(TrainingSetResultDB)
            .where(TrainingSetResultDB.session_id == row.id)
            .where(TrainingSetResultDB.user_id == user.id)
            .order_by(TrainingSetResultDB.exercise_key, TrainingSetResultDB.set_number)
        ).all()
    )
    return {"session": _serialize_session(row, sets)}


@router.post("/sessions/{session_id}/sets")
def log_training_set(
    session_id: str,
    payload: TrainingSetResultRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    row = _owned_session(session, user, session_id)
    if row.status != "active":
        raise HTTPException(status_code=409, detail="Zakończona sesja nie może być edytowana")

    decision = decision_for_user(user=user, db=session)
    if not training_start_allowed(decision):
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

    planned = next(
        (
            item for item in row.planned_snapshot().get("exercises", [])
            if str(item.get("exercise_key")) == payload.exercise_key
        ),
        None,
    )
    if planned is None:
        raise HTTPException(status_code=422, detail="Ćwiczenie nie należy do snapshotu sesji")

    planned_sets = max(0, int(planned.get("sets") or 0))
    if planned_sets and payload.set_number > planned_sets:
        raise HTTPException(status_code=422, detail="Numer serii wykracza poza zaplanowaną liczbę serii")

    existing = None
    if payload.client_id:
        existing = session.exec(
            select(TrainingSetResultDB)
            .where(TrainingSetResultDB.session_id == row.id)
            .where(TrainingSetResultDB.user_id == user.id)
            .where(TrainingSetResultDB.client_id == payload.client_id)
        ).first()

    if existing is None:
        existing = session.exec(
            select(TrainingSetResultDB)
            .where(TrainingSetResultDB.session_id == row.id)
            .where(TrainingSetResultDB.user_id == user.id)
            .where(TrainingSetResultDB.exercise_key == payload.exercise_key)
            .where(TrainingSetResultDB.set_number == payload.set_number)
        ).first()

    # Revalidate the active state atomically before mutating any set result.
    # The conditional UPDATE holds the database write/row lock until commit,
    # so completion either waits for this set to commit or wins and makes
    # this claim fail. The initial ORM status check above is only an early exit.
    claimed = session.exec(
        update(TrainingSessionDB)
        .where(TrainingSessionDB.id == row.id)
        .where(TrainingSessionDB.user_id == user.id)
        .where(TrainingSessionDB.status == "active")
        .values(updated_at=datetime.now())
    ).rowcount
    if claimed != 1:
        session.rollback()
        raise HTTPException(status_code=409, detail="Zakończona sesja nie może być edytowana")

    if existing:
        if payload.client_id:
            existing.client_id = payload.client_id
        existing.actual_reps = payload.actual_reps
        existing.actual_weight_kg = payload.actual_weight_kg
        existing.actual_rpe = payload.actual_rpe
        existing.completed = payload.completed
        existing.note = payload.note
        if payload.logged_at:
            existing.logged_at = payload.logged_at
        result = existing
    else:
        result = TrainingSetResultDB(
            session_id=row.id,
            user_id=user.id,
            client_id=payload.client_id,
            exercise_key=payload.exercise_key,
            exercise_name=str(planned.get("exercise_name") or "Ćwiczenie"),
            set_number=payload.set_number,
            planned_reps=planned.get("reps"),
            planned_weight_kg=planned.get("weight_kg"),
            actual_reps=payload.actual_reps,
            actual_weight_kg=payload.actual_weight_kg,
            actual_rpe=payload.actual_rpe,
            completed=payload.completed,
            note=payload.note,
            logged_at=payload.logged_at or datetime.now(),
        )
    session.add(result)
    row.updated_at = datetime.now()
    session.add(row)
    try:
        session.commit()
        session.refresh(result)
    except IntegrityError:
        session.rollback()
        existing = session.exec(
            select(TrainingSetResultDB)
            .where(TrainingSetResultDB.session_id == row.id)
            .where(TrainingSetResultDB.user_id == user.id)
            .where(TrainingSetResultDB.exercise_key == payload.exercise_key)
            .where(TrainingSetResultDB.set_number == payload.set_number)
        ).first()
        if existing is None:
            raise HTTPException(status_code=409, detail="Konflikt zapisu serii")
        # IntegrityError rolled back the original claim; reacquire it before
        # the duplicate-set update so the conflict path cannot bypass closure.
        claimed = session.exec(
            update(TrainingSessionDB)
            .where(TrainingSessionDB.id == row.id)
            .where(TrainingSessionDB.user_id == user.id)
            .where(TrainingSessionDB.status == "active")
            .values(updated_at=datetime.now())
        ).rowcount
        if claimed != 1:
            session.rollback()
            raise HTTPException(status_code=409, detail="Zakończona sesja nie może być edytowana")
        existing.actual_reps = payload.actual_reps
        existing.actual_weight_kg = payload.actual_weight_kg
        existing.actual_rpe = payload.actual_rpe
        existing.completed = payload.completed
        existing.note = payload.note
        session.add(existing)
        try:
            session.commit()
            session.refresh(existing)
        except SQLAlchemyError as exc:
            session.rollback()
            raise HTTPException(status_code=500, detail="Nie udało się zapisać serii") from exc
        result = existing
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail="Nie udało się zapisać serii") from exc

    return {
        "status": "updated" if existing else "created",
        "set": {
            "id": result.id,
            "client_id": result.client_id,
            "exercise_key": result.exercise_key,
            "exercise_name": result.exercise_name,
            "set_number": result.set_number,
            "planned_reps": result.planned_reps,
            "planned_weight_kg": result.planned_weight_kg,
            "actual_reps": result.actual_reps,
            "actual_weight_kg": result.actual_weight_kg,
            "actual_rpe": result.actual_rpe,
            "completed": result.completed,
            "note": result.note,
        },
    }



@router.get("/sessions/{session_id}/analysis")
def analyze_training_session(
    session_id: str,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Return deterministic post-session facts without changing the plan."""
    row = _owned_session(session, user, session_id)
    sets = list(
        session.exec(
            select(TrainingSetResultDB)
            .where(TrainingSetResultDB.session_id == row.id)
            .where(TrainingSetResultDB.user_id == user.id)
            .order_by(TrainingSetResultDB.exercise_key, TrainingSetResultDB.set_number)
        ).all()
    )

    planned_items = {
        str(item.get("exercise_key")): item
        for item in row.planned_snapshot().get("exercises", [])
        if isinstance(item, dict)
    }
    by_exercise: dict[str, list[TrainingSetResultDB]] = {}
    for item in sets:
        by_exercise.setdefault(item.exercise_key, []).append(item)

    exercises = []
    for key, planned in planned_items.items():
        actual = by_exercise.get(key, [])
        planned_sets = max(0, int(planned.get("sets") or 0))
        completed = [item for item in actual if item.completed]
        target_reps = int(planned.get("reps") or 0)
        target_weight = float(planned.get("weight_kg") or 0)
        avg_reps = round(sum(item.actual_reps for item in completed) / len(completed), 2) if completed else 0
        avg_weight = round(sum(float(item.actual_weight_kg or 0) for item in completed) / len(completed), 2) if completed else 0
        rpes = [item.actual_rpe for item in completed if item.actual_rpe is not None]
        avg_rpe = round(sum(rpes) / len(rpes), 2) if rpes else None
        exercises.append({
            "exercise_key": key,
            "exercise_name": str(planned.get("exercise_name") or "Ćwiczenie"),
            "planned_sets": planned_sets,
            "completed_sets": len(completed),
            "set_completion_pct": round((len(completed) / planned_sets) * 100, 1) if planned_sets else 0,
            "planned_reps": target_reps,
            "average_actual_reps": avg_reps,
            "reps_delta": round(avg_reps - target_reps, 2) if completed else None,
            "planned_weight_kg": target_weight,
            "average_actual_weight_kg": avg_weight,
            "weight_delta_kg": round(avg_weight - target_weight, 2) if completed else None,
            "average_rpe": avg_rpe,
        })

    total_planned_sets = sum(item["planned_sets"] for item in exercises)
    total_completed_sets = sum(item["completed_sets"] for item in exercises)
    return {
        "session_id": row.id,
        "session_date": row.session_date.isoformat(),
        "status": row.status,
        "final_rpe": row.final_rpe,
        "planned_sets": total_planned_sets,
        "completed_sets": total_completed_sets,
        "completion_pct": round((total_completed_sets / total_planned_sets) * 100, 1) if total_planned_sets else 0,
        "exercises": exercises,
    }


_PROGRESSION_HIGH_RPE = 8
_PROGRESSION_LOW_COMPLETION_PCT = 80


def _progression_decision(planned: dict[str, Any], completed_sets: list[TrainingSetResultDB]) -> dict[str, Any]:
    """Compatibility wrapper around the canonical Stage 8B evaluator."""
    return evaluate_exercise(planned, completed_sets)


@router.get("/sessions/{session_id}/progression")
def get_training_progression(
    session_id: str,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Return conservative deterministic next-step decisions without mutating a plan."""
    row = _owned_session(session, user, session_id)
    sets = list(
        session.exec(
            select(TrainingSetResultDB)
            .where(TrainingSetResultDB.session_id == row.id)
            .where(TrainingSetResultDB.user_id == user.id)
            .order_by(TrainingSetResultDB.exercise_key, TrainingSetResultDB.set_number)
        ).all()
    )

    planned_items = {
        str(item.get("exercise_key")): item
        for item in row.planned_snapshot().get("exercises", [])
        if isinstance(item, dict)
    }
    by_exercise: dict[str, list[TrainingSetResultDB]] = {}
    for item in sets:
        if item.completed:
            by_exercise.setdefault(item.exercise_key, []).append(item)

    exercises = []
    for key, planned in planned_items.items():
        result = _progression_decision(planned, by_exercise.get(key, []))
        result["exercise_key"] = key
        result["exercise_name"] = str(planned.get("exercise_name") or "Ćwiczenie")
        exercises.append(result)

    counts = {"progress": 0, "maintain": 0, "reduce": 0, "insufficient_data": 0}
    for item in exercises:
        counts[item["decision"]] += 1

    return {
        "session_id": row.id,
        "session_date": row.session_date.isoformat(),
        "status": row.status,
        "rules": {
            "high_rpe_threshold": _PROGRESSION_HIGH_RPE,
            "low_completion_pct": _PROGRESSION_LOW_COMPLETION_PCT,
            "mutates_plan": False,
        },
        "summary": counts,
        "exercises": exercises,
    }


def _round_load(value: float) -> float:
    return round(value / 2.5) * 2.5


def _next_plan_exercise(planned: dict[str, Any], decision: dict[str, Any]) -> dict[str, Any]:
    """Compatibility wrapper around the canonical Stage 8C adaptation policy."""
    return adapt_exercise(planned, decision)


@router.get("/sessions/{session_id}/next-plan-preview")
def preview_next_training_plan(
    session_id: str,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Preview the next training adjustments; never writes to weekly_plan_json."""
    row = _owned_session(session, user, session_id)
    sets = list(
        session.exec(
            select(TrainingSetResultDB)
            .where(TrainingSetResultDB.session_id == row.id)
            .where(TrainingSetResultDB.user_id == user.id)
            .order_by(TrainingSetResultDB.exercise_key, TrainingSetResultDB.set_number)
        ).all()
    )

    planned_items = [
        item for item in row.planned_snapshot().get("exercises", [])
        if isinstance(item, dict)
    ]
    by_exercise: dict[str, list[TrainingSetResultDB]] = {}
    for item in sets:
        if item.completed:
            by_exercise.setdefault(item.exercise_key, []).append(item)

    exercises = []
    # Progresja per ćwiczenie — jedna spójna polityka decyzyjna.
    prog_rows: dict[str, ExerciseProgressionDB] = {
        row.exercise_key: row
        for row in session.exec(
            select(ExerciseProgressionDB)
            .where(ExerciseProgressionDB.user_id == user.id)
        ).all()
    }
    for planned in planned_items:
        key = str(planned.get("exercise_key") or "")
        prog = prog_rows.get(key)
        result = _unified_exercise_decision(
            planned,
            by_exercise.get(key, []),
            prog,
            user,
            final_rpe=row.final_rpe,
        )
        exercises.append({
            "exercise_key": key,
            "exercise_name": str(planned.get("exercise_name") or "Ćwiczenie"),
            "decision": result["decision"],
            "action": result["action"],
            "current": {
                "sets": int(planned.get("sets") or 0),
                "reps": int(planned.get("reps") or 0),
                "weight_kg": float(planned.get("weight_kg") or 0),
            },
            "proposed": {
                "sets": int(planned.get("sets") or 0),
                "reps": result["next_reps"],
                "weight_kg": result["next_weight_kg"],
            },
            "reason_codes": result.get("reason_codes", []),
            "reason": result["reason"],
            "calibration_required": result.get("calibration_required", False),
        })

    return {
        "session_id": row.id,
        "session_date": row.session_date.isoformat(),
        "source": "deterministic_session_result",
        "plan_mutated": False,
        "exercises": exercises,
    }




@router.get("/adaptive/preview")
def get_adaptive_training_preview(
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Build a trend-aware, conservative read-only adaptation preview."""
    proposed_plan, source_ids, canonical_summary = _build_adaptive_plan(user.id, session)
    sessions = list(
        session.exec(
            select(TrainingSessionDB)
            .where(TrainingSessionDB.user_id == user.id)
            .where(TrainingSessionDB.status == "completed")
            .order_by(TrainingSessionDB.session_date.desc(), TrainingSessionDB.completed_at.desc())
            .limit(6)
        ).all()
    )
    if not sessions:
        return {
            "has_data": False,
            "sessions_analyzed": 0,
            "source_session_ids": [],
            "latest_session": None,
            "exercises": [],
            "plan_mutated": False,
        }

    source_ids = [item.id for item in sessions]
    session_sets: dict[str, list[TrainingSetResultDB]] = {}
    for training in sessions:
        session_sets[training.id] = list(
            session.exec(
                select(TrainingSetResultDB)
                .where(TrainingSetResultDB.session_id == training.id)
                .where(TrainingSetResultDB.user_id == user.id)
                .where(TrainingSetResultDB.completed == True)
                .order_by(TrainingSetResultDB.exercise_key, TrainingSetResultDB.set_number)
            ).all()
        )

    by_exercise: dict[str, list[tuple[TrainingSessionDB, TrainingSetResultDB]]] = {}
    for training in sessions:
        for item in session_sets[training.id]:
            by_exercise.setdefault(item.exercise_key, []).append((training, item))

    latest = sessions[0]
    latest_items = [
        item for item in latest.planned_snapshot().get("exercises", [])
        if isinstance(item, dict)
    ]

    # Progresja per ćwiczenie — jedna spójna polityka decyzyjna (używana też przez _build_adaptive_plan).
    prog_rows: dict[str, ExerciseProgressionDB] = {
        row.exercise_key: row
        for row in session.exec(
            select(ExerciseProgressionDB)
            .where(ExerciseProgressionDB.user_id == user.id)
        ).all()
    }

    preview = []
    for planned in latest_items:
        key = str(planned.get("exercise_key") or "")
        if not key:
            continue
        latest_completed = [item for item in session_sets[latest.id] if item.exercise_key == key]
        prog = prog_rows.get(key)
        result = _unified_exercise_decision(
            planned,
            latest_completed,
            prog,
            user,
            final_rpe=latest.final_rpe,
        )

        history = by_exercise.get(key, [])
        grouped: list[dict[str, Any]] = []
        for training in sessions:
            sets_for_session = [item for owner, item in history if owner.id == training.id]
            if not sets_for_session:
                continue
            reps = [item.actual_reps for item in sets_for_session]
            weights = [float(item.actual_weight_kg or 0) for item in sets_for_session]
            rpes = [item.actual_rpe for item in sets_for_session if item.actual_rpe is not None]
            grouped.append({
                "session_id": training.id,
                "date": training.session_date.isoformat(),
                "average_reps": round(sum(reps) / len(reps), 2) if reps else None,
                "average_weight_kg": round(sum(weights) / len(weights), 2) if weights else None,
                "average_rpe": round(sum(rpes) / len(rpes), 2) if rpes else None,
                "completed_sets": len(sets_for_session),
            })
        recent = grouped[:3]
        trend = "insufficient_data"
        trend_delta = None
        if len(recent) >= 2:
            latest_metric = recent[0]["average_weight_kg"] or recent[0]["average_reps"] or 0
            previous_metric = recent[1]["average_weight_kg"] or recent[1]["average_reps"] or 0
            trend_delta = round(latest_metric - previous_metric, 2)
            trend = "up" if trend_delta > 0 else "down" if trend_delta < 0 else "stable"
        elif len(recent) == 1:
            trend = "new_baseline"

        # Data sufficiency based on historical session count (not just calibration state).
        data_sufficiency = (
            "high" if len(recent) >= 3 else
            "medium" if len(recent) == 2 else
            "low"
        )
        # Bezpieczeństwo: utrzymujące się wysokie RPE w ostatnich sesjach
        # wymusza maintain nawet gdy pojedyncze ćwiczenie kwalifikuje się do progresji.
        if len(recent) >= 3:
            rpe_values = [x["average_rpe"] for x in recent if x["average_rpe"] is not None]
            if len(rpe_values) >= 3 and sum(rpe_values) / len(rpe_values) >= 8:
                result = dict(result)
                result["decision"] = "maintain"
                result["action"] = "maintain"
                rc = list(result.get("reason_codes", []))
                if "SUSTAINED_HIGH_RPE" not in rc:
                    rc.append("SUSTAINED_HIGH_RPE")
                result["reason_codes"] = rc
                result["reason"] = (
                    f"Utrzymujące się wysokie RPE (ostatnie {len(rpe_values)} sesji) — "
                    f"blokuję progresję, utrzymuję obecne obciążenie."
                )

        preview.append({
            "exercise_key": key,
            "exercise_name": str(planned.get("exercise_name") or "Ćwiczenie"),
            "decision": result["decision"],
            "reason_codes": result.get("reason_codes", []),
            "data_sufficiency": data_sufficiency,
            "trend": trend,
            "trend_delta": trend_delta,
            "current": {
                "sets": int(planned.get("sets") or 0),
                "reps": int(planned.get("reps") or 0),
                "weight_kg": float(planned.get("weight_kg") or 0),
            },
            "proposed": {
                "sets": int(planned.get("sets") or 0),
                "reps": result["next_reps"],
                "weight_kg": result["next_weight_kg"],
            },
            "action": result["action"],
            "reason": result["reason"],
            "recent_sessions": recent,
        })

    return {
        "has_data": True,
        "sessions_analyzed": len(sessions),
        "source_session_ids": source_ids,
        "next_effective_plan": proposed_plan,
        "next_effective_summary": canonical_summary,
        "next_effective_algorithm": ADAPTATION_ALGORITHM,
        "latest_session": {
            "id": latest.id,
            "date": latest.session_date.isoformat(),
            "final_rpe": latest.final_rpe,
        },
        "exercises": preview,
        "plan_mutated": False,
        "message": "Podgląd adaptacji na podstawie maksymalnie 6 ostatnich ukończonych sesji. Plan tygodniowy nie został zmieniony.",
    }


# ── Whole-plan adaptation (B3.30): stałe i funkcje pomocnicze ────────────────

_MIN_SESSIONS_FOR_TREND = 3          # minimalna liczba sesji do wykrycia trendu
_STAGNATION_SESSIONS_THRESHOLD = 3   # sessions_without_progress >= 3 → stagnacja ćwiczenia
_STAGNATION_EXERCISES_PCT = 0.5      # >= 50% ćwiczeń w stagnacji → problem całego planu
_MISSED_SESSIONS_THRESHOLD = 2       # >= 2 opuszczone treningi w oknie → przegląd częstotliwości
_HIGH_RPE_SESSIONS_PCT = 0.5         # >= 50% sesji z RPE >= 9 → obniżenie intensywności
_VOLUME_ADJUST_STEP = 1              # zmiana serii o ±1 przy adaptacji objętości


def _analyze_exercise_stagnation(
    user_id: str,
    session: Session,
    exercise_keys: list[str],
) -> dict[str, dict]:
    """Analizuje stagnację progresji dla listy ćwiczeń na podstawie ExerciseProgressionDB.

    Zwraca dict: exercise_key -> {stagnant, sessions_without_progress, calibrated, deload_count, working_weight_kg, current_reps}.
    """
    if not exercise_keys:
        return {}

    rows: dict[str, ExerciseProgressionDB] = {}
    for row in session.exec(
        select(ExerciseProgressionDB)
        .where(ExerciseProgressionDB.user_id == user_id)
        .where(ExerciseProgressionDB.exercise_key.in_(exercise_keys))
    ).all():
        rows[row.exercise_key] = row

    result: dict[str, dict] = {}
    for key in exercise_keys:
        prog = rows.get(key)
        if not prog:
            result[key] = {
                "stagnant": False,
                "sessions_without_progress": 0,
                "calibrated": False,
                "deload_count": 0,
                "working_weight_kg": 0.0,
                "current_reps": 0,
            }
            continue
        swp = prog.sessions_without_progress or 0
        result[key] = {
            "stagnant": swp >= _STAGNATION_SESSIONS_THRESHOLD,
            "sessions_without_progress": swp,
            "calibrated": bool(prog.calibrated),
            "deload_count": prog.deload_count or 0,
            "working_weight_kg": float(prog.working_weight_kg or 0.0),
            "current_reps": int(prog.current_reps or 0),
        }
    return result


def _detect_missed_sessions(
    completed_sessions: list[TrainingSessionDB],
    training_weekdays: set[int] | None = None,
) -> int:
    """Szacuje liczbę opuszczonych (zaplanowanych) treningów.

    Opuszczony trening to dzień, który harmonogram planował jako treningowy,
    a który nie ma przypisanego ukończonego treningu między dwoma zarejestrowanymi
    sesjami. Same przerwy między sesjami nie są dowodem na opuszczenie — jeśli
    harmonogram nie przewiduje treningu w danym dniu, przerwa nie jest liczona.

    Gdy `training_weekdays` jest None (brak harmonogramu), zwraca 0: sama przerwa
    między sesjami nie jest dowodem na opuszczenie zaplanowanej sesji, ponieważ
    nie wiadomo, które dni były zaplanowane jako treningowe. To zapobiega
    fałszywym decyzjom adaptacyjnym (reduce_frequency) przy braku harmonogramu.
    """
    if len(completed_sessions) < 2:
        return 0

    if training_weekdays is None:
        return 0

    session_dates = sorted([s.session_date for s in completed_sessions])
    completed_set = set(session_dates)
    missed = 0
    for i in range(1, len(session_dates)):
        d1 = session_dates[i - 1]
        d2 = session_dates[i]
        cur = d1 + timedelta(days=1)
        while cur < d2:
            if cur.weekday() in training_weekdays and cur not in completed_set:
                missed += 1
            cur += timedelta(days=1)
    return missed


def _high_rpe_session_pct(completed_sessions: list[TrainingSessionDB]) -> float:
    """Odsetek sesji w oknie z final_rpe >= 9 (wysokie zmęczenie)."""
    if not completed_sessions:
        return 0.0
    high_rpe = sum(1 for s in completed_sessions if s.final_rpe is not None and s.final_rpe >= 9)
    return high_rpe / len(completed_sessions)


def _has_verified_volume_budget(plan: dict) -> bool:
    """Return True when the plan carries an explicit per-muscle volume_budget with ceilings."""
    if not isinstance(plan, dict):
        return False
    planner = plan.get("_planner")
    if not isinstance(planner, dict):
        return False
    budget = planner.get("volume_budget")
    if not isinstance(budget, dict):
        return False
    ceilings = budget.get("ceiling_by_muscle")
    return isinstance(ceilings, dict) and len(ceilings) > 0


def _mesocycle_fatigue_deload_needed(
    user_id: str,
    session: Session,
    stagnation: dict[str, dict],
) -> bool:
    """Detect when 5-6 weeks (12+ sessions over >= 28 days) accumulated without any deload."""
    if any(int(v.get("deload_count") or 0) > 0 for v in stagnation.values()):
        return False
    cutoff = _today_warsaw() - timedelta(days=42)
    recent = list(
        session.exec(
            select(TrainingSessionDB)
            .where(TrainingSessionDB.user_id == user_id)
            .where(TrainingSessionDB.status == "completed")
            .where(TrainingSessionDB.session_date >= cutoff)
            .order_by(TrainingSessionDB.session_date.asc())
        ).all()
    )
    if len(recent) < 12:
        return False
    span_days = (recent[-1].session_date - recent[0].session_date).days
    if span_days < 28:
        return False
    rpes = [float(s.final_rpe) for s in recent[-6:] if s.final_rpe is not None]
    return bool(rpes) and (sum(rpes) / len(rpes)) >= 7.5


def _rotate_stagnant_exercises(
    plan: dict,
    keys_to_rotate: list[str],
    user: UserDB | None,
) -> list[dict[str, str]]:
    """Swap post-deload stalled exercises with safe, same-pattern alternatives from catalog."""
    if not keys_to_rotate or not isinstance(plan, dict):
        return []
    days = plan.get("days")
    if not isinstance(days, list):
        return []

    from app.exercises.data import EXERCISES
    from app.plan.generator_v2 import (
        _build_coaching_prescription,
        _equipment_aliases,
        _exercise_allowed,
        _extract_contraindications,
        _goal_category,
        _goal_reps_string,
        _resolve_strength_level,
    )

    rotate_set = {str(k) for k in keys_to_rotate if k}
    week_used_ids: set[str] = set()
    for day in days:
        if not isinstance(day, dict):
            continue
        workout = day.get("workout")
        if not isinstance(workout, dict):
            continue
        for ex in workout.get("exercises") or []:
            if isinstance(ex, dict) and (ex.get("exercise_id") or ex.get("exercise_key")):
                week_used_ids.add(str(ex.get("exercise_id") or ex.get("exercise_key")))

    user_eq_raw = user.get_list("available_equipment_json") if user is not None else []
    user_eq = _equipment_aliases(user_eq_raw)
    if not user_eq and user is not None and getattr(user, "equipment", None):
        user_eq = _equipment_aliases([str(user.equipment)])
    avoid = user.get_list("avoid_exercises_json") if user is not None else []
    health_parts = [
        str(getattr(user, "health_limitations", "") or ""),
        str(getattr(user, "injuries", "") or ""),
    ] if user is not None else []
    blocked_contra = _extract_contraindications(" ".join(p for p in health_parts if p))
    user_level = _resolve_strength_level(user, None) if user is not None else "beginner"
    allowed_levels = (
        {"beginner"} if user_level == "beginner"
        else {"beginner", "intermediate"} if user_level == "intermediate"
        else {"beginner", "intermediate", "advanced"}
    )
    goal_cat = _goal_category(getattr(user, "goal", None)) if user is not None else "hypertrophy"
    age = getattr(user, "age", None) if user is not None else None
    is_minor = age is not None and int(age) < 18
    locations_by_name = {
        str(loc.get("name") or "").strip(): _equipment_aliases(loc.get("equipment") or [])
        for loc in (user.get_list("training_locations_json") if user is not None else [])
        if isinstance(loc, dict) and loc.get("name")
    }

    rotated: list[dict[str, str]] = []
    for day in days:
        if not isinstance(day, dict):
            continue
        workout = day.get("workout")
        if not isinstance(workout, dict):
            continue
        day_exercises = workout.get("exercises")
        if not isinstance(day_exercises, list):
            continue
        day_loc = str(workout.get("location") or "").strip()
        day_eq = locations_by_name.get(day_loc) or user_eq

        for idx, item in enumerate(day_exercises):
            if not isinstance(item, dict):
                continue
            item_key = _plan_item_key(item)
            if item_key not in rotate_set:
                continue
            cur_ex = _resolve_exercise_obj(item)
            if cur_ex is None:
                continue

            cur_prim = set(cur_ex.primary_muscles or [])
            candidates = [
                cand for cand in EXERCISES.values()
                if cand.id != cur_ex.id
                and cand.movement_pattern == cur_ex.movement_pattern
                and (set(cand.primary_muscles or []) & cur_prim)
                and getattr(cand, "difficulty_level", "beginner") in allowed_levels
                and _exercise_allowed(cand.name_pl, day_eq, avoid, blocked_contra)
            ]
            if not candidates:
                continue
            candidates.sort(
                key=lambda c: (
                    c.id in week_used_ids,
                    c.type != cur_ex.type,
                    c.id,
                )
            )
            best = candidates[0]
            new_reps = _goal_reps_string(goal_cat, best)
            prescription = _build_coaching_prescription(
                goal_cat,
                best,
                user_level,
                is_minor,
                best.type != "isolation",
                new_reps,
            )

            new_item = {
                **item,
                "exercise_id": best.id,
                "exercise_key": best.id,
                "exercise_name": best.name_pl,
                "name": best.name_pl,
                "type": best.type,
                "movement_pattern": best.movement_pattern,
                "primary_muscles": list(best.primary_muscles),
                "secondary_muscles": list(best.secondary_muscles),
                "reps": new_reps,
                "reps_label": str(new_reps),
                "reps_range": prescription["reps_range"],
                "target_rir": prescription["target_rir"],
                "target_rpe": prescription["target_rpe"],
                "rest_seconds": prescription["rest_seconds"],
                "tempo": prescription["tempo"],
                "progression_rule": prescription["progression_rule"],
                "how_to": prescription["how_to"] or best.notes,
                "notes": prescription["how_to"] or best.notes,
                "weight_kg": None,
                "calibration_required": True,
                "weight_instruction": _calibration_instruction(best),
                "rotated_from": cur_ex.id,
            }
            day_exercises[idx] = new_item
            week_used_ids.add(best.id)
            rotated.append({"from": cur_ex.id, "to": best.id, "name": best.name_pl})
    return rotated


def _whole_plan_adaptation_decision(
    per_exercise_decisions: list[dict],
    stagnation: dict[str, dict],
    completed_sessions: list[TrainingSessionDB],
    user_goal: str | None,
    training_weekdays: set[int] | None = None,
    mesocycle_deload_due: bool = False,
    recovery_score: int | None = None,
    chronic_fatigue: bool = False,
    sport_overlap_training: bool = False,
    previous_whole_decision: str | None = None,
) -> dict:
    """Podejmuje decyzję na poziomie całego planu, nie tylko pojedynczych ćwiczeń.

    Zwraca dict: {decision, reason_codes, volume_adjust, intensity_adjust, frequency_note}.
    decision ∈ {"maintain", "progress", "reduce_volume", "increase_volume", "deload", "reduce_frequency", "change_exercises"}
    """
    if not per_exercise_decisions:
        return {
            "decision": "maintain",
            "reason_codes": ["NO_EXERCISE_DATA"],
            "volume_adjust": 0,
            "intensity_adjust": 0.0,
            "frequency_note": "brak danych",
            "rotate_exercises": [],
        }

    total = len(per_exercise_decisions)
    progress_count = sum(1 for d in per_exercise_decisions if d.get("decision") == "progress")
    reduce_count = sum(1 for d in per_exercise_decisions if d.get("decision") == "reduce")
    maintain_count = sum(1 for d in per_exercise_decisions if d.get("decision") == "maintain")
    insufficient_count = sum(1 for d in per_exercise_decisions if d.get("decision") == "insufficient_data")

    # Ćwiczenia w długoterminowej stagnacji
    stagnant_keys = [k for k, v in stagnation.items() if v.get("stagnant")]
    stagnant_count = len(stagnant_keys)
    post_deload_stagnant = [
        k for k in stagnant_keys if int(stagnation.get(k, {}).get("deload_count") or 0) >= 1
    ]

    # Sygnały z sesji
    missed = _detect_missed_sessions(completed_sessions, training_weekdays)
    high_rpe_pct = _high_rpe_session_pct(completed_sessions)

    reason_codes: list[str] = []
    volume_adjust = 0
    intensity_adjust = 0.0
    frequency_note = "brak zmian"

    # 1. Stagnacja utrzymująca się po deloadzie → rotacja wariantów ćwiczeń
    if len(post_deload_stagnant) >= max(1, int(total * _STAGNATION_EXERCISES_PCT)):
        reason_codes.extend(["POST_DELOAD_STAGNATION", "EXERCISE_ROTATION_NEEDED"])
        decision = "change_exercises"
        volume_adjust = 0
        intensity_adjust = 0.0
        frequency_note = "stagnacja utrzymuje się po deloadzie – rotuj warianty ćwiczeń"
    # 2. Długoterminowa stagnacja większości ćwiczeń → deload lub redukcja objętości
    elif stagnant_count >= max(1, int(total * _STAGNATION_EXERCISES_PCT)):
        reason_codes.append("LONG_TERM_STAGNATION")
        if stagnant_count == total:
            decision = "deload"
            volume_adjust = -_VOLUME_ADJUST_STEP
            intensity_adjust = -0.10
            frequency_note = "deload – zmniejsz objętość i intensywność"
        else:
            decision = "reduce_volume"
            volume_adjust = -_VOLUME_ADJUST_STEP
            frequency_note = "zmniejsz objętość dla stagnujących ćwiczeń"
    # 3. Wysokie zmęczenie w wielu sesjach → obniż intensywność (priorytet nad częstotliwością)
    # Wymagaj co najmniej 3 zakończonych sesji, aby nie redukować objętości na podstawie
    # pojedynczego nieprzypadkowego treningu.
    elif high_rpe_pct >= _HIGH_RPE_SESSIONS_PCT and len(completed_sessions) >= 3:
        reason_codes.append("HIGH_RPE_PATTERN")
        decision = "reduce_volume"
        volume_adjust = -_VOLUME_ADJUST_STEP
        intensity_adjust = -0.05
        frequency_note = "wysokie zmęczenie – zmniejsz objętość"
    # 4. Planowy deload po zakończonym bloku treningowym (mezocyklu)
    elif mesocycle_deload_due:
        reason_codes.append("MESOCYCLE_DELOAD_DUE")
        decision = "deload"
        volume_adjust = -_VOLUME_ADJUST_STEP
        intensity_adjust = -0.10
        frequency_note = "planowy deload po zakończonym bloku treningowym"
    # 5. Częste opuszczanie treningów → obniż częstotliwość
    elif missed >= _MISSED_SESSIONS_THRESHOLD:
        reason_codes.append("MISSED_SESSIONS")
        decision = "reduce_frequency"
        volume_adjust = 0
        frequency_note = f"opuszczono ~{missed} treningi – rozważ mniejszą częstotliwość"
    # 6. Większość ćwiczeń progresuje → można zwiększyć objętość
    elif progress_count >= max(1, int(total * 0.6)) and reduce_count == 0:
        reason_codes.append("CONSISTENT_PROGRESS")
        decision = "increase_volume"
        volume_adjust = _VOLUME_ADJUST_STEP
        frequency_note = "stały postęp – można zwiększyć objętość"
    # 7. Większość maintain → bez zmian
    elif maintain_count >= progress_count and maintain_count >= reduce_count:
        decision = "maintain"
        reason_codes.append("STABLE_PROGRESSION")
    else:
        decision = "maintain"
        reason_codes.append("MIXED_SIGNALS")

    # ── Recovery-aware guard: nie zwiększaj objętości przy słabej regeneracji ──
    # Rozróżniaj pojedyncze pogorszenie (niski wynik dzisiaj) od utrzymującego się
    # problemu (chronic_fatigue: 3+ dni z niską gotowością). Pojedynczy słaby dzień
    # blokuje zwiększenie objętości, ale nie wymusza redukcji. Utrzymujące się
    # zmęczenie może wymusić redukcję, gdy plan byłby sonst maintain/increase.
    recovery_blocks_increase = False
    if chronic_fatigue:
        recovery_blocks_increase = True
        reason_codes.append("CHRONIC_FATIGUE")
    elif recovery_score is not None and recovery_score < 55:
        recovery_blocks_increase = True
        reason_codes.append("LOW_RECOVERY_BLOCKS_INCREASE")
    elif sport_overlap_training and recovery_score is not None and recovery_score < 75:
        # Dodatkowy sport w dniach treningowych zwiększa całkowite obciążenie;
        # przy umiarkowanej lub słabszej regeneracji nie zwiększaj objętości.
        recovery_blocks_increase = True
        reason_codes.append("SPORT_LOAD_BLOCKS_INCREASE")

    if recovery_blocks_increase:
        if decision == "increase_volume":
            decision = "maintain"
            volume_adjust = 0
            intensity_adjust = 0.0
            frequency_note = "regeneracja/obciążenie sportowe – blokada zwiększania objętości"
        elif decision == "maintain" and chronic_fatigue:
            decision = "reduce_volume"
            volume_adjust = -_VOLUME_ADJUST_STEP
            intensity_adjust = -0.05
            frequency_note = "utrzymujące się zmęczenie – redukcja objętości"

    # ── Histereza: nie skacz natychmiast z redukcji z powrotem do zwiększenia ──
    # Pojedynczy słabszy tydzień (reduce_volume/deload) nie powinien być natychmiast
    # odwrócony przez increase_volume – wymagaj dłuższej obserwacji postępu.
    if previous_whole_decision in {"reduce_volume", "deload"} and decision == "increase_volume":
        decision = "maintain"
        volume_adjust = 0
        intensity_adjust = 0.0
        if "ADAPTATION_HYSTERESIS" not in reason_codes:
            reason_codes.append("ADAPTATION_HYSTERESIS")
        frequency_note = "wymagana dłuższa obserwacja po redukcji objętości przed kolejnym zwiększeniem"

    # ─── H-ADAPT-WHOLE: decyzja na poziomie całego planu ───
    _event(
        "whole_plan_adaptation",
        decision=decision,
        inputs={
            "per_exercise_decisions_count": len(per_exercise_decisions),
            "stagnant_count": len([k for k, v in stagnation.items() if v.get("stagnant")]),
            "missed_sessions": missed,
            "high_rpe_pct": round(high_rpe_pct, 2),
            "mesocycle_deload_due": mesocycle_deload_due,
        },
        outputs={
            "decision": decision,
            "reason_codes": reason_codes,
            "volume_adjust": volume_adjust,
            "intensity_adjust": intensity_adjust,
            "frequency_note": frequency_note,
            "stagnant_exercises": stagnant_keys,
            "rotate_exercises": post_deload_stagnant,
        },
        missing_data=(
            ["NO_EXERCISE_DATA"] if not per_exercise_decisions else []
        ),
    )

    return {
        "decision": decision,
        "reason_codes": reason_codes,
        "volume_adjust": volume_adjust,
        "intensity_adjust": intensity_adjust,
        "frequency_note": frequency_note,
        "stagnant_exercises": stagnant_keys,
        "rotate_exercises": post_deload_stagnant,
        "missed_sessions": missed,
        "high_rpe_pct": round(high_rpe_pct, 2),
    }


def _apply_volume_adjustment(
    plan: dict,
    volume_adjust: int,
    stagnant_keys: list[str],
    per_exercise_decisions: list[dict],
) -> tuple[dict, list[str]]:
    """Zmienia liczbę serii w ćwiczeniach planu według decyzji objętościowej.

    Zwraca (zmieniony_plan, lista_zmienionych_ćwiczeń).
    Zmiany są ograniczone: serie nie spadają poniżej 1 ani nie rosną powyżej 5,
    a przy dodatnim volume_adjust z volume_budget respektują twardy sufit per partia.
    """
    if volume_adjust == 0:
        return plan, []

    changed: list[str] = []
    days = plan.get("days") if isinstance(plan, dict) else None
    if not isinstance(days, list):
        return plan, []

    stagnant_set = set(stagnant_keys or [])
    volume_budget = (
        plan.get("_planner", {}).get("volume_budget")
        if isinstance(plan.get("_planner"), dict)
        else None
    )
    ceilings = (
        volume_budget.get("ceiling_by_muscle")
        if isinstance(volume_budget, dict)
        else None
    )
    enforce_budget = volume_adjust > 0 and isinstance(ceilings, dict) and bool(ceilings)

    direct_sets: dict[str, float] = {}
    secondary_sets: dict[str, float] = {}
    if enforce_budget:
        from app.plan.generator_v2 import (
            SECONDARY_MUSCLE_COEFF,
            _MUSCLE_TO_VOLUME_SUBGROUP,
            _volume_subgroup,
        )

        for entry in days:
            if not isinstance(entry, dict):
                continue
            workout = entry.get("workout")
            if not isinstance(workout, dict):
                continue
            for item in workout.get("exercises") or []:
                if not isinstance(item, dict):
                    continue
                ex_obj = _resolve_exercise_obj(item)
                if ex_obj is None:
                    continue
                s = max(1, int(item.get("sets") or 3))
                sg = _volume_subgroup(ex_obj.primary_muscles)
                if sg:
                    direct_sets[sg] = direct_sets.get(sg, 0.0) + s
                for sm in ex_obj.secondary_muscles or []:
                    sm_key = _MUSCLE_TO_VOLUME_SUBGROUP.get(sm)
                    if sm_key:
                        secondary_sets[sm_key] = secondary_sets.get(sm_key, 0.0) + s * SECONDARY_MUSCLE_COEFF

    for entry in days:
        if not isinstance(entry, dict):
            continue
        workout = entry.get("workout")
        if not isinstance(workout, dict):
            continue
        exercises = workout.get("exercises")
        if not isinstance(exercises, list):
            continue

        for item in exercises:
            if not isinstance(item, dict):
                continue
            key = str(item.get("exercise_key") or item.get("id") or item.get("item_id") or "")
            if not key:
                continue

            # Nie zwiększaj objętości dla ćwiczeń w stagnacji – raczej zmniejsz
            is_stagnant = key in stagnant_set
            current_sets = max(1, int(item.get("sets") or 3))

            if volume_adjust > 0 and not is_stagnant:
                if enforce_budget:
                    ex_obj = _resolve_exercise_obj(item)
                    if ex_obj is None:
                        continue
                    sg = _volume_subgroup(ex_obj.primary_muscles)
                    if sg and sg in ceilings:
                        cur_eff = direct_sets.get(sg, 0.0) + secondary_sets.get(sg, 0.0)
                        if cur_eff + volume_adjust > float(ceilings[sg]):
                            continue
                    new_sets = min(5, current_sets + volume_adjust)
                    delta = new_sets - current_sets
                    if delta > 0:
                        if sg:
                            direct_sets[sg] = direct_sets.get(sg, 0.0) + delta
                        for sm in ex_obj.secondary_muscles or []:
                            sm_key = _MUSCLE_TO_VOLUME_SUBGROUP.get(sm)
                            if sm_key:
                                secondary_sets[sm_key] = secondary_sets.get(sm_key, 0.0) + delta * SECONDARY_MUSCLE_COEFF
                else:
                    new_sets = min(5, current_sets + volume_adjust)
            elif volume_adjust < 0:
                new_sets = max(1, current_sets + volume_adjust)  # volume_adjust ujemny
            else:
                continue

            if new_sets != current_sets:
                item["sets"] = new_sets
                changed.append(key)

    if enforce_budget and isinstance(volume_budget, dict):
        volume_budget["direct_sets"] = {k: int(v) for k, v in direct_sets.items()}
        volume_budget["secondary_volume"] = {k: round(v, 2) for k, v in secondary_sets.items()}

    return plan, changed


def _unified_exercise_decision(
    planned: dict[str, Any],
    completed_sets: list,
    prog: "ExerciseProgressionDB | None",
    user: "UserDB",
    *,
    final_rpe: int | None = None,
) -> dict[str, Any]:
    """
    Single coherent per-exercise decision policy.

    Uses ``decide_next_step`` from ``app.plan.progression_engine`` as the core
    double-progression engine. Handles calibration (first meaningful session),
    bodyweight / unilateral / explosive exercise types, and data-sufficiency
    reporting. Pure function: no DB writes, no plan mutation.

    Returns dict with:
      decision: "progress" | "maintain" | "reduce" | "insufficient_data"
      action:   "calibrate" | "progress_load" | "progress_reps" | "maintain" |
                "reduce_load" | "reduce_reps" | "insufficient_data"
      next_weight_kg, next_reps, reason, reason_codes, calibrated,
      calibration_required
    """
    key = str(planned.get("exercise_key") or planned.get("exercise_id") or "")
    name = str(planned.get("exercise_name") or planned.get("name") or key)

    ex_obj = _resolve_exercise_obj(planned)
    equipment = list(ex_obj.equipment or []) if ex_obj else []
    movement = getattr(ex_obj, "movement_pattern", "") or "" if ex_obj else ""
    eq_set = {str(e).lower().strip() for e in equipment}
    is_weight_free = movement == "core" or (bool(eq_set) and eq_set <= _WEIGHT_FREE_EQUIPMENT)

    sets_for_key = [s for s in (completed_sets or []) if getattr(s, "completed", False)]

    # ── Brak danych — nie zgadujemy, nie kalibrujemy na pustych danych ──
    if not sets_for_key:
        return {
            "decision": "insufficient_data",
            "action": "insufficient_data",
            "next_weight_kg": float(planned.get("weight_kg") or 0),
            "next_reps": int(planned.get("reps") or 0),
            "reason": "Brak zakończonych serii dla tego ćwiczenia — brak danych do progresji.",
            "reason_codes": ["NO_COMPLETED_SETS"],
            "calibrated": bool(prog and prog.calibrated),
            "calibration_required": not (prog and prog.calibrated),
            "exercise_key": key,
            "exercise_name": name,
        }

    if not _has_meaningful_performance(sets_for_key, ex_obj, equipment):
        return {
            "decision": "insufficient_data",
            "action": "insufficient_data",
            "next_weight_kg": float(planned.get("weight_kg") or 0),
            "next_reps": int(planned.get("reps") or 0),
            "reason": "Niewystarczające dane wydajnościowe do kalibracji lub progresji.",
            "reason_codes": ["INSUFFICIENT_PERFORMANCE_DATA"],
            "calibrated": bool(prog and prog.calibrated),
            "calibration_required": not (prog and prog.calibrated),
            "exercise_key": key,
            "exercise_name": name,
        }

    # Statystyki z wykonanych serii
    weights = [float(s.actual_weight_kg or 0) for s in sets_for_key]
    reps_list = [int(s.actual_reps or 0) for s in sets_for_key]
    rpes = [float(s.actual_rpe) for s in sets_for_key if s.actual_rpe is not None]
    avg_weight = round(sum(weights) / len(weights), 2) if weights else 0.0
    avg_reps = round(sum(reps_list) / len(reps_list)) if reps_list else 0
    avg_rpe = round(sum(rpes) / len(rpes), 1) if rpes else None

    # ── Pierwsza sensowna sesja: kalibracja na rzeczywistym wykonaniu ──
    # Nigdy nie szacujemy siły z masy ciała, płci ani wzorca ruchowego.
    # Pierwszeństwo mają rzeczywiste wyniki; brak pojemności sprzętu → brak wagi.
    if prog is None or not prog.calibrated:
        calibrated_weight = 0.0 if is_weight_free else round(avg_weight, 2)
        if (
            not is_weight_free
            and any("hant" in str(e).lower() or "dumbbell" in str(e).lower() for e in equipment)
            and getattr(user, "dumbbell_max_kg_per_dumbbell", None) is not None
        ):
            calibrated_weight = min(calibrated_weight, float(user.dumbbell_max_kg_per_dumbbell))

        # Brak jakiegokolwiek rekordu progresji (np. preview przed ukończeniem
        # sesji): przewiduj kolejny krok przez decide_next_step, aby podgląd
        # pokazał użytkownikowi co go czeka po zapisaniu sesji.
        if prog is None:
            from app.plan.progression_engine import decide_next_step

            planned_sets = int(planned.get("sets") or len(sets_for_key))
            completion_pct = (len(sets_for_key) / planned_sets * 100) if planned_sets else 0

            engine = decide_next_step(
                current_weight=calibrated_weight if calibrated_weight > 0 else float(planned.get("weight_kg") or 0),
                current_reps=max(1, avg_reps),
                reps_min=6,
                reps_max=12,
                average_rpe=avg_rpe,
                completion_pct=completion_pct,
                equipment=equipment,
                sessions_without_progress=0,
                target_rir=_target_rir_for_user(user) or 2,
                goal=getattr(user, "goal", None),
                exercise_key=key,
                reps_at_current_weight=0,
                dumbbell_max_kg_per_dumbbell=getattr(user, "dumbbell_max_kg_per_dumbbell", None),
                dumbbell_increment_kg=getattr(user, "dumbbell_increment_kg", None),
            )
            action = engine["action"]
            if action in ("progress_load", "progress_reps"):
                session_decision = "progress"
            elif action in ("reduce_load", "reduce_reps"):
                session_decision = "reduce"
            else:
                session_decision = "maintain"
            return {
                "decision": session_decision,
                "action": action,
                "next_weight_kg": float(engine["next_weight"]),
                "next_reps": int(engine["next_reps"]),
                "reason": engine["reason"],
                "reason_codes": [engine.get("action", ""), "PREVIEW_PREDICTION"],
                "calibrated": True,
                "calibration_required": False,
                "exercise_key": key,
                "exercise_name": name,
            }

        # Rekord istnieje ale niezs kalibrowany (pierwsze _update_exercise_progressions):
        # tylko kalibrujemy z rzeczywistego wykonania, bez progresji obciążenia.
        return {
            "decision": "progress",
            "action": "calibrate",
            "next_weight_kg": calibrated_weight,
            "next_reps": max(1, avg_reps),
            "reason": "Pierwsza sesja kalibracyjna — obciążenie i powtórzenia ustalone na podstawie rzeczywistego wykonania.",
            "reason_codes": ["CALIBRATED_FROM_FIRST_SESSION"],
            "calibrated": True,
            "calibration_required": False,
            "exercise_key": key,
            "exercise_name": name,
        }
    from app.plan.progression_engine import decide_next_step

    planned_sets = int(planned.get("sets") or len(sets_for_key))
    completion_pct = (len(sets_for_key) / planned_sets * 100) if planned_sets else 0

    min_reps_in_sets = min(reps_list) if reps_list else 0
    effective_reps_for_load = (
        min_reps_in_sets
        if avg_reps >= prog.target_reps_max and min_reps_in_sets < prog.target_reps_max
        else avg_reps
    )

    engine = decide_next_step(
        current_weight=max(avg_weight, float(prog.working_weight_kg or 0)),
        current_reps=effective_reps_for_load if effective_reps_for_load > 0 else int(prog.current_reps or 0),
        reps_min=int(prog.target_reps_min or 8),
        reps_max=int(prog.target_reps_max or 12),
        average_rpe=avg_rpe,
        completion_pct=completion_pct,
        equipment=equipment,
        sessions_without_progress=int(prog.sessions_without_progress or 0),
        target_rir=int(prog.target_rir or 2),
        goal=getattr(user, "goal", None),
        exercise_key=key,
        reps_at_current_weight=int(prog.reps_at_current_weight or 0),
        dumbbell_max_kg_per_dumbbell=getattr(user, "dumbbell_max_kg_per_dumbbell", None),
        dumbbell_increment_kg=getattr(user, "dumbbell_increment_kg", None),
    )

    action = engine["action"]
    if action in ("progress_load", "progress_reps"):
        session_decision = "progress"
    elif action in ("reduce_load", "reduce_reps"):
        session_decision = "reduce"
    else:
        session_decision = "maintain"

    # Zmęczenie na poziomie sesji blokuje progresję obciążenia (bezpieczeństwo).
    if (
        final_rpe is not None
        and final_rpe >= 9
        and action == "progress_load"
    ):
        action = "maintain"
        session_decision = "maintain"
        engine["next_weight"] = float(prog.working_weight_kg or 0)
        engine["next_reps"] = int(prog.current_reps or 0)
        engine["reason"] = (
            f"Sesja o wysokim zmęczeniu (RPE {final_rpe}) — blokuję podwyższenie obciążenia, "
            f"utrzymuję {prog.working_weight_kg} kg"
        )

    reason_codes = [engine.get("action", "")]
    if engine.get("reason"):
        reason_codes.append(engine["reason"][:40].replace(" ", "_").upper())

    return {
        "decision": session_decision,
        "action": action,
        "next_weight_kg": float(engine["next_weight"]),
        "next_reps": int(engine["next_reps"]),
        "reason": engine["reason"],
        "reason_codes": reason_codes,
        "calibrated": True,
        "calibration_required": False,
        "exercise_key": key,
        "exercise_name": name,
    }


def _build_adaptive_plan(user_id: str, session: Session) -> tuple[dict, list[str], dict]:
    """Build the canonical Stage 8D next-effective plan proposal.

    Preview and apply MUST consume this same builder so the user never sees a
    proposal different from the one that will be persisted.
    """
    sessions = list(
        session.exec(
            select(TrainingSessionDB)
            .where(TrainingSessionDB.user_id == user_id)
            .where(TrainingSessionDB.status == "completed")
            .order_by(TrainingSessionDB.session_date.desc(), TrainingSessionDB.completed_at.desc())
            .limit(6)
        ).all()
    )
    if not sessions:
        return {}, [], {"progress": 0, "maintain": 0, "reduce": 0, "insufficient_data": 0}

    latest = sessions[0]
    source_ids = [item.id for item in sessions]
    user_row = session.exec(select(UserDB).where(UserDB.id == user_id)).first()
    plan = _load_base_plan(user=user_row)
    if not plan:
        plan = latest.planned_snapshot()
    latest_snapshot = latest.planned_snapshot()
    exercises = [item for item in latest_snapshot.get("exercises", []) if isinstance(item, dict)]
    if not exercises:
        return plan, source_ids, {"progress": 0, "maintain": 0, "reduce": 0, "insufficient_data": 0}

    latest_sets = list(
        session.exec(
            select(TrainingSetResultDB)
            .where(TrainingSetResultDB.session_id == latest.id)
            .where(TrainingSetResultDB.user_id == user_id)
            .where(TrainingSetResultDB.completed == True)
        ).all()
    )
    by_key: dict[str, list[TrainingSetResultDB]] = {}
    for item in latest_sets:
        by_key.setdefault(item.exercise_key, []).append(item)

    prog_rows: dict[str, ExerciseProgressionDB] = {
        row.exercise_key: row
        for row in session.exec(
            select(ExerciseProgressionDB)
            .where(ExerciseProgressionDB.user_id == user_id)
        ).all()
    }

    next_exercises = []
    per_exercise_decisions = []
    summary = {"progress": 0, "maintain": 0, "reduce": 0, "insufficient_data": 0}
    for planned in exercises:
        key = str(planned.get("exercise_key") or "")
        prog = prog_rows.get(key)
        result = _unified_exercise_decision(
            planned,
            by_key.get(key, []),
            prog,
            user_row,
            final_rpe=latest.final_rpe,
        )
        # --- Zastosuj wartości decyzyjne do kolejnego elementu planu ---
        planned_sets = max(0, int(planned.get("sets") or 3))
        next_item = {
            "exercise_key": key,
            "exercise_name": planned.get("exercise_name") or "Ćwiczenie",
            "sets": planned_sets,
            "reps": result["next_reps"],
            "weight_kg": result["next_weight_kg"],
            "calibration_required": result.get("calibration_required", False),
            "action": result["action"],
            "decision": result["decision"],
            "reason": result["reason"],
            "reason_codes": result.get("reason_codes", []),
            "data_sufficiency": result.get("data_sufficiency", "low"),
        }
        if result.get("calibration_required"):
            next_item["weight_instruction"] = _calibration_instruction(
                _resolve_exercise_obj(planned)
            )
        next_exercises.append(next_item)
        per_exercise_decisions.append({
            "decision": result["decision"],
            "reason_codes": result.get("reason_codes", []),
            "action": result["action"],
        })
        summary[result["decision"]] = summary.get(result["decision"], 0) + 1

    # ── Whole-plan adaptation (B3.30): analiza trendów wielosesyjnych ───────
    # Decyzje całego planu (deload, reduce_volume) mają pierwszeństwo przed
    # sprzeczną progresją pojedynczego ćwiczenia.
    exercise_keys = [str(e.get("exercise_key") or "") for e in exercises if e.get("exercise_key")]
    stagnation = _analyze_exercise_stagnation(user_id, session, exercise_keys)

    user_goal = getattr(user_row, "goal", None) if user_row else None
    training_weekdays = _planned_training_weekdays(plan)
    mesocycle_due = _mesocycle_fatigue_deload_needed(user_id, session, stagnation)

    # Sygnały regeneracyjne i obciążenia sportowego dla decyzji całego planu.
    # readiness_score jest w skali 0-100 (z recovery_for_date / evaluate_recovery).
    recovery = recovery_for_date(session, user_id, _today_warsaw())
    readiness_score = recovery.get("readiness_score")
    chronic_fatigue = bool(recovery.get("chronic_fatigue_detected"))

    sport_days_raw = list(getattr(user_row, "get_list", lambda _: [])("sport_training_days_json") or []) if user_row else []
    _day_name_to_idx = {v: k for k, v in _DAY_FULL.items()}
    sport_idx = {_day_name_to_idx[d] for d in sport_days_raw if d in _day_name_to_idx}
    sport_overlap_training = bool(sport_idx & (training_weekdays or set()))

    # Poprzednia decyzja całego planu (z najnowszej rewizji adaptacji) — używana
    # do histerezy, aby nie wahać się między redukcją a zwiększeniem objętości.
    previous_whole_decision = None
    try:
        latest_rev = session.exec(
            select(AdaptivePlanRevisionDB)
            .where(AdaptivePlanRevisionDB.user_id == user_id)
            .order_by(AdaptivePlanRevisionDB.version.desc(), AdaptivePlanRevisionDB.created_at.desc())
        ).first()
        if latest_rev is not None:
            rev_plan = json.loads(latest_rev.applied_plan_json or "{}")
            rev_meta = rev_plan.get("_evolve_adaptation") if isinstance(rev_plan, dict) else None
            if isinstance(rev_meta, dict):
                previous_whole_decision = (rev_meta.get("whole_plan_decision") or {}).get("decision")
    except Exception:
        previous_whole_decision = None

    whole_plan = _whole_plan_adaptation_decision(
        per_exercise_decisions,
        stagnation,
        sessions,
        user_goal,
        training_weekdays,
        mesocycle_deload_due=mesocycle_due,
        recovery_score=readiness_score,
        chronic_fatigue=chronic_fatigue,
        sport_overlap_training=sport_overlap_training,
        previous_whole_decision=previous_whole_decision,
    )

    # Nadpisz progresję pojedynczych ćwiczeń gdy whole-plan każe redukcję.
    wp_decision = whole_plan.get("decision", "maintain")
    if wp_decision in ("deload", "reduce_volume"):
        for item in next_exercises:
            if item.get("decision") == "progress":
                item["decision"] = "maintain"
                item["action"] = "maintain"
                item["next_weight_kg"] = item.get("weight_kg")
                item["next_reps"] = item.get("reps")
                item["reason"] = (
                    f"{whole_plan.get('frequency_note', 'decyzja całego planu')} — "
                    f"blokuję progresję {item['exercise_key']} na rzecz {wp_decision}."
                )
                item["reason_codes"] = [f"{wp_decision.upper()}_OVERRIDES_PROGRESS"]
                summary["progress"] -= 1
                summary["maintain"] += 1

    adapted = json.loads(json.dumps(plan, ensure_ascii=False))
    target_day = latest.session_date
    replaced = False
    by_key_next = {
        str(item.get("exercise_key") or item.get("id") or item.get("item_id") or ""): item
        for item in next_exercises
        if isinstance(item, dict)
    }
    days = adapted.get("days") if isinstance(adapted, dict) else None
    if isinstance(days, list):
        for entry in days:
            if not isinstance(entry, dict):
                continue
            workout = entry.get("workout")
            if not isinstance(workout, dict):
                continue
            existing = workout.get("exercises") or []
            is_target_day = _day_matches(entry.get("day"), target_day)
            updated = []
            for item in existing:
                if not isinstance(item, dict):
                    updated.append(item)
                    continue
                key = _plan_item_key(item)
                replacement = by_key_next.get(key)
                if is_target_day and replacement:
                    merged = {
                        **item,
                        "sets": replacement["sets"],
                        "reps": replacement["reps"],
                        "weight_kg": replacement["weight_kg"],
                    }
                    if replacement.get("calibration_required") is False:
                        merged["calibration_required"] = False
                        merged.pop("weight_instruction", None)
                    updated.append(merged)
                    replaced = True
                elif not is_target_day:
                    # Propaguj skalibrowany ciężar i powtórzenia z ExerciseProgressionDB na pozostałe dni tygodnia.
                    prog = prog_rows.get(key)
                    ex_obj = _resolve_exercise_obj(item)
                    if prog is not None and prog.calibrated and ex_obj is not None:
                        merged = dict(item)
                        eq_set = {str(e).lower().strip() for e in (ex_obj.equipment or [])}
                        is_wf = (getattr(ex_obj, "movement_pattern", "") or "") == "core" or (bool(eq_set) and eq_set <= _WEIGHT_FREE_EQUIPMENT)
                        if is_wf:
                            merged["weight_kg"] = 0.0
                        elif prog.working_weight_kg > 0:
                            merged["weight_kg"] = prog.working_weight_kg
                        if prog.current_reps > 0:
                            merged["reps"] = prog.current_reps
                            merged["reps_label"] = str(prog.current_reps)
                        merged["calibration_required"] = False
                        merged.pop("weight_instruction", None)
                        updated.append(merged)
                    elif replacement and ex_obj is not None:
                        updated.append({
                            **item,
                            "reps": replacement["reps"],
                            "weight_kg": replacement["weight_kg"],
                        })
                    else:
                        updated.append(item)
                else:
                    updated.append(item)
            workout["exercises"] = updated
    if not replaced and not isinstance(days, list):
        adapted = latest.planned_snapshot()
    adapted["exercises"] = next_exercises

    # Rotacja wariantów dla ćwiczeń w stagnacji utrzymującej się po deloadzie
    rotate_keys = whole_plan.get("rotate_exercises") or []
    if rotate_keys:
        rotated = _rotate_stagnant_exercises(adapted, rotate_keys, user_row)
        if rotated:
            whole_plan["rotated_exercises"] = rotated
            if "EXERCISE_ROTATION_APPLIED" not in whole_plan["reason_codes"]:
                whole_plan["reason_codes"].append("EXERCISE_ROTATION_APPLIED")

    # Zastosuj zmianę objętości na poziomie całego planu.
    # Jeśli plan nie ma zweryfikowanego volume_budget (legacy plan bez _planner.volume_budget),
    # wstrzymaj increase_volume (B3.24).
    if whole_plan["volume_adjust"] > 0 and not _has_verified_volume_budget(adapted):
        whole_plan["volume_adjust"] = 0
        whole_plan["decision"] = "maintain"
        if "BUDGET_HEADROOM_UNVERIFIED" not in whole_plan["reason_codes"]:
            whole_plan["reason_codes"].append("BUDGET_HEADROOM_UNVERIFIED")
        whole_plan["frequency_note"] = (
            "zwiększenie objętości wstrzymane – brak weryfikowalnego "
            "tygodniowego budżetu (B3.24)"
        )

    if whole_plan["volume_adjust"] != 0:
        adapted, volume_changed = _apply_volume_adjustment(
            adapted, whole_plan["volume_adjust"], whole_plan.get("stagnant_exercises", []), per_exercise_decisions
        )
        if volume_changed:
            whole_plan["volume_changed_exercises"] = volume_changed
        elif whole_plan["volume_adjust"] > 0:
            whole_plan["volume_adjust"] = 0
            whole_plan["decision"] = "maintain"
            if "VOLUME_CEILING_REACHED" not in whole_plan["reason_codes"]:
                whole_plan["reason_codes"].append("VOLUME_CEILING_REACHED")
            whole_plan["frequency_note"] = "osiągnięto sufit objętości – utrzymuj obecną objętość"

    # --- Korekta intensywności (RIR/RPE) na podstawie decyzji całego planu ---
    # Przy redukcji objętości/intensywności (deload, reduce_volume, niska regeneracja)
    # podnieś docelowy RIR (obniż intensywność) dla ćwiczeń złożonych.
    intensity_adjust = float(whole_plan.get("intensity_adjust") or 0.0)
    if intensity_adjust < 0:
        days_adapt = adapted.get("days") if isinstance(adapted, dict) else None
        if isinstance(days_adapt, list):
            for entry in days_adapt:
                if not isinstance(entry, dict):
                    continue
                workout = entry.get("workout")
                if not isinstance(workout, dict):
                    continue
                for item in workout.get("exercises") or []:
                    if not isinstance(item, dict):
                        continue
                    ex_obj = _resolve_exercise_obj(item)
                    if ex_obj is None or ex_obj.type == "isolation":
                        continue
                    current_rir = str(item.get("target_rir") or "1-2")
                    # Mapuj RIR na wyższą wartość (większy zapas = niższa intensywność).
                    _rir_map = {
                        "1-2": "2-3", "1": "2", "2-3": "3", "2": "2-3",
                        "8.0-8.5": "7.5-8.0", "7.5-8.0": "7.0-7.5",
                        "8.5-9.0": "8.0-8.5", "7.0-8.0": "7.0-7.5",
                    }
                    new_rir = _rir_map.get(current_rir)
                    new_rpe = None
                    if new_rir:
                        item["target_rir"] = new_rir
                    # Dostosuj RPE w parach z RIR.
                    current_rpe = str(item.get("target_rpe") or "")
                    if current_rpe in _rir_map:
                        item["target_rpe"] = _rir_map[current_rpe]
                    if new_rir or new_rpe:
                        item["intensity_reduced"] = True
                        item["reason_codes"] = list(item.get("reason_codes") or []) + ["LOW_RECOVERY_INTENSITY"]

    adapted["_evolve_adaptation"] = {
        "base_plan_fingerprint": _plan_fingerprint(plan),
        "source_session_ids": source_ids,
        "source_day": target_day.isoformat(),
        "summary": summary,
        "algorithm": ADAPTATION_ALGORITHM,
        "whole_plan_decision": whole_plan,
    }
    # ─── H-ADAPT-END: wynik końcowy adaptacji ───
    _event(
        "adaptation_complete",
        outputs={
            "adapted_plan_fingerprint": _plan_fingerprint(adapted),
            "source_session_ids": source_ids,
            "source_day": target_day.isoformat(),
            "summary": summary,
            "algorithm": ADAPTATION_ALGORITHM,
            "whole_plan_decision": whole_plan,
        },
    )
    return adapted, source_ids, summary


@router.get("/adaptive/next-effective-preview")
def preview_next_effective_plan(
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Return the exact deterministic plan proposal that Apply would persist."""
    proposed, source_ids, summary = _build_adaptive_plan(user.id, session)
    current = _latest_adaptive_revision(user.id, session)
    current_version = current.version if current else 0
    if not proposed:
        return {
            "has_data": False,
            "plan_mutated": False,
            "current_version": current_version,
            "proposed_version": current_version,
            "source_session_ids": [],
            "summary": summary,
            "plan": None,
        }
    unchanged = bool(
        current
        and json.dumps(json.loads(current.applied_plan_json or "{}"), sort_keys=True)
        == json.dumps(proposed, sort_keys=True)
    )
    return {
        "has_data": True,
        "plan_mutated": False,
        "unchanged": unchanged,
        "current_version": current_version,
        "proposed_version": current_version if unchanged else current_version + 1,
        "source_session_ids": source_ids,
        "summary": summary,
        "algorithm": ADAPTATION_ALGORITHM,
        "plan": proposed,
    }


@router.get("/adaptive/history")
def get_adaptive_history(
    limit: int = 20,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Return the authenticated user's immutable adaptive revision audit trail."""
    limit = max(1, min(limit, 100))
    rows = list(
        session.exec(
            select(AdaptivePlanRevisionDB)
            .where(AdaptivePlanRevisionDB.user_id == user.id)
            .order_by(AdaptivePlanRevisionDB.version.desc(), AdaptivePlanRevisionDB.created_at.desc())
            .limit(limit)
        ).all()
    )
    return {
        "limit": limit,
        "count": len(rows),
        "revisions": [
            {
                "id": row.id,
                "version": row.version,
                "source_session_ids": row.source_session_ids(),
                "decision_summary": row.decision_summary(),
                "algorithm": json.loads(row.applied_plan_json or "{}").get("_evolve_adaptation", {}).get("algorithm", ADAPTATION_ALGORITHM),
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ],
    }


@router.get("/adaptive/plan-current")
def get_adaptive_plan_current(
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    latest = _latest_adaptive_revision(user.id, session)
    if not latest:
        return {"has_adapted_plan": False, "version": 0, "plan": None}
    return {
        "has_adapted_plan": True,
        "version": latest.version,
        "plan": json.loads(latest.applied_plan_json or "{}"),
        "source_session_ids": latest.source_session_ids(),
        "created_at": latest.created_at.isoformat(),
    }


@router.post("/adaptive/apply")
def apply_adaptive_plan(
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Apply one deterministic adaptation with a revision/audit record."""
    # ─── Diagnostyka: otocz adaptację kontekstem trace ───
    import uuid as _uuid

    _run_id = str(_uuid.uuid4())
    _trace_id = str(_uuid.uuid4())
    _diag_ctx = _DiagCtx(
        run_id=_run_id,
        user_id=user.id,
        trace_id=_trace_id,
        git_sha=None,
    )
    with _diag_capture(_diag_ctx):
        proposed, source_ids, summary = _build_adaptive_plan(user.id, session)

    if not proposed:
        raise HTTPException(status_code=422, detail="Brak ukończonego treningu z planem do adaptacji")

    # Zbierz zdarzenia i zapisz AdaptationTrace
    _events = [e for e in (_diag_ctx.events or [])]
    _adapt_trace = build_adaptation_trace(
        trace_id=_trace_id,
        user_id=user.id,
        run_id=_run_id,
        git_sha=None,
        algorithm=ADAPTATION_ALGORITHM,
    )
    _adapt_trace.status = TraceStatus("applied")
    _adapt_trace.source_session_ids = list(source_ids)
    _adapt_trace.summary = dict(summary)
    _adapt_trace.decisions = _events

    try:
        _diag_save_trace(
            session,
            user_id=user.id,
            trace_id=_trace_id,
            trace_type="adaptation",
            trace_dict=_adapt_trace,
            run_id=_run_id,
        )
    except Exception:
        pass

    current = session.exec(
        select(AdaptivePlanRevisionDB)
        .where(AdaptivePlanRevisionDB.user_id == user.id)
        .order_by(AdaptivePlanRevisionDB.version.desc(), AdaptivePlanRevisionDB.created_at.desc())
    ).first()
    previous = json.loads(current.applied_plan_json) if current else {}
    version = (current.version + 1) if current else 1

    if current and json.dumps(previous, sort_keys=True) == json.dumps(proposed, sort_keys=True):
        return {
            "status": "unchanged",
            "version": current.version,
            "plan": previous,
            "source_session_ids": current.source_session_ids(),
            "decision_summary": json.loads(current.decision_summary_json or "{}"),
            "message": "Nowa adaptacja nie różni się od ostatniej zapisanej wersji.",
        }

    revision = AdaptivePlanRevisionDB(
        user_id=user.id,
        source_session_ids_json=json.dumps(source_ids),
        previous_plan_json=json.dumps(previous, ensure_ascii=False),
        applied_plan_json=json.dumps(proposed, ensure_ascii=False),
        decision_summary_json=json.dumps(summary),
        version=version,
    )
    session.add(revision)
    try:
        session.commit()
        session.refresh(revision)
    except IntegrityError:
        session.rollback()
        latest = _latest_adaptive_revision(user.id, session)
        if latest and latest.version >= version:
            latest_plan = json.loads(latest.applied_plan_json or "{}")
            if json.dumps(latest_plan, sort_keys=True) == json.dumps(proposed, sort_keys=True):
                return {
                    "status": "unchanged",
                    "version": latest.version,
                    "plan": latest_plan,
                    "source_session_ids": latest.source_session_ids(),
                    "message": "Równoległa adaptacja utworzyła już tę samą wersję planu.",
                }
        raise HTTPException(status_code=409, detail="Konflikt zapisu adaptacji planu")
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail="Nie udało się zapisać adaptacji planu") from exc

    return {
        "status": "applied",
        "version": revision.version,
        "plan": proposed,
        "source_session_ids": source_ids,
        "decision_summary": summary,
        "created_at": revision.created_at.isoformat(),
        "message": "Adaptacja została zapisana jako nowa wersja. Poprzednia wersja pozostaje w audycie.",
    }


@router.get("/adaptive/plan-preview")
def get_adaptive_plan_preview(
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Return a deterministic 2-week microcycle preview without persisting it."""
    sessions = list(
        session.exec(
            select(TrainingSessionDB)
            .where(TrainingSessionDB.user_id == user.id)
            .where(TrainingSessionDB.status == "completed")
            .order_by(TrainingSessionDB.session_date.desc(), TrainingSessionDB.completed_at.desc())
            .limit(6)
        ).all()
    )
    if not sessions:
        return {
            "has_data": False,
            "weeks": [],
            "source_session_ids": [],
            "plan_mutated": False,
        }

    latest = sessions[0]
    latest_exercises = [
        item for item in latest.planned_snapshot().get("exercises", [])
        if isinstance(item, dict)
    ]
    session_by_id = {item.id: item for item in sessions}
    latest_sets = list(
        session.exec(
            select(TrainingSetResultDB)
            .where(TrainingSetResultDB.session_id == latest.id)
            .where(TrainingSetResultDB.user_id == user.id)
            .where(TrainingSetResultDB.completed == True)
        ).all()
    )
    by_key: dict[str, list[TrainingSetResultDB]] = {}
    for item in latest_sets:
        by_key.setdefault(item.exercise_key, []).append(item)

    week_exercises = []
    # Progresja per ćwiczenie — jedna spójna polityka decyzyjna.
    prog_rows: dict[str, ExerciseProgressionDB] = {
        row.exercise_key: row
        for row in session.exec(
            select(ExerciseProgressionDB)
            .where(ExerciseProgressionDB.user_id == user.id)
        ).all()
    }
    for planned in latest_exercises:
        key = str(planned.get("exercise_key") or "")
        prog = prog_rows.get(key)
        result = _unified_exercise_decision(
            planned,
            by_key.get(key, []),
            prog,
            user,
            final_rpe=latest.final_rpe,
        )
        week_exercises.append({
            "exercise_key": key,
            "exercise_name": str(planned.get("exercise_name") or "Ćwiczenie"),
            "week_1": {
                "sets": int(planned.get("sets") or 0),
                "reps": result["next_reps"],
                "weight_kg": result["next_weight_kg"],
            },
            "week_2": {
                "sets": int(planned.get("sets") or 0),
                "reps": result["next_reps"],
                "weight_kg": result["next_weight_kg"],
            },
            "decision": result["decision"],
            "reason_codes": result.get("reason_codes", []),
            "action": result["action"],
            "reason": result["reason"],
        })

    return {
        "has_data": True,
        "source_session_ids": list(session_by_id),
        "source_latest_session": latest.id,
        "weeks": [
            {"week": 1, "source": "latest_completed_session", "exercises": week_exercises},
            {"week": 2, "source": "conservative_repeat_of_week_1", "exercises": week_exercises},
        ],
        "plan_mutated": False,
        "message": "To jest 2-tygodniowy preview. Żaden zapisany plan nie został zmieniony.",
    }


@router.get("/today-ui", response_class=HTMLResponse)
def training_today_ui():
    """Focused Mój Dzień training view backed by the effective plan resolver."""
    return HTMLResponse("""<!doctype html>
<html lang="pl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>EVOLVE · Mój dzień</title>
<style>:root{color-scheme:dark;--bg:#090b12;--panel:#121722;--line:#252c3b;--text:#f4f6fb;--muted:#9aa4b5;--accent:#8b5cf6;--good:#34d399}*{box-sizing:border-box}body{margin:0;background:radial-gradient(circle at 15% 0%,#21183a,#090b12 48%);font:15px system-ui;color:var(--text)}main{max-width:900px;margin:auto;padding:34px 18px 60px}.top{display:flex;justify-content:space-between;align-items:center;gap:15px}.top h1{margin:0;font-size:32px}.back,.btn{color:#fff;text-decoration:none;border:1px solid var(--line);background:#171d29;padding:10px 13px;border-radius:10px;font-weight:700}.hero{margin-top:18px;padding:22px;border:1px solid var(--line);background:rgba(18,23,34,.94);border-radius:18px}.eyebrow{color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.08em}.status{margin-top:8px;font-size:22px;font-weight:800}.muted{color:var(--muted)}.badge{display:inline-block;margin-top:12px;padding:6px 10px;border-radius:999px;background:#2d2148;color:#c4b5fd;font-weight:750;font-size:12px}.grid{display:grid;gap:12px;margin-top:14px}.exercise{padding:17px;background:rgba(18,23,34,.94);border:1px solid var(--line);border-radius:15px}.name{font-size:18px;font-weight:800}.target{margin-top:6px;color:var(--muted)}.empty{text-align:center;padding:35px}.actions{display:flex;gap:10px;flex-wrap:wrap;margin-top:18px}.primary{background:var(--accent);border-color:transparent}.reason{margin-top:12px;padding:11px 13px;border-radius:11px;background:#0d111a;color:var(--muted);font-size:13px}@media(max-width:600px){.top{align-items:flex-start;flex-direction:column}}
</style></head><body><main><div class="top"><h1>Mój dzień</h1><a class="back" href="/app#my-day">← Panel</a></div><div id="app" class="hero">Ładowanie dzisiejszego planu…</div></main>
<script>const token=localStorage.getItem('fitai_token');const esc=s=>String(s??'').replace(/[&<>"']/g,m=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));async function load(){if(!token){app.innerHTML='<div class="empty"><b>Zaloguj się w EVOLVE</b><p class="muted">Po zalogowaniu zobaczysz swój aktualny trening.</p></div>';return}try{const r=await fetch('/app/training/today',{headers:{Authorization:'Bearer '+token}}),d=await r.json();if(!r.ok){app.innerHTML='<div class="empty">'+esc(d.detail||'Nie udało się pobrać planu.')+'</div>';return}const p=d.plan||{};const label=p.source==='adaptive'?'Plan v'+p.version+' · dostosowany na podstawie ostatnich treningów':'Bazowy plan tygodniowy';app.innerHTML='<div class="eyebrow">'+esc(d.day_label)+' · '+esc(d.date)+'</div><div class="status">'+(d.has_workout?'Dzisiejszy trening jest gotowy':'Dzień bez zaplanowanego treningu')+'</div><span class="badge">'+esc(label)+'</span>'+(d.has_workout?'<div class="grid">'+d.exercises.map(e=>'<div class="exercise"><div class="name">'+esc(e.exercise_name)+'</div><div class="target">'+e.sets+' × '+e.reps+(e.weight_kg?' · '+e.weight_kg+' kg':'')+(e.rpe?' · RPE '+e.rpe:'')+'</div>'+(e.weight_instruction?'<div class="meta" style="color:var(--warn);font-size:11px;margin-top:4px">'+esc(e.weight_instruction)+'</div>':'')+(e.effort==='submaximal'?'<div class="meta" style="color:var(--warn);font-size:11px;margin-top:4px">Submaksymalny wysiłek · zostaw zapas (RIR), nie trenuj do upadku</div>':'')+'</div>').join('')+'</div>':'<p class="muted">Na dziś nie ma ćwiczeń w aktywnym planie.</p>')+(p.source==='adaptive'?'<div class="reason">Dzisiejszy plan został pobrany z zastosowanej wersji adaptacyjnej. Źródłowe sesje: '+esc((p.source_session_ids||[]).join(', '))+'</div>':'<div class="reason">Nie zastosowano jeszcze adaptacji. Po ukończeniu treningu możesz przejść do Postępów i zapisać kolejną wersję planu.</div>')+'<div class="actions">'+(d.has_workout?'<a class="btn primary" href="/app/training/session-ui">▶ Rozpocznij trening</a>':'')+'<a class="btn" href="/app/training/dashboard">📈 Postępy</a><a class="btn" href="/">Wróć do aplikacji</a></div>'}catch(e){app.innerHTML='<div class="empty">Nie udało się połączyć z serwerem.</div>'}}load();</script></body></html>""")


@router.get("/session-ui", response_class=HTMLResponse)
def training_session_ui():
    """Responsive execution UI for START -> EXECUTE -> SAVE SET -> COMPLETE."""
    return HTMLResponse("""<!doctype html>
<html lang="pl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>EVOLVE · Trening</title>
<style>
:root{color-scheme:dark;--bg:#090b12;--panel:#121722;--panel2:#171d29;--line:#293142;--text:#f4f6fb;--muted:#9aa4b5;--accent:#8b5cf6;--good:#34d399;--warn:#fbbf24;--danger:#fb7185}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(circle at 20% 0%,#1b1530 0,#090b12 48%);font:15px Inter,system-ui,sans-serif;color:var(--text)}
.wrap{max-width:980px;margin:auto;padding:24px 16px 70px}.top{display:flex;justify-content:space-between;gap:12px;align-items:center}.top h1{margin:0;font-size:28px}.back,.btn{color:#fff;text-decoration:none;border:1px solid var(--line);background:var(--panel2);padding:9px 12px;border-radius:10px;font-weight:700;cursor:pointer}
.status{color:var(--muted);margin:10px 0 16px}.error{color:var(--danger)}.success{color:var(--good)}
.progress-card{background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:16px;margin-bottom:14px}.progress-row{display:flex;justify-content:space-between;gap:12px;font-weight:700}.bar{height:8px;background:#252c3a;border-radius:99px;overflow:hidden;margin-top:10px}.bar i{display:block;height:100%;background:var(--accent);width:0;transition:width .2s}
.exercise{background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:18px;margin:12px 0}.exercise.active{border-color:#6545a8}.head{display:flex;justify-content:space-between;gap:12px;align-items:start}.title{font-size:19px;font-weight:800}.target{color:var(--muted);margin-top:5px}.tag{font-size:12px;padding:6px 9px;border-radius:99px;background:#222a38;color:var(--muted);white-space:nowrap}.sets{display:grid;gap:9px;margin-top:16px}.set{display:grid;grid-template-columns:58px 1fr 1fr 100px 82px;gap:8px;align-items:center;background:#0e131d;border:1px solid var(--line);border-radius:12px;padding:9px}.set.saved{border-color:#245c49}.set b{font-size:12px;color:var(--muted)}.set input,.set textarea{width:100%;padding:9px;background:#090d15;border:1px solid var(--line);color:var(--text);border-radius:8px}.set textarea{resize:vertical;min-height:38px}.save{border:0;background:var(--accent);color:#fff;padding:9px 10px;border-radius:8px;font-weight:800;cursor:pointer}.save.done{background:#173d30}.save:disabled{opacity:.55;cursor:wait}.complete{width:100%;margin-top:16px;background:var(--good);color:#07130e;border:0;padding:13px;border-radius:11px;font-weight:900;cursor:pointer}.complete:disabled{opacity:.5}.hidden{display:none}.empty{text-align:center;padding:28px;color:var(--muted)}.meta{font-size:12px;color:var(--muted);margin-top:7px}
.set.incomplete{border-color:#765b20}.set-options{grid-column:1/-1;display:flex;align-items:flex-start;gap:12px;flex-wrap:wrap}.set-options textarea{flex:1 1 260px;min-width:0}.incomplete-toggle{display:flex;align-items:center;gap:6px;min-height:38px;color:var(--warn);font-size:12px;white-space:nowrap}.incomplete-toggle input{width:auto;accent-color:var(--warn)}.save.incomplete{background:#4b3915;color:#ffe4a3}
@media(max-width:700px){.wrap{padding:18px 11px 55px}.top{align-items:flex-start}.top h1{font-size:23px}.set{grid-template-columns:48px 1fr 1fr}.set input:nth-of-type(3),.set textarea{grid-column:1/-1}.set .save{grid-column:1/-1}.head{align-items:flex-start}}
</style></head><body><main class="wrap">
<div class="top"><h1>Trening</h1><a class="back" href="/app#my-day">← Mój dzień</a></div>
<div id="status" class="status">Ładowanie sesji…</div>
<div id="progress" class="progress-card"></div>
<div id="workout"></div>
<button id="complete" class="complete" disabled>Zakończ trening</button>
</main>
<script>
const token=localStorage.getItem('fitai_token');
const headers=token?{'Authorization':'Bearer '+token,'Content-Type':'application/json'}:{};
const statusEl=document.getElementById('status'),progressEl=document.getElementById('progress'),workoutEl=document.getElementById('workout'),completeEl=document.getElementById('complete');
workoutEl.addEventListener('click',e=>{const b=e.target.closest('button.save');if(b&&!b.disabled)logSet(b.dataset.key,Number(b.dataset.set),b)});
let current=null, saving=false, restTimer=null, restSeconds=0, activeExerciseIndex=0, ghosts={};
async function loadGhostWeights(){
 const exs=current?.planned?.exercises||[];
 for(const ex of exs){
  if(!ex.exercise_key||ghosts[ex.exercise_key])continue;
  try{
   const r=await api('/app/progress/evidence/'+encodeURIComponent(ex.exercise_key));
   if(r.ok){
    const d=await r.json();
    const obs=d.observations||[];
    if(obs.length>0){
     ghosts[ex.exercise_key]=obs[0];
    }
   }
  }catch(e){}
 }
}
function stopRest(){if(restTimer){clearInterval(restTimer);restTimer=null}document.getElementById('rest')?.remove()}
function startRest(seconds=90){
 stopRest(); const el=document.createElement('div');el.id='rest';el.className='progress-card';
 el.innerHTML='<div class="progress-row"><span>Odpoczynek</span><strong id="restValue"></strong></div><button id="skipRest" class="btn">Pomiń</button>';
 progressEl.after(el);restSeconds=seconds;
 const tick=()=>{const m=String(Math.floor(restSeconds/60)).padStart(2,'0'),s=String(restSeconds%60).padStart(2,'0');document.getElementById('restValue').textContent=m+':'+s;if(restSeconds<=0){stopRest();setStatus('Odpoczynek zakończony.','success')}restSeconds--};
 document.getElementById('skipRest').onclick=()=>{stopRest();setStatus('Odpoczynek pominięty.','success')};tick();restTimer=setInterval(tick,1000)
}
function focusNext(){
 const exs=current?.planned?.exercises||[];
 activeExerciseIndex=exs.findIndex(ex=>(current.sets||[]).filter(s=>s.exercise_key===ex.exercise_key&&s.completed).length<Number(ex.sets||0));
 document.querySelectorAll('.exercise').forEach((el,i)=>el.classList.toggle('active',i===activeExerciseIndex));
 if(activeExerciseIndex>=0)document.querySelectorAll('.exercise')[activeExerciseIndex]?.scrollIntoView({behavior:'smooth',block:'start'});
}
const esc=s=>String(s??'').replace(/[&<>"']/g,m=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
function setStatus(t,type=''){statusEl.textContent=t;statusEl.className='status '+type}
async function api(url,opts={}){return fetch(url,{...opts,headers:{...headers,...(opts.headers||{})},cache:'no-store'})}
function completedCount(){return (current?.sets||[]).filter(x=>x.completed).length}
function plannedCount(){return (current?.planned?.exercises||[]).reduce((n,x)=>n+Math.max(0,Number(x.sets||0)),0)}
function renderProgress(){
 const done=completedCount(), incomplete=(current?.sets||[]).filter(x=>!x.completed).length, total=plannedCount(), pct=total?Math.round(done/total*100):0;
 progressEl.innerHTML='<div class="progress-row"><span>Wykonanie</span><span>'+done+' / '+total+' serii · '+pct+'%'+(incomplete?' · '+incomplete+' nieukończone':'')+'</span></div><div class="bar"><i style="width:'+pct+'%"></i></div><div class="meta">'+(current?.status==='active'?'Sesja jest zapisana na serwerze. Możesz odświeżyć stronę i wznowić.':'Sesja ukończona.')+'</div>';
 completeEl.disabled=current?.status!=='active'||done===0||saving;
}
function render(){
 if(!current)return;
 setStatus(current.status==='completed'?'Trening ukończony.':current.execution_blocked?'Recovery blokuje kolejne serie. Możesz bezpiecznie zakończyć i zapisać dotychczasowy trening.':'Aktywna sesja · zapisuj serię po jej wykonaniu.',current.status==='completed'?'success':current.execution_blocked?'error':'');
 const exercises=current.planned?.exercises||[];
 workoutEl.innerHTML=exercises.length?exercises.map((ex,ei)=>{
  const logged=(current.sets||[]).filter(s=>s.exercise_key===ex.exercise_key);
  const done=logged.filter(s=>s.completed).length;
  const ghost=ghosts[ex.exercise_key];
  const ghostInfo=ghost?'<div class="meta" style="color:var(--accent);font-size:11px;margin-top:4px;">👻 Poprzednio: śr. '+ghost.average_weight_kg+' kg × '+ghost.average_reps+' powt. ('+ghost.completed_sets+' serii)</div>':''+(ex.effort==='submaximal'?'<div class="meta" style="color:var(--warn);font-size:11px;margin-top:4px">Submaksymalny wysiłek · zostaw zapas (RIR), nie trenuj do upadku</div>':'');
   const incomplete=logged.filter(s=>!s.completed).length;
   return '<section class="exercise '+(done<Number(ex.sets||0)?'active':'')+'"><div class="head"><div><div class="title">'+(ei+1)+'. '+esc(ex.exercise_name)+'</div><div class="target">Cel: '+ex.sets+' × '+esc(ex.reps_label||ex.reps)+(ex.weight_kg?' · '+ex.weight_kg+' kg':'')+(ex.rpe?' · RPE '+ex.rpe:'')+'</div>'+(ex.weight_instruction?'<div class="meta" style="color:var(--warn);font-size:11px;margin-top:4px">'+esc(ex.weight_instruction)+'</div>':'')+ghostInfo+'</div><span class="tag">'+done+'/'+ex.sets+' serie'+(incomplete?' · '+incomplete+' nieukończone':'')+'</span></div><div class="sets">'+Array.from({length:Math.max(0,Number(ex.sets||0))},(_,i)=>{
   const n=i+1,old=logged.find(s=>s.set_number===n),safe=encodeURIComponent(ex.exercise_key);
   const defaultWeight=(old?.actual_weight_kg??ex.weight_kg??ghost?.average_weight_kg??0);
   const defaultReps=(old?.actual_reps??ex.reps??ghost?.average_reps??0);
    return '<div class="set '+(old?.completed?'saved':old?'incomplete':'')+'"><b>Seria '+n+'</b>'+
    '<input id="r-'+safe+'-'+n+'" type="number" min="0" max="1000" value="'+defaultReps+'" aria-label="Powtórzenia" '+(current.execution_blocked?'disabled':'')+'>'+
    '<input id="w-'+safe+'-'+n+'" type="number" min="0" max="10000" step="0.5" value="'+defaultWeight+'" aria-label="Ciężar kg" '+(current.execution_blocked?'disabled':'')+'>'+
    '<input id="p-'+safe+'-'+n+'" type="number" min="1" max="10" value="'+(old?.actual_rpe??'')+'" placeholder="RPE" aria-label="RPE" '+(current.execution_blocked?'disabled':'')+'>'+
     '<button class="save '+(old?.completed?'done':old?'incomplete':'')+'" '+(current.execution_blocked?'disabled':'')+' data-key="'+esc(ex.exercise_key)+'" data-set="'+n+'">'+(old?(old.completed?'Edytuj / zapisz':'Zapisz nieukończoną serię'):'Zapisz serię')+'</button>'+
     '<div class="set-options"><label class="incomplete-toggle"><input id="i-'+safe+'-'+n+'" type="checkbox" '+(old&&!old.completed?'checked':'')+' '+(current.execution_blocked?'disabled':'')+'> Nieukończona</label><textarea id="n-'+safe+'-'+n+'" maxlength="1000" placeholder="Notatka">'+esc(old?.note||'')+'</textarea></div></div>';
  }).join('')+'</div></section>'
 }).join(''):'<div class="progress-card empty">Brak ćwiczeń w snapshotcie tej sesji.</div>';
 renderProgress();
 if(current.status==='active')focusNext(); else renderSummary();
}
function renderSummary(){
 const sets=(current.sets||[]).filter(s=>s.completed);
 const volume=sets.reduce((n,s)=>n+Number(s.actual_weight_kg||0)*Number(s.actual_reps||0),0);
 const rpes=sets.filter(s=>s.actual_rpe!=null);
 const avg=rpes.length?(rpes.reduce((n,s)=>n+Number(s.actual_rpe),0)/rpes.length).toFixed(1):'—';
 workoutEl.innerHTML='<div class="progress-card"><h2>Podsumowanie treningu</h2><p><b>'+sets.length+'</b> wykonanych serii z '+plannedCount()+' · <b>'+Math.round(sets.length/Math.max(plannedCount(),1)*100)+'%</b> planu</p><p>Wolumen: <b>'+Math.round(volume*10)/10+' kg</b> · Śr. RPE serii: <b>'+avg+'</b></p><p class="meta">Końcowe RPE: '+(current.final_rpe??'—')+' · '+(current.session_date||'')+'</p><a class="btn" href="/app#progress">Przejdź do Postępów →</a></div>';
 completeEl.classList.add('hidden');stopRest();focusNext();
}
async function logSet(key,n,button){
 if(!current||current.status!=='active'||saving)return;
 const safe=encodeURIComponent(key);
 const reps=Number(document.getElementById('r-'+safe+'-'+n).value||0);
 const weight=Number(document.getElementById('w-'+safe+'-'+n).value||0);
 const raw=document.getElementById('p-'+safe+'-'+n).value;
  const rpe=raw?Number(raw):null, note=document.getElementById('n-'+safe+'-'+n).value||'', completed=!document.getElementById('i-'+safe+'-'+n).checked;
 saving=true;button.disabled=true;setStatus('Zapisywanie serii…');
 try{
  const r=await api('/app/training/sessions/'+encodeURIComponent(current.id)+'/sets',{method:'POST',body:JSON.stringify({exercise_key:key,set_number:n,actual_reps:reps,actual_weight_kg:weight,actual_rpe:rpe,completed,note})});
  const d=await r.json();
  if(!r.ok)throw new Error(d.detail||'Nie udało się zapisać serii.');
  const idx=current.sets.findIndex(x=>x.exercise_key===key&&x.set_number===n);
  if(idx>=0)current.sets[idx]=d.set;else current.sets.push(d.set);
  setStatus(completed?'Seria '+n+' zapisana.':'Seria '+n+' zapisana jako nieukończona.',completed?'success':'');render();startRest(90);focusNext();
 }catch(e){setStatus(e.message,'error')}finally{saving=false;renderProgress()}
}
completeEl.onclick=async()=>{
 if(!current||current.status!=='active'||completedCount()===0)return;
 const raw=prompt('Końcowe RPE treningu (1–10):');
 if(raw===null)return;
 const finalRpe=Number(raw);
 if(!Number.isInteger(finalRpe)||finalRpe<1||finalRpe>10){setStatus('Końcowe RPE musi być liczbą 1–10.','error');return}
 saving=true;renderProgress();setStatus('Kończenie treningu…');
 try{
  const r=await api('/app/training/sessions/'+encodeURIComponent(current.id)+'/complete',{method:'POST',body:JSON.stringify({final_rpe:finalRpe})});
  const d=await r.json();if(!r.ok)throw new Error(d.detail||'Nie udało się zakończyć treningu.');
  current=d.session;render();setStatus('Trening zapisany. Dane są już dostępne w Postępach.','success');
  completeEl.textContent='Przejdź do Postępów →';completeEl.onclick=()=>location.href='/app#progress';completeEl.disabled=false;
 }catch(e){setStatus(e.message,'error');saving=false;renderProgress()}
}
async function startOrResume(){
 if(!token){setStatus('Zaloguj się w EVOLVE, aby rozpocząć trening.','error');workoutEl.innerHTML='<div class="progress-card empty">Brak aktywnej sesji użytkownika.</div>';return}
 try{
  const r=await api('/app/training/sessions/start',{method:'POST'}),d=await r.json();
  if(!r.ok)throw new Error(d.detail||'Nie udało się rozpocząć treningu.');
  current=d.session;setStatus(d.status==='resumed'?'Wznowiono aktywną sesję.':'Rozpoczęto nową sesję.','success');
  render();
  loadGhostWeights().then(()=>render());
 }catch(e){setStatus(e.message,'error');workoutEl.innerHTML='<div class="progress-card empty">Nie udało się załadować treningu. Wróć do Mój dzień i spróbuj ponownie.</div>'}
}
startOrResume();
</script></body></html>""")


@router.get("/dashboard", response_class=HTMLResponse)
def training_dashboard():
    """Premium progress dashboard with trend cards and recent session history."""
    return HTMLResponse("""<!doctype html>
<html lang="pl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>EVOLVE · Postępy treningowe</title>
<style>
:root{color-scheme:dark;--bg:#090b12;--panel:#121722;--line:#242b3a;--text:#f4f6fb;--muted:#9aa4b5;--accent:#8b5cf6;--good:#34d399;--warn:#fbbf24;--bad:#fb7185}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(circle at 20% 0%,#1b1530 0,#090b12 45%);font:15px Inter,system-ui,sans-serif;color:var(--text)}
.wrap{max-width:1160px;margin:auto;padding:34px 20px 60px}.top{display:flex;justify-content:space-between;gap:20px;align-items:end;margin-bottom:24px}
h1{margin:0;font-size:32px}.sub{color:var(--muted);margin-top:7px}.back{color:#fff;text-decoration:none;border:1px solid var(--line);padding:10px 14px;border-radius:10px}
.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-bottom:18px}.card{background:rgba(18,23,34,.92);border:1px solid var(--line);border-radius:16px;padding:18px;box-shadow:0 12px 30px #0004}.label{color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.08em}.value{font-size:24px;font-weight:750;margin-top:8px}
.list{display:grid;gap:10px}.row{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:15px;align-items:center;border-top:1px solid var(--line);padding:13px 0}.row:first-child{border-top:0}.name{font-weight:700}.meta{color:var(--muted);font-size:13px;margin-top:4px}.pill{padding:6px 9px;border-radius:999px;font-size:12px;font-weight:700}.progress{background:#123d2d;color:var(--good)}.maintain{background:#3b3010;color:var(--warn)}.reduce{background:#3b1717;color:var(--bad)}.insufficient_data{background:#252b36;color:var(--muted)}
.trend{font-weight:700;font-size:12px}.up{color:var(--good)}.down{color:var(--bad)}.stable,.new_baseline{color:var(--muted)}.bar{height:6px;background:#202633;border-radius:99px;overflow:hidden;margin-top:9px}.bar>i{display:block;height:100%;background:var(--accent);border-radius:99px}.section{margin-top:18px}.history{width:100%;border-collapse:collapse}.history th,.history td{text-align:left;padding:11px 8px;border-bottom:1px solid var(--line);font-size:13px}.history th{color:var(--muted);font-weight:600}.cta{display:flex;gap:10px;margin-top:16px;flex-wrap:wrap}.btn{border:1px solid var(--line);background:#171d29;color:#fff;text-decoration:none;padding:9px 12px;border-radius:10px;font-weight:650}
.notice{margin-bottom:18px;color:var(--muted)}@media(max-width:900px){.grid{grid-template-columns:repeat(2,1fr)}}@media(max-width:620px){.grid{grid-template-columns:1fr}.top{align-items:start;flex-direction:column}.history{font-size:12px}}
</style></head>
<body><main class="wrap">
<div class="top"><div><h1>Postępy treningowe</h1><div class="sub">Historia wykonania · trendy · bezpieczna adaptacja kolejnego kroku</div></div><a class="back" href="/">← Wróć do EVOLVE</a></div>
<div id="status" class="notice">Ładowanie danych…</div>
<section class="grid" id="summary"></section>
<section class="card"><div class="label">Adaptacja ćwiczeń</div><div id="recommendations" class="list"></div></section>
<section class="card section"><div class="label">Ostatnie sesje</div><div id="history"></div></section>
<div class="cta"><button class="btn" id="apply" type="button">Zastosuj adaptację jako nową wersję planu</button><a class="btn" href="/app/training/adaptive/plan-preview">Podgląd planu 2-tygodniowego (API)</a><a class="btn" href="/">Wróć do aplikacji</a></div><div id="applyStatus" class="notice"></div>
</main>
<script>
const token=localStorage.getItem('fitai_token');
const statusEl=document.getElementById('status');
const headers=token?{Authorization:'Bearer '+token}:{};
const esc=s=>String(s??'').replace(/[&<>"']/g,m=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
const decisionLabel=d=>({progress:'progres',maintain:'utrzymaj',reduce:'zmniejsz',insufficient_data:'brak danych'}[d]||d);
const trendLabel=d=>({up:'↗ trend wzrostowy',down:'↘ trend spadkowy',stable:'→ stabilnie',new_baseline:'nowa baza',insufficient_data:'za mało danych'}[d]||d);
async function load(){
 if(!token){statusEl.textContent='Zaloguj się w głównym EVOLVE, aby zobaczyć swoje dane.';return}
 try{
  const [p,a,h]=await Promise.all([
   fetch('/app/training/progress?limit=12',{headers}),
   fetch('/app/training/adaptive/preview',{headers}),
   fetch('/app/training/sessions/history?limit=8',{headers})
  ]);
  if([p,a,h].some(r=>r.status===401||r.status===403)){statusEl.textContent='Sesja logowania wygasła. Wróć do EVOLVE i zaloguj się ponownie.';return}
  const prog=await p.json(), d=await a.json(), hist=await h.json();
  if(!prog.period_sessions){statusEl.textContent='Brak ukończonych treningów. Ukończ pierwszy trening, aby uruchomić historię i analizę.';return}
  statusEl.textContent=d.message+' Dane podsumowania pochodzą z ukończonych serii.';
  const progress=d.exercises.filter(e=>e.decision==='progress').length;
  const reduce=d.exercises.filter(e=>e.decision==='reduce').length;
  summary.innerHTML='<div class="card"><div class="label">Sesje</div><div class="value">'+prog.period_sessions+'</div></div>'+
   '<div class="card"><div class="label">Serie</div><div class="value">'+prog.total_completed_sets+'</div></div>'+
   '<div class="card"><div class="label">Wolumen</div><div class="value">'+prog.total_volume_kg+' kg</div></div>'+
   '<div class="card"><div class="label">Śr. wykonania</div><div class="value">'+prog.average_session_completion_pct+'%</div></div>';
  recommendations.innerHTML=d.exercises.map(e=>{
   const p=e.proposed||{},c=e.current||{},s=e.recent_sessions||[];
   const completion=s.length?Math.min(100,s[0].completed_sets*20):0;
   return '<div class="row"><div><div class="name">'+esc(e.exercise_name)+' <span class="trend '+esc(e.trend)+'">'+esc(trendLabel(e.trend))+'</span></div>'+
    '<div class="meta">Teraz: '+c.sets+'×'+c.reps+(c.weight_kg?' · '+c.weight_kg+' kg':'')+' → '+p.sets+'×'+p.reps+(p.weight_kg?' · '+p.weight_kg+' kg':'')+
    ' · dane: '+esc(e.data_sufficiency)+'</div><div class="bar"><i style="width:'+completion+'%"></i></div></div>'+
    '<span class="pill '+esc(e.decision)+'">'+esc(decisionLabel(e.decision))+'</span></div>'
  }).join('')||'<div class="notice">Brak ćwiczeń w ostatnim treningu.</div>';
  history.innerHTML='<table class="history"><thead><tr><th>Data</th><th>RPE</th><th>Serie</th><th>Ukończenie</th><th>Ćwiczenia</th></tr></thead><tbody>'+
   (hist.sessions||[]).map(x=>'<tr><td>'+esc(x.session_date)+'</td><td>'+(x.final_rpe??'—')+'</td><td>'+x.completed_sets+'/'+x.planned_sets+'</td><td>'+x.completion_pct+'%</td><td>'+esc((x.exercises||[]).join(', '))+'</td></tr>').join('')+
   '</tbody></table>';
 }catch(e){statusEl.textContent='Nie udało się pobrać danych treningowych.'}
}
document.getElementById('apply').onclick=async()=>{
 if(!token){applyStatus.textContent='Zaloguj się ponownie.';return}
 if(!confirm('Zastosować obecną adaptację jako nową wersję planu? Poprzednia wersja zostanie zachowana w historii.'))return;
 applyStatus.textContent='Zapisywanie nowej wersji planu…';
 try{
  const r=await fetch('/app/training/adaptive/apply',{method:'POST',headers:{...headers,'Content-Type':'application/json'}});
  const d=await r.json();
  if(!r.ok){applyStatus.textContent=d.detail||'Nie udało się zapisać adaptacji.';return}
  applyStatus.textContent=d.status==='unchanged'?'Plan już zawiera tę samą adaptację.':'Zapisano wersję planu v'+d.version+'. Poprzednia wersja została zachowana w historii.';
 }catch(e){applyStatus.textContent='Nie udało się zapisać adaptacji.'}
};
load();
</script></body></html>""")

@router.get("/progression/{exercise_key}")
def get_exercise_progression(
    exercise_key: str,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Return the current progression state for one exercise."""
    row = session.exec(
        select(ExerciseProgressionDB)
        .where(ExerciseProgressionDB.user_id == user.id)
        .where(ExerciseProgressionDB.exercise_key == exercise_key)
    ).first()
    if not row:
        return {"has_state": False, "exercise_key": exercise_key}
    return {
        "has_state": True,
        "exercise_key": exercise_key,
        "exercise_name": row.exercise_name,
        "working_weight_kg": row.working_weight_kg,
        "current_reps": row.current_reps,
        "target_reps_min": row.target_reps_min,
        "target_reps_max": row.target_reps_max,
        "calibrated": row.calibrated,
        "last_session_date": row.last_session_date.isoformat() if row.last_session_date else None,
        "sessions_without_progress": row.sessions_without_progress,
    }


@router.get("/progression")
def list_exercise_progressions(
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Return all exercise progression states for the current user."""
    rows = list(session.exec(
        select(ExerciseProgressionDB)
        .where(ExerciseProgressionDB.user_id == user.id)
        .order_by(ExerciseProgressionDB.updated_at.desc())
    ).all())
    return {
        "count": len(rows),
        "progressions": [
            {
                "exercise_key": row.exercise_key,
                "exercise_name": row.exercise_name,
                "working_weight_kg": row.working_weight_kg,
                "current_reps": row.current_reps,
                "target_reps_min": row.target_reps_min,
                "target_reps_max": row.target_reps_max,
                "calibrated": row.calibrated,
                "last_session_date": row.last_session_date.isoformat() if row.last_session_date else None,
            }
            for row in rows
        ],
    }


_WEIGHT_FREE_EQUIPMENT = frozenset({
    # Sprzęt niezapewniający mierzalnego zewnętrznego obciążenia w kg.
    # Ćwiczenia z wyłącznie tym sprzętem (lub ruchem core) są klasą własną ciała.
    "bodyweight", "pullup_bar", "dip_station", "bands",
    "ab_wheel", "table_or_low_bar", "jump_rope", "box",
})


def _has_meaningful_performance(
    sets_for_key: list,
    ex_obj: Any | None,
    equipment: list[str] | None,
) -> bool:
    """Czy sesja dostarczyła znaczące dane wydajnościowe do kalibracji rekordu."""
    completed_with_reps = [s for s in sets_for_key if int(s.actual_reps or 0) > 0]
    if len(completed_with_reps) >= 2:
        has_valid_reps = True
    elif len(completed_with_reps) == 1:
        # Pojedyncza seria musi dostarczyć reprezentatywnego wysiłku (min. 3 powtórzenia),
        # aby uniknąć kalibracji na przypadkowej, niepełnej serii.
        has_valid_reps = int(completed_with_reps[0].actual_reps or 0) >= 3
    else:
        has_valid_reps = False
    if not has_valid_reps:
        return False
    eq_set = {str(e).lower().strip() for e in (equipment or [])}
    movement = getattr(ex_obj, "movement_pattern", "") or "" if ex_obj else ""
    # Klasa własna ciała: opór pochodzi z masy własnej lub elastycznego sprzętu
    # (dźwignia, poręcze, gumy, koło ab-wheel), a nie z mierzonych kg płytek.
    # Dla takich ćwiczeń ważne powtórzenia wystarczą — nie wymagaj obciążenia kg.
    is_bodyweight = (
        movement == "core"
        or (bool(eq_set) and eq_set <= _WEIGHT_FREE_EQUIPMENT)
    )
    if is_bodyweight:
        return True
    # Ćwiczenia obciążone (hantle, sztanga, maszyny, kable, talerze ...)
    # wymagają znaczącego zewnętrznego obciążenia w kilogramach.
    has_valid_weight = any(float(s.actual_weight_kg or 0) > 0 for s in sets_for_key)
    return has_valid_weight


def _resolve_exercise_obj(ex: dict[str, Any]) -> Any | None:
    """Znajdź definicję ćwiczenia w bazie po exercise_key, exercise_id lub nazwie."""
    from app.exercises.data import get_exercise

    for candidate in (
        ex.get("exercise_key"),
        ex.get("exercise_id"),
        ex.get("id"),
        ex.get("exercise_name"),
        ex.get("name"),
    ):
        if candidate:
            found = get_exercise(str(candidate))
            if found is not None:
                return found
    return None


def _calibration_instruction(ex_obj: Any | None) -> str:
    eq_list = list(getattr(ex_obj, "equipment", None) or []) if ex_obj else []
    is_dumbbell = any("hant" in str(e).lower() or "dumbbell" in str(e).lower() for e in eq_list)
    if is_dumbbell:
        return (
            "Dobierz hantle (ciężar na jeden hantel) tak, aby wykonać zaplanowane "
            "powtórzenia z poprawną techniką i zapasem powtórzeń (RIR), nie trenując do upadku."
        )
    return (
        "Dobierz ciężar roboczy w pierwszej serii tak, aby wykonać zaplanowane "
        "powtórzenia z poprawną techniką i zapasem powtórzeń (RIR), nie trenując do upadku."
    )


def _enrich_plan_with_progressions(
    exercises: list[dict],
    user_id: str,
    db_session: Session,
    user: "UserDB" | None = None,
) -> list[dict]:
    """Podmień weight_kg i reps w ćwiczeniach na wartości z ExerciseProgressionDB lub oznacz kalibrację."""
    if not exercises:
        return exercises

    from app.plan.progression_engine import get_rep_range_for_goal

    keys = [str(ex.get("exercise_key") or ex.get("exercise_id") or "") for ex in exercises]
    rows = {
        row.exercise_key: row
        for row in db_session.exec(
            select(ExerciseProgressionDB)
            .where(ExerciseProgressionDB.user_id == user_id)
            .where(ExerciseProgressionDB.exercise_key.in_(keys))
        ).all()
    }
    # Aktywna rewizja adaptacyjna ma pierwszeństwo wyłącznie dla ćwiczeń, które sama zaadaptowała.
    active_rev = None
    adapted_keys: set[str] = set()
    try:
        active_rev = db_session.exec(
            select(AdaptivePlanRevisionDB)
            .where(AdaptivePlanRevisionDB.user_id == user_id)
            .order_by(AdaptivePlanRevisionDB.version.desc(), AdaptivePlanRevisionDB.created_at.desc())
        ).first()
        if active_rev is not None:
            rev_plan = json.loads(active_rev.applied_plan_json or "{}")
            if isinstance(rev_plan, dict):
                for item in rev_plan.get("exercises", []) or []:
                    if isinstance(item, dict) and item.get("exercise_key"):
                        adapted_keys.add(str(item["exercise_key"]))
                adapt_meta = rev_plan.get("_evolve_adaptation") or {}
                for k in adapt_meta.get("adapted_exercise_keys", []) or []:
                    adapted_keys.add(str(k))
    except Exception:
        active_rev = None
        adapted_keys = set()

    result = []
    for ex in exercises:
        key = str(ex.get("exercise_key") or ex.get("exercise_id") or "")
        prog = rows.get(key)
        ex_copy = dict(ex)
        ex_obj = _resolve_exercise_obj(ex_copy)
        equipment = list(ex_obj.equipment or []) if ex_obj else []
        movement = getattr(ex_obj, "movement_pattern", "") or "" if ex_obj else ""
        eq_set = {str(e).lower().strip() for e in equipment}
        is_weight_free = movement == "core" or (bool(eq_set) and eq_set <= _WEIGHT_FREE_EQUIPMENT)

        current_weight = ex_copy.get("weight_kg")
        valid_v2_weight = (
            current_weight is not None
            and not isinstance(current_weight, bool)
            and isinstance(current_weight, (int, float))
            and float(current_weight) > 0
        )

        # Upewnij się, że brakujące powtórzenia startują od reps_min dla celu użytkownika
        if (not ex_copy.get("reps") or ex_copy.get("reps") == 0) and user is not None:
            ex_type = (ex_obj.type if ex_obj else "compound") or "compound"
            goal = getattr(user, "goal", None)
            rmin, rmax = get_rep_range_for_goal(goal, ex_type)
            ex_copy["reps"] = rmin
            ex_copy["reps_label"] = f"{rmin}-{rmax}"

        if active_rev is not None and valid_v2_weight:
            # Aktywna rewizja adaptacyjna ma pierwszeństwo nad nadpisaniem z ExerciseProgressionDB.
            result.append(ex_copy)
            continue

        if is_weight_free:
            ex_copy["weight_kg"] = 0.0
            ex_copy.pop("calibration_required", None)
            ex_copy.pop("weight_instruction", None)
            if prog is not None and prog.calibrated and prog.current_reps > 0:
                ex_copy["reps"] = prog.current_reps
                ex_copy["reps_label"] = str(prog.current_reps)
            result.append(ex_copy)
            continue

        if prog is not None and prog.calibrated:
            if prog.working_weight_kg > 0:
                ex_copy["weight_kg"] = prog.working_weight_kg
                ex_copy["calibration_required"] = False
                ex_copy.pop("weight_instruction", None)
            elif valid_v2_weight:
                ex_copy["weight_kg"] = float(current_weight)
                ex_copy["calibration_required"] = False
            else:
                ex_copy["weight_kg"] = None
                ex_copy["calibration_required"] = True
                ex_copy["weight_instruction"] = _calibration_instruction(ex_obj)
            if prog.current_reps > 0:
                ex_copy["reps"] = prog.current_reps
                ex_copy["reps_label"] = str(prog.current_reps)
        else:
            # Brak skalibrowanego rekordu progresji: nie pokazuj zgadywanego ciężaru jako zweryfikowanej recepty.
            if valid_v2_weight:
                ex_copy["weight_kg"] = float(current_weight)
            else:
                ex_copy["weight_kg"] = None
            ex_copy["calibration_required"] = True
            ex_copy["weight_instruction"] = _calibration_instruction(ex_obj)

        result.append(ex_copy)
    return result


def _target_rir_for_user(user: "UserDB") -> int | None:
    """Zwróć docelowy RIR na podstawie wieku użytkownika.

    Niepełnoletni (wiek < 18) → 3, pełnoletni → 2.
    Zwraca None gdy wiek brakuje lub jest nieprawidłowy — wywołujący
    nie powinien wtedy nadpisać istniejącej wartości (bezpieczny domyślny
    dla nieznanego wieku to zachowanie poprzednie, nie dorosłe target_rir=2).
    """
    age = getattr(user, "age", None)
    if age is None:
        return None
    try:
        age_int = int(age)
    except (ValueError, TypeError):
        return None
    return 3 if age_int < 18 else 2


def _update_exercise_progressions(
    user_id: str,
    db_session: Session,
    training_session: TrainingSessionDB,
    completed_sets: list,
    user: "UserDB",
) -> list[dict]:
    """
    Po zakończeniu sesji: aktualizuj stan progresji per ćwiczenie.
    Tworzy lub aktualizuje ExerciseProgressionDB.
    Zwraca listę dict z informacjami o zmianach.
    """
    from app.exercises.data import get_exercise
    from app.plan.progression_engine import (
        decide_next_step, get_rep_range_for_goal, get_weight_step, round_to_step,
        estimate_starting_weight,
    )

    snapshot = training_session.planned_snapshot()
    planned_exercises = snapshot.get("exercises", [])

    # Grupuj serie po kluczu ćwiczenia
    by_key: dict[str, list] = {}
    for s in completed_sets:
        by_key.setdefault(s.exercise_key, []).append(s)

    results = []
    today = date.today()

    for planned in planned_exercises:
        if not isinstance(planned, dict):
            continue
        key = str(planned.get("exercise_key") or planned.get("exercise_id") or planned.get("name") or "")
        if not key:
            continue

        name = str(planned.get("exercise_name") or planned.get("name") or key)
        ex_obj = _resolve_exercise_obj(planned)

        # Ćwiczenia klasy własnej ciała (gumy, drążek, poręcze, ab-wheel, core ...)
        # nie mają mierzalnego obciążenia kg — nie zakładaj progresji numerycznej.
        eq_set_flow = set()
        if ex_obj:
            eq_set_flow = {str(e).lower().strip() for e in (ex_obj.equipment or [])}
        movement_flow = getattr(ex_obj, "movement_pattern", "") or "" if ex_obj else ""
        is_weight_free = (
            movement_flow == "core"
            or (bool(eq_set_flow) and eq_set_flow <= _WEIGHT_FREE_EQUIPMENT)
        )

        # Pobierz lub stwórz rekord progresji
        prog = db_session.exec(
            select(ExerciseProgressionDB)
            .where(ExerciseProgressionDB.user_id == user_id)
            .where(ExerciseProgressionDB.exercise_key == key)
        ).first()

        is_new = prog is None
        if is_new:
            # Ustal zakres powtórzeń z celu i typu ćwiczenia
            ex_type = (ex_obj.type if ex_obj else "compound") or "compound"
            goal = getattr(user, "goal", None)
            rmin, rmax = get_rep_range_for_goal(goal, ex_type)

            prog = ExerciseProgressionDB(
                user_id=user_id,
                exercise_key=key,
                exercise_name=name,
                working_weight_kg=0.0,
                current_reps=0,
                reps_at_current_weight=0,
                target_reps_min=rmin,
                target_reps_max=rmax,
                target_rir=_target_rir_for_user(user) or 2,
                calibrated=False,
            )
        else:
            # Rekord istniejący: dopasuj target_rir do bieżącego wieku, jeśli wiek znany.
            expected_rir = _target_rir_for_user(user)
            if expected_rir is not None and prog.target_rir != expected_rir:
                prog.target_rir = expected_rir

        # Zbierz dane z wykonanych serii
        sets_for_key = by_key.get(key, [])
        if not sets_for_key:
            # Brak danych — nie aktualizuj ciężaru, zwiększ licznik bez progresu
            prog.sessions_without_progress = (prog.sessions_without_progress or 0) + 1
            prog.last_session_date = today
            prog.updated_at = datetime.now()
            db_session.add(prog)
            results.append({"exercise_key": key, "action": "no_data", "reason": "Brak wykonanych serii"})
            continue

        equipment2 = list(ex_obj.equipment or []) if ex_obj else []
        if not _has_meaningful_performance(sets_for_key, ex_obj, equipment2):
            # Niepełne lub zerowe dane: nigdy nie kalibruj ani nie nadpisuj zweryfikowanego obciążenia.
            prog.sessions_without_progress = (prog.sessions_without_progress or 0) + 1
            prog.last_session_date = today
            prog.updated_at = datetime.now()
            db_session.add(prog)
            results.append({"exercise_key": key, "action": "no_data", "reason": "Niewystarczające dane wydajnościowe do aktualizacji progresji"})
            continue

        # Jedna spójna decyzja decyzyjna (używana też przez _build_adaptive_plan).
        result = _unified_exercise_decision(
            planned,
            sets_for_key,
            prog,
            user,
            final_rpe=training_session.final_rpe,
        )

        old_weight = prog.working_weight_kg
        action = result["action"]

        if action == "calibrate":
            # Pierwsza sesja: kalibracja na rzeczywistym wykonaniu, bez progresji.
            prog.working_weight_kg = result["next_weight_kg"]
            prog.current_reps = result["next_reps"]
            prog.reps_at_current_weight = result["next_reps"]
            prog.calibrated = True
            prog.sessions_without_progress = 0
            prog.last_session_date = today
            prog.updated_at = datetime.now()
            db_session.add(prog)
            results.append({
                "exercise_key": key,
                "action": "calibrated",
                "old_weight": old_weight,
                "new_weight": prog.working_weight_kg,
                "new_reps": prog.current_reps,
                "reason": result["reason"],
            })
            continue

        # Podwójna progresja (decide_next_step) dla już skalibrowanego ćwiczenia.
        planned_sets = int(planned.get("sets") or len(sets_for_key))
        completion_pct = (len(sets_for_key) / planned_sets * 100) if planned_sets else 0

        weights = [float(s.actual_weight_kg or 0) for s in sets_for_key]
        reps_list = [int(s.actual_reps or 0) for s in sets_for_key]
        min_reps_in_sets = min(reps_list) if reps_list else 0

        prog.working_weight_kg = result["next_weight_kg"] if result["next_weight_kg"] > 0 else (
            sum(weights) / len(weights) if weights else 0.0
        )
        if is_weight_free:
            prog.working_weight_kg = 0.0
        prog.current_reps = result["next_reps"]
        avg_weight = sum(weights) / len(weights) if weights else 0.0
        avg_reps = round(sum(reps_list) / len(reps_list)) if reps_list else 0
        if avg_reps > 0 and avg_weight >= prog.working_weight_kg:
            prog.reps_at_current_weight = max(prog.reps_at_current_weight or 0, min_reps_in_sets or avg_reps)
        prog.last_session_date = today
        prog.calibrated = True

        if action in ("progress_load", "reduce_load"):
            if action == "reduce_load" and (prog.sessions_without_progress or 0) >= 5:
                prog.deload_count = (prog.deload_count or 0) + 1
            prog.reps_at_current_weight = 0
            prog.sessions_without_progress = 0
        elif action == "progress_reps":
            prog.sessions_without_progress = 0
        else:
            prog.sessions_without_progress = (prog.sessions_without_progress or 0) + 1

        prog.updated_at = datetime.now()
        db_session.add(prog)

        results.append({
            "exercise_key": key,
            "action": action,
            "old_weight": old_weight,
            "new_weight": prog.working_weight_kg,
            "new_reps": prog.current_reps,
            "reason": result["reason"],
        })

    return results


@router.post("/sessions/{session_id}/complete")
def complete_training_session(
    session_id: str,
    payload: TrainingCompleteRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    row = _owned_session(session, user, session_id)
    is_basketball = (row.planned_snapshot().get("session_type") or "strength") == "basketball"
    if row.status == "completed":
        if is_basketball:
            attempts = _session_drill_results(session, user.id, row.id)
            return {"status": "already_completed", "session": _serialize_session(row, [], drill_results=attempts)}
        sets = list(
            session.exec(
                select(TrainingSetResultDB)
                .where(TrainingSetResultDB.session_id == row.id)
                .where(TrainingSetResultDB.user_id == user.id)
                .order_by(TrainingSetResultDB.exercise_key, TrainingSetResultDB.set_number)
            ).all()
        )
        return {"status": "already_completed", "session": _serialize_session(row, sets)}
    if row.status != "active":
        raise HTTPException(status_code=409, detail="Sesja nie jest aktywna")

    # Closing an active session only persists already-completed work; it does
    # not authorize further exercise. Keep this escape path available if
    # recovery changes mid-session and blocks additional sets.
    completed_at = datetime.now()
    claimed = session.exec(
        update(TrainingSessionDB)
        .where(TrainingSessionDB.id == row.id)
        .where(TrainingSessionDB.user_id == user.id)
        .where(TrainingSessionDB.status == "active")
        .values(
            status="completed",
            completed_at=completed_at,
            final_rpe=payload.final_rpe,
            notes=payload.notes,
            updated_at=completed_at,
        )
    ).rowcount
    if claimed != 1:
        session.rollback()
        authoritative = _owned_session(session, user, session_id)
        if authoritative.status == "completed":
            sets = list(
                session.exec(
                    select(TrainingSetResultDB)
                    .where(TrainingSetResultDB.session_id == authoritative.id)
                    .where(TrainingSetResultDB.user_id == user.id)
                    .order_by(TrainingSetResultDB.exercise_key, TrainingSetResultDB.set_number)
                ).all()
            )
            return {"status": "already_completed", "session": _serialize_session(authoritative, sets)}
        raise HTTPException(status_code=409, detail="Sesja nie jest już aktywna")

    row = _owned_session(session, user, session_id)
    if is_basketball:
        attempts = _session_drill_results(session, user.id, row.id)
        if not attempts:
            session.rollback()
            raise HTTPException(status_code=422, detail="Nie można zakończyć pustej sesji koszykarskiej")
        session.commit()
        session.refresh(row)
        return {"status": "completed", "session": _serialize_session(row, [], drill_results=attempts)}

    sets = list(
        session.exec(
            select(TrainingSetResultDB)
            .where(TrainingSetResultDB.session_id == row.id)
            .where(TrainingSetResultDB.user_id == user.id)
            .where(TrainingSetResultDB.completed == True)
        ).all()
    )
    if not sets:
        session.rollback()
        raise HTTPException(status_code=422, detail="Nie można zakończyć pustej sesji")

    by_exercise: dict[str, list[TrainingSetResultDB]] = {}
    for item in sets:
        by_exercise.setdefault(item.exercise_key, []).append(item)

    planned_items = {
        str(item.get("exercise_key")): item
        for item in row.planned_snapshot().get("exercises", [])
        if isinstance(item, dict)
    }

    for exercise_key, exercise_sets in by_exercise.items():
        planned = planned_items.get(exercise_key)
        if planned is None:
            session.rollback()
            raise HTTPException(status_code=422, detail="Wynik zawiera ćwiczenie spoza snapshotu sesji")

        reps = round(sum(item.actual_reps for item in exercise_sets) / len(exercise_sets))
        weight = round(sum(float(item.actual_weight_kg or 0) for item in exercise_sets) / len(exercise_sets), 3)
        rpes = [item.actual_rpe for item in exercise_sets if item.actual_rpe is not None]
        rpe = round(sum(rpes) / len(rpes)) if rpes else (payload.final_rpe or 1)
        name = str(planned.get("exercise_name") or exercise_sets[0].exercise_name)

        existing_result = session.exec(
            select(ExerciseResultDB)
            .where(ExerciseResultDB.user_id == user.id)
            .where(ExerciseResultDB.source_session_id == row.id)
            .where(ExerciseResultDB.source_exercise_key == exercise_key)
        ).first()
        if existing_result:
            continue

        session.add(
            ExerciseResultDB(
                user_id=user.id,
                source_session_id=row.id,
                source_exercise_key=exercise_key,
                exercise_name=name,
                session_date=row.session_date,
                sets=len(exercise_sets),
                reps=reps,
                weight_kg=weight,
                rpe=max(1, min(10, rpe)),
                notes=payload.notes,
            )
        )

    try:
        session.commit()
        session.refresh(row)
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail="Nie udało się zakończyć sesji") from exc

    # Automatyczna aktualizacja progresji per ćwiczenie po zakończeniu sesji
    try:
        progression_updates = _update_exercise_progressions(
            user_id=user.id,
            db_session=session,
            training_session=row,
            completed_sets=sets,
            user=user,
        )
        session.commit()
    except Exception:
        # Błąd aktualizacji progresji nie powinien blokować zakończenia sesji
        session.rollback()
        progression_updates = []

    # Automatyczna adaptacja kolejnego planu po zakończeniu sesji.
    # Zmiany z ostatniej sesji trafiają do AdaptivePlanRevisionDB i są
    # widoczne w kolejnym efektywnym planie (_effective_plan).
    # Porównanie z poprzednią rewizją zapobiega duplikatom; decyzje całego planu
    # (whole_plan_decision) w _build_adaptive_plan już ograniczają niepotrzebne zmiany.
    try:
        proposed_plan, source_ids, summary = _build_adaptive_plan(user.id, session)
        if proposed_plan:
            current_rev = session.exec(
                select(AdaptivePlanRevisionDB)
                .where(AdaptivePlanRevisionDB.user_id == user.id)
                .order_by(AdaptivePlanRevisionDB.version.desc(), AdaptivePlanRevisionDB.created_at.desc())
            ).first()
            previous = json.loads(current_rev.applied_plan_json) if current_rev else {}
            if json.dumps(previous, sort_keys=True) != json.dumps(proposed_plan, sort_keys=True):
                version = (current_rev.version + 1) if current_rev else 1
                revision = AdaptivePlanRevisionDB(
                    user_id=user.id,
                    source_session_ids_json=json.dumps(source_ids),
                    previous_plan_json=json.dumps(previous, ensure_ascii=False),
                    applied_plan_json=json.dumps(proposed_plan, ensure_ascii=False),
                    decision_summary_json=json.dumps(summary, ensure_ascii=False),
                    version=version,
                )
                session.add(revision)
                session.commit()
    except Exception:
        # Błąd adaptacji nie powinien blokować zakończenia sesji.
        session.rollback()

    final_sets = list(
        session.exec(
            select(TrainingSetResultDB)
            .where(TrainingSetResultDB.session_id == row.id)
            .where(TrainingSetResultDB.user_id == user.id)
            .order_by(TrainingSetResultDB.exercise_key, TrainingSetResultDB.set_number)
        ).all()
    )
    return {"status": "completed", "session": _serialize_session(row, final_sets), "progression_updates": progression_updates}

