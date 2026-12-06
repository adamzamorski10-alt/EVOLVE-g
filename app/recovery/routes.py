"""Deterministic recovery/readiness response for the EVOLVE core loop."""

from __future__ import annotations

from datetime import date, timedelta
from math import isfinite
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlmodel import Session, select

from app.auth.dependencies import get_current_user
from app.database import get_session
from app.models import DailyLogDB, UserDB

router = APIRouter(prefix="/app/recovery", tags=["recovery"])

_SIGNAL_LABELS = {
    "sleep_hours": "sen",
    "sleep_quality": "jakość snu",
    "energy_level": "energia",
    "stress_level": "stres",
    "fatigue_score": "zmęczenie",
    "mood_score": "nastrój",
}


def _signal_scores(log: DailyLogDB) -> dict[str, float]:
    scores: dict[str, float] = {}

    def bounded(value: Any, minimum: float, maximum: float) -> float | None:
        if value is None:
            return None
        try:
            numeric = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        if not isfinite(numeric) or not minimum <= numeric <= maximum:
            return None
        return numeric

    sleep_hours = bounded(log.sleep_hours, 0.0, 24.0)
    sleep_quality = bounded(log.sleep_quality, 1.0, 10.0)
    energy_level = bounded(log.energy_level, 1.0, 10.0)
    stress_level = bounded(log.stress_level, 1.0, 10.0)
    fatigue_score = bounded(log.fatigue_score, 1.0, 10.0)
    mood_score = bounded(log.mood_score, 1.0, 5.0)

    if sleep_hours is not None:
        scores["sleep_hours"] = min(sleep_hours / 8.0, 1.0) * 100.0
    if sleep_quality is not None:
        scores["sleep_quality"] = sleep_quality * 10.0
    if energy_level is not None:
        scores["energy_level"] = energy_level * 10.0
    if stress_level is not None:
        scores["stress_level"] = (11.0 - stress_level) * 10.0
    if fatigue_score is not None:
        scores["fatigue_score"] = (11.0 - fatigue_score) * 10.0
    if mood_score is not None:
        scores["mood_score"] = mood_score * 20.0
    return {key: round(max(0.0, min(100.0, value)), 1) for key, value in scores.items()}


def evaluate_recovery(log: DailyLogDB | None) -> dict[str, Any]:
    if log is None:
        return {"status": "insufficient_data", "readiness_score": None, "signal_count": 0, "signals": {}, "constraint": "none", "plan_effect": "Brak zmian planu — uzupełnij dzisiejszy check-in.", "message": "Brakuje danych recovery z dzisiejszego check-inu."}

    scores = _signal_scores(log)
    if len(scores) < 2:
        return {"status": "insufficient_data", "readiness_score": round(sum(scores.values()) / len(scores), 1) if scores else None, "signal_count": len(scores), "signals": scores, "constraint": "none", "plan_effect": "Brak automatycznej zmiany planu przy niewystarczających danych.", "message": "Uzupełnij co najmniej dwa sygnały recovery."}

    score = round(sum(scores.values()) / len(scores), 1)
    if score >= 75:
        status, constraint, effect, message = "ready", "none", "Plan bez redukcji objętości.", "Recovery wygląda dobrze — utrzymaj zaplanowaną objętość."
    elif score >= 55:
        status, constraint, effect, message = "caution", "reduce_volume_25", "Objętość ćwiczeń zostanie ograniczona o około 25%.", "Recovery jest umiarkowane — wykonaj trening z mniejszą objętością."
    else:
        status, constraint, effect, message = "recovery", "reduce_volume_50", "Objętość ćwiczeń zostanie ograniczona o około 50%.", "Recovery jest niskie — priorytetem jest ograniczenie obciążenia."

    return {"status": status, "readiness_score": score, "signal_count": len(scores), "signals": scores, "signal_labels": {key: _SIGNAL_LABELS[key] for key in scores}, "constraint": constraint, "plan_effect": effect, "message": message}


