"""Canonical read-only Decision Engine aggregation for authenticated users."""

from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta

from sqlmodel import Session, select

from app.decision_engine import build_decision
from app.fitness.calculations import calc_calories, calc_protein
from app.goals.routes import _metric_snapshots
from app.goals.service import list_goals_for_user
from app.goals.training_state import build_goal_training_state
from app.models import NutritionEntryDB, TrainingSessionDB, TrainingSetResultDB, UserDB
from app.recovery.routes import recovery_for_date
from app.training.evaluation import evaluate_session


def _nutrition_signal(db: Session, user: UserDB, target_date: date) -> dict:
    start_day = target_date - timedelta(days=6)
    start_dt = datetime.combine(start_day, time.min)
    end_dt = datetime.combine(target_date + timedelta(days=1), time.min)
    entries = list(
        db.exec(
            select(NutritionEntryDB)
            .where(NutritionEntryDB.user_id == user.id)
            .where(NutritionEntryDB.consumed_at >= start_dt)
            .where(NutritionEntryDB.consumed_at < end_dt)
            .order_by(NutritionEntryDB.consumed_at.asc())
        ).all()
    )
    by_day: dict[date, list[NutritionEntryDB]] = {}
    for entry in entries:
        by_day.setdefault(entry.consumed_at.date(), []).append(entry)
    logged_days = len(by_day)
    if logged_days < 3:
        return {
            "status": "insufficient_data",
            "logged_days": logged_days,
            "adaptation_allowed": False,
        }
    calorie_target = float(user.calories_target or calc_calories(user) or 0)
    protein_target = float(user.protein_target or calc_protein(user) or 0)
    avg_kcal = sum(sum(e.calories_kcal for e in day_entries) for day_entries in by_day.values()) / logged_days
    avg_protein = sum(sum(e.protein_g for e in day_entries) for day_entries in by_day.values()) / logged_days
    kcal_ratio = (avg_kcal / calorie_target) if calorie_target > 0 else 1.0
    protein_ratio = (avg_protein / protein_target) if protein_target > 0 else 1.0
    return {
        "status": "ready",
        "logged_days": logged_days,
        "calorie_ratio": round(kcal_ratio, 3),
        "protein_ratio": round(protein_ratio, 3),
        "energy_deficit_risk": kcal_ratio < 0.80,
        "low_protein_risk": protein_ratio < 0.75,
        "adaptation_allowed": False,
    }


def _latest_training_signal(db: Session, user: UserDB) -> dict:
    session = db.exec(
        select(TrainingSessionDB)
        .where(TrainingSessionDB.user_id == user.id)
        .where(TrainingSessionDB.status == "completed")
        .order_by(
            TrainingSessionDB.session_date.desc(),
            TrainingSessionDB.completed_at.desc(),
            TrainingSessionDB.id.desc(),
        )
    ).first()
    if not session:
        return {
            "status": "insufficient_data",
            "overall_decision": "insufficient_data",
            "session_id": None,
        }

    try:
        snapshot = json.loads(session.planned_snapshot_json or "{}")
    except (TypeError, json.JSONDecodeError):
        snapshot = {}
    planned = snapshot.get("exercises") if isinstance(snapshot.get("exercises"), list) else []
    results = db.exec(
        select(TrainingSetResultDB)
        .where(TrainingSetResultDB.session_id == session.id)
        .where(TrainingSetResultDB.user_id == user.id)
        .where(TrainingSetResultDB.completed == True)
        .order_by(TrainingSetResultDB.exercise_key, TrainingSetResultDB.set_number)
    ).all()
    grouped = {}
    for result in results:
        grouped.setdefault(result.exercise_key, []).append(result)
    evaluation = evaluate_session(planned, grouped)
    overall_decision = evaluation.get("overall_decision", "insufficient_data")
    return {
        "status": "insufficient_data" if overall_decision == "insufficient_data" else "ready",
        "overall_decision": overall_decision,
        "session_id": session.id,
        "reason_codes": evaluation.get("overall_reason_codes", []),
    }


def decision_for_user(*, user: UserDB, db: Session, target_date: date | None = None) -> dict:
    target = target_date or date.today()
    goals = [goal for goal in list_goals_for_user(db, user) if goal.status == "active"]
    goal_states = [
        build_goal_training_state(goal, _metric_snapshots(db, user, goal))
        for goal in goals
    ]
    recovery = recovery_for_date(db, user.id, target)
    training = _latest_training_signal(db, user)
    nutrition = _nutrition_signal(db, user, target)
    return build_decision(
        goal_states=goal_states,
        recovery=recovery,
        nutrition=nutrition,
        training=training,
    )
