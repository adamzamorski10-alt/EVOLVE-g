"""Walidacja trace adaptacji EVOLVE Training Intelligence Lab."""

from __future__ import annotations

import json
import os
from datetime import date, timedelta
from types import SimpleNamespace

os.environ.setdefault("ENV", "development")
os.environ.setdefault("DATABASE_URL", "sqlite:///fitai.db")

from sqlmodel import Session, create_engine, SQLModel

from app.models import (
    AdaptivePlanRevisionDB,
    ExerciseProgressionDB,
    TrainingSessionDB,
    TrainingSetResultDB,
    UserDB,
)
from app.training.routes import _build_adaptive_plan
from app.diagnostics.context import DiagnosticContext, capture
from app.diagnostics.types import build_adaptation_trace, TraceStatus
from app.diagnostics.serializer import serialize_trace, trace_fingerprint
from app.diagnostics.reporter import adaptation_report_md

# ── Helper: in-memory DB ───────────────────────────────────────────────────


def _make_session_db():
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    return Session(engine)


def _make_user(session: Session):
    user = UserDB(
        user_key="test:adapt_user",
        name="Adapt Test User",
        weight=80.0,
        gender="mężczyzna",
        goal="masa mięśniowa",
        training_experience="intermediate",
        strength_training_experience="intermediate",
        weekly_plan_json=json.dumps(
            {
                "_planner": {
                    "weekly_summary": {"klatka": [2, 8], "plecy": [2, 8], "nogi": [2, 8]},
                    "volume_budget": {
                        "volume_targets": {"chest": [10, 14], "back": [10, 14], "quads": [10, 14]},
                        "allocated_by_muscle": {"chest": 12, "back": 10, "quads": 10},
                        "direct_sets": {"chest": 12, "back": 10, "quads": 10},
                    },
                },
                "days": [
                    {
                        "day": "Poniedziałek",
                        "workout": {
                            "exercises": [
                                {
                                    "exercise_key": "barbell_bench_press",
                                    "exercise_name": "Wyciskanie leżąc na ławce płaskiej",
                                    "sets": 3,
                                    "reps": "10",
                                    "weight_kg": 60.0,
                                },
                                {
                                    "exercise_key": "barbell_row",
                                    "exercise_name": "Wiosłowanie sztangą w opadzie tułowia",
                                    "sets": 3,
                                    "reps": "10",
                                    "weight_kg": 50.0,
                                },
                                {
                                    "exercise_key": "barbell_back_squat",
                                    "exercise_name": "Przysiad ze sztangą na karku",
                                    "sets": 3,
                                    "reps": "10",
                                    "weight_kg": 70.0,
                                },
                            ]
                        },
                    },
                    {
                        "day": "Czwartek",
                        "workout": {
                            "exercises": [
                                {
                                    "exercise_key": "barbell_bench_press",
                                    "exercise_name": "Wyciskanie leżąc na ławce płaskiej",
                                    "sets": 3,
                                    "reps": "10",
                                    "weight_kg": 60.0,
                                },
                                {
                                    "exercise_key": "barbell_row",
                                    "exercise_name": "Wiosłowanie sztangą w opadzie tułowia",
                                    "sets": 3,
                                    "reps": "10",
                                    "weight_kg": 50.0,
                                },
                                {
                                    "exercise_key": "barbell_back_squat",
                                    "exercise_name": "Przysiad ze sztangą na karku",
                                    "sets": 3,
                                    "reps": "10",
                                    "weight_kg": 70.0,
                                },
                            ]
                        },
                    },
                ],
            },
            ensure_ascii=False,
        ),
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def _make_completed_session(session, user_id, session_date, exercise_keys, final_rpe=7, reps_achieved=10):
    ts = TrainingSessionDB(
        user_id=user_id,
        session_date=session_date,
        status="completed",
        final_rpe=final_rpe,
        planned_snapshot_json=json.dumps(
            {
                "exercises": [
                    {
                        "exercise_key": key,
                        "exercise_name": key,
                        "sets": 3,
                        "reps": "10",
                        "weight_kg": 60.0 if key == "barbell_bench_press" else (50.0 if key == "barbell_row" else 70.0),
                    }
                    for key in exercise_keys
                ]
            },
            ensure_ascii=False,
        ),
    )
    session.add(ts)
    session.commit()
    session.refresh(ts)

    for key in exercise_keys:
        weight = 60.0 if key == "barbell_bench_press" else (50.0 if key == "barbell_row" else 70.0)
        name = {"barbell_bench_press": "Wyciskanie leżąc", "barbell_row": "Wiosłowanie", "barbell_back_squat": "Przysiad"}[key]
        for set_num in range(1, 4):
            session.add(
                TrainingSetResultDB(
                    session_id=ts.id,
                    user_id=user_id,
                    exercise_key=key,
                    exercise_name=name,
                    set_number=set_num,
                    actual_reps=reps_achieved,
                    actual_weight_kg=weight,
                    actual_rpe=float(final_rpe),
                    completed=True,
                )
            )
    session.commit()
    return ts


def main():
    print("=" * 70)
    print("TEST: Adaptacja planu - pełny łańcuch z diagnostyką")
    print("=" * 70)

    session_db = _make_session_db()
    user = _make_user(session_db)

    # Zakończone sesje treningowe (ostatnie 6 dni, regularny progres)
    today = date.today()
    exercise_keys = ["barbell_bench_press", "barbell_row", "barbell_back_squat"]
    for i in range(6):
        d = today - timedelta(days=i * 2)
        _make_completed_session(session_db, user.id, d, exercise_keys, final_rpe=7, reps_achieved=10)

    # ---- Adaptacja z diagnostyką WŁĄCZONĄ ----
    run_id = "run-adapt-001"
    trace_id = "trace-adapt-001"
    ctx = DiagnosticContext(
        run_id=run_id,
        user_id=user.id,
        trace_id=trace_id,
        git_sha="abc123def456",
        enabled=True,
        sample_rate=1.0,
    )

    with capture(ctx):
        adapted, source_ids, summary = _build_adaptive_plan(user.id, session_db)

    events = list(ctx.events)
    print(f"\nZdarzenia adaptacji zarejestrowane: {len(events)}")
    for e in events:
        print(f"  - {e.stage}: decision={e.decision}, reason_codes={e.reason_codes}, "
              f"missing={e.missing_data}, error={e.error}")

    # Buduj AdaptationTrace
    trace = build_adaptation_trace(
        trace_id=trace_id,
        user_id=user.id,
        run_id=run_id,
        git_sha="abc123def456",
        algorithm="deterministic-v2",
    )
    trace.status = TraceStatus("applied")
    trace.source_session_ids = list(source_ids)
    trace.summary = dict(summary)
    trace.decisions = events
    trace.base_plan_fingerprint = trace_fingerprint(user.get_dict("weekly_plan_json"))

    md = adaptation_report_md(serialize_trace_dict(trace))
    json_str = serialize_trace(trace)

    print(f"\nTrace ID: {trace.trace_id}")
    print(f"Sesje źródłowe: {trace.source_session_ids}")
    print(f"Podsumowanie: {trace.summary}")
    print(f"Plan zmodyfikowany: {adapted is not None}")
    print(f"Raport Markdown: {len(md)} znaków")
    print(f"Raport JSON: {len(json_str)} znaków")

    with open("/tmp/adaptation_trace.json", "w", encoding="utf-8") as f:
        f.write(json_str)
    with open("/tmp/adaptation_report.md", "w", encoding="utf-8") as f:
        f.write(md)
    print("Zapisano: /tmp/adaptation_trace.json i /tmp/adaptation_report.md")

    # ---- Adaptacja z diagnostyką WYŁĄCZONĄ (porównanie) ----
    print("\n" + "=" * 70)
    print("PORÓWNANIE: Adaptacja z diagnostyką OFF")
    print("=" * 70)

    # Nowa baza, te same dane
    session_db2 = _make_session_db()
    user2 = _make_user(session_db2)
    for i in range(6):
        d = today - timedelta(days=i * 2)
        _make_completed_session(session_db2, user2.id, d, exercise_keys, final_rpe=7, reps_achieved=10)

    adapted_off, source_ids_off, summary_off = _build_adaptive_plan(user2.id, session_db2)

    fp_on = trace_fingerprint(adapted)
    fp_off = trace_fingerprint(adapted_off)
    print(f"Fingerprint (diagnostyka ON):  {fp_on}")
    print(f"Fingerprint (diagnostyka OFF): {fp_off}")
    print(f"Wyniki identyczne: {fp_on == fp_off}")
    print(f"Źródłowe sesje identyczne: {source_ids == source_ids_off}")
    print(f"Podsumowanie identyczne: {summary == summary_off}")

    if fp_on != fp_off:
        print("\nUWAGA: Wyniki adaptacji różnią się!")
    else:
        print("\nPASS: Diagnostyka nie wpływa na wynik adaptacji.")

    # Sprawdź łańcuch decyzyjny
    print("\n--- Weryfikacja łańcucha decyzyjnego adaptacji ---")
    stages = {e.stage for e in events}
    expected = ["exercise_evaluation", "exercise_adaptation", "whole_plan_adaptation", "adaptation_complete"]
    for s in expected:
        print(f"  {'OK' if s in stages else 'BRAK'}: {s}")


def serialize_trace_dict(trace):
    from dataclasses import asdict
    return asdict(trace)


if __name__ == "__main__":
    main()