def summarize_recovery_history(history: list[dict[str, Any]]) -> dict[str, Any]:
    scored = [item for item in history if item.get("readiness_score") is not None]
    constrained = [item for item in history if item.get("constraint") in {"reduce_volume_25", "reduce_volume_50"}]
    return {
        "days_with_data": len(scored),
        "missing_days": sum(1 for item in history if item.get("status") == "missing"),
        "average_readiness": round(sum(item["readiness_score"] for item in scored) / len(scored), 1) if scored else None,
        "constrained_days": len(constrained),
        "recovery_days": sum(1 for item in history if item.get("constraint") == "reduce_volume_50"),
        "caution_days": sum(1 for item in history if item.get("constraint") == "reduce_volume_25"),
    }


def recovery_for_date(session: Session, user_id: str, target_date: date) -> dict[str, Any]:
    log = session.exec(select(DailyLogDB).where(DailyLogDB.user_id == user_id).where(DailyLogDB.log_date == target_date)).first()
    result = evaluate_recovery(log)
    result["date"] = target_date.isoformat()
    result["has_checkin"] = log is not None

    window_start = target_date - timedelta(days=4)
    prior_logs = list(
        session.exec(
            select(DailyLogDB)
            .where(DailyLogDB.user_id == user_id)
            .where(DailyLogDB.log_date >= window_start)
            .where(DailyLogDB.log_date < target_date)
            .order_by(DailyLogDB.log_date.desc())
        ).all()
    )
    prior_scores = []
    for row in prior_logs:
        ev = evaluate_recovery(row)
        if ev.get("readiness_score") is not None:
            prior_scores.append(float(ev["readiness_score"]))

    result["trend_window_days"] = len(prior_scores)
    result["recent_average_readiness"] = (
        round(sum(prior_scores) / len(prior_scores), 1) if prior_scores else None
    )
    chronic_drop = (
        len(prior_scores) >= 3
        and all(score < 60.0 for score in prior_scores[:3])
    )
    result["chronic_fatigue_detected"] = chronic_drop

    # Jeśli użytkownik miał 3+ kolejne dni z niską gotowością (<60), a dzisiejszy wynik
    # tylko nieznacznie przekroczył próg gotowości (75..81), zachowaj ostrożność (reduce_volume_25).
    today_score = result.get("readiness_score")
    if (
        chronic_drop
        and result.get("status") == "ready"
        and today_score is not None
        and float(today_score) < 82.0
    ):
        result["status"] = "caution"
        result["constraint"] = "reduce_volume_25"
        result["plan_effect"] = "Wykryto kumulację zmęczenia z ostatnich 3+ dni — tymczasowa redukcja objętości o ~25%."
        result["message"] = "Ostatnie dni pokazują niską regenerację mimo poprawy dziś — trenuj ostrożnie z mniejszą objętością."

    return result


@router.get("/today")
def get_recovery_today(user: UserDB = Depends(get_current_user), session: Session = Depends(get_session)):
    return recovery_for_date(session, user.id, date.today())


@router.get("/history")
def get_recovery_history(days: int = Query(default=14, ge=1, le=28), user: UserDB = Depends(get_current_user), session: Session = Depends(get_session)):
    start = date.today() - timedelta(days=days - 1)
    rows = list(session.exec(select(DailyLogDB).where(DailyLogDB.user_id == user.id).where(DailyLogDB.log_date >= start).where(DailyLogDB.log_date <= date.today()).order_by(DailyLogDB.log_date.desc())).all())
    by_date = {row.log_date: evaluate_recovery(row) for row in rows}
    history = []
    for offset in range(days):
        target = date.today() - timedelta(days=offset)
        item = by_date.get(target)
        history.append({"date": target.isoformat(), **(item if item else {"status": "missing", "readiness_score": None, "signal_count": 0, "signals": {}, "constraint": "none", "message": "Brak check-inu."})})
    summary = summarize_recovery_history(history)
    return {"days": days, "history": history, "summary": summary}
