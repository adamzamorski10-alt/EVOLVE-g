"""Testy dla pełnej diagnostyki selekcji ćwiczeń, pomijania dnia, contre-indykacji i adaptacji."""

from __future__ import annotations

import json
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.diagnostics.capture import (
    record_slot_selection,
    record_day_skip,
    record_contraindication_block,
    record_constraint,
    _event,
    safe_capture,
)
from app.diagnostics.context import DiagnosticContext, capture, get_context, set_context, reset_context
from app.diagnostics.types import TraceEvent, TraceStatus
from app.diagnostics.serializer import serialize_trace, trace_fingerprint
from app.diagnostics.anonymizer import anonymize_trace_dict, anonymize_dict


# ─── Testy selekcji ćwiczeń z odrzuceniami ─────────────────────────────────


def test_slot_selection_records_chosen_and_rejections():
    """record_slot_selection rejestruje wybrane ćwiczenie i odrzuconych kandydatów z przyczynami."""
    ctx = DiagnosticContext(run_id="r1", user_id="u1", trace_id="t1", enabled=True, sample_rate=1.0)
    with capture(ctx):
        record_slot_selection(
            day="Poniedziałek",
            slot_idx=0,
            pattern="horizontal_push",
            group="klatka",
            kind="compound",
            candidates_total=6,
            chosen={"exercise_id": "barbell_bench_press", "name": "Wyciskanie sztangi leżąc"},
            rejections=[
                {"exercise": "dumbbell_bench_press", "reason": "missing_equipment:dumbbell", "stage": "exercise_allowed"},
                {"exercise": "pushups_classic", "reason": "level_not_allowed:advanced", "stage": "level_check"},
                {"exercise": "incline_dumbbell_press", "reason": "missing_equipment:dumbbell", "stage": "exercise_allowed"},
            ],
            ranking=[
                {"exercise_id": "barbell_bench_press", "exercise_name": "Wyciskanie sztangi leżąc", "rank_position": 0},
                {"exercise_id": "dumbbell_bench_press", "exercise_name": "Wyciskanie hantlami leżąc", "rank_position": 1},
            ],
            slot_sets=4,
        )

    assert len(ctx.events) == 1
    event = ctx.events[0]
    assert event.stage == "slot_selection"
    assert event.decision == "filled"
    assert event.inputs["day"] == "Poniedziałek"
    assert event.inputs["slot_idx"] == 0
    assert event.inputs["candidates_total"] == 6
    assert event.outputs["chosen_exercise_id"] == "barbell_bench_press"
    assert event.outputs["chosen_exercise_name"] == "Wyciskanie sztangi leżąc"
    assert event.outputs["rejections_count"] == 3
    assert event.outputs["rejections_recorded"] == 3
    assert len(event.considered_but_not_applied) == 3
    # Sprawdź przyczyny odrzucenia
    reasons = {r["reason"] for r in event.considered_but_not_applied}
    assert "missing_equipment:dumbbell" in reasons
    assert "level_not_allowed:advanced" in reasons
    assert event.outputs["ranking_count"] == 2


def test_slot_selection_records_unfilled_slot():
    """record_slot_selection rejestruje niewypełniony slot (chosen=None)."""
    ctx = DiagnosticContext(run_id="r1", user_id="u1", trace_id="t1", enabled=True, sample_rate=1.0)
    with capture(ctx):
        record_slot_selection(
            day="Wtorek",
            slot_idx=2,
            pattern="squat",
            group="nogi",
            kind="compound",
            candidates_total=0,
            chosen=None,
            rejections=[
                {"exercise": "barbell_back_squat", "reason": "missing_equipment:barbell", "stage": "exercise_allowed"},
                {"exercise": "goblet_squat", "reason": "missing_equipment:dumbbell", "stage": "exercise_allowed"},
            ],
            ranking=[],
            slot_sets=None,
        )

    assert len(ctx.events) == 1
    event = ctx.events[0]
    assert event.decision == "unfilled"
    assert event.outputs["chosen_exercise_id"] is None
    assert event.outputs["chosen_exercise_name"] is None
    assert event.outputs["rejections_count"] == 2


def test_slot_selection_truncates_rejections():
    """record_slot_selection obcina odrzucenia do 20 na slot."""
    ctx = DiagnosticContext(run_id="r1", user_id="u1", trace_id="t1", enabled=True, sample_rate=1.0)
    many_rejections = [
        {"exercise": f"ex_{i}", "reason": f"reason_{i}", "stage": "stage"}
        for i in range(35)
    ]
    with capture(ctx):
        record_slot_selection(
            day="Środa",
            slot_idx=1,
            pattern="horizontal_push",
            group="klatka",
            kind="compound",
            candidates_total=35,
            chosen={"exercise_id": "chosen", "name": "Chosen"},
            rejections=many_rejections,
            ranking=[{"exercise_id": "chosen", "exercise_name": "Chosen", "rank_position": 0}],
            slot_sets=3,
        )

    assert len(ctx.events) == 1
    event = ctx.events[0]
    assert event.inputs["rejections_truncated"] is True
    assert event.outputs["rejections_count"] == 35
    assert event.outputs["rejections_recorded"] == 20
    assert len(event.considered_but_not_applied) == 20


def test_slot_selection_no_context_is_noop():
    """record_slot_selection nie rzuca błędu gdy brak kontekstu diagnostycznego."""
    token = set_context(None)
    reset_context(token)
    # Nie powinno rzucić żadnego wyjątku
    record_slot_selection(
        day="Czwartek",
        slot_idx=0,
        pattern="squat",
        group="nogi",
        kind="compound",
        candidates_total=1,
        chosen=None,
        rejections=[],
        ranking=[],
        slot_sets=3,
    )


# ─── Testy pomijania dni ───────────────────────────────────────────────────


def test_day_skip_records_reason():
    """record_day_skip rejestruje pominięty dzień z przyczyną."""
    ctx = DiagnosticContext(run_id="r1", user_id="u1", trace_id="t1", enabled=True, sample_rate=1.0)
    with capture(ctx):
        record_day_skip(
            day="Niedziela",
            reason="brak_dozwolonych_cwiczen",
            exercises_planned=0,
            exercises_minimum=3,
        )

    assert len(ctx.events) == 1
    event = ctx.events[0]
    assert event.stage == "day_skip"
    assert event.decision == "skipped"
    assert event.inputs["day"] == "Niedziela"
    assert event.inputs["exercises_planned"] == 0
    assert event.inputs["exercises_minimum"] == 3
    assert event.outputs["reason"] == "brak_dozwolonych_cwiczen"


def test_day_skip_partial_exercises():
    """record_day_skip rejestruje dzień z częściową liczbą ćwiczeń."""
    ctx = DiagnosticContext(run_id="r1", user_id="u1", trace_id="t1", enabled=True, sample_rate=1.0)
    with capture(ctx):
        record_day_skip(
            day="Piątek",
            reason="za_malo_cwiczen",
            exercises_planned=2,
            exercises_minimum=3,
        )

    event = ctx.events[0]
    assert event.inputs["exercises_planned"] == 2
    assert event.outputs["reason"] == "za_malo_cwiczen"


# ─── Testy mapowania contre-indykacji ──────────────────────────────────────


def test_contraindication_block_records_tag_and_exercises():
    """record_contraindication_block rejestruje tag i zablokowane ćwiczenia."""
    ctx = DiagnosticContext(run_id="r1", user_id="u1", trace_id="t1", enabled=True, sample_rate=1.0)
    with capture(ctx):
        record_contraindication_block(
            tag="knee",
            exercises_blocked=["barbell_back_squat", "barbell_front_squat", "bulgarian_split_squat"],
            source="health_limitations",
        )

    assert len(ctx.events) == 1
    event = ctx.events[0]
    assert event.stage == "contraindication_block"
    assert event.decision == "blocked"
    assert event.inputs["tag"] == "knee"
    assert event.inputs["source"] == "health_limitations"
    assert event.outputs["exercises_blocked"] == ["barbell_back_squat", "barbell_front_squat", "bulgarian_split_squat"]
    assert event.outputs["count"] == 3


# ─── Testy ograniczeń ──────────────────────────────────────────────────────


def test_constraint_records_effect():
    """record_constraint rejestruje ograniczenie i jego efekt na plan."""
    ctx = DiagnosticContext(run_id="r1", user_id="u1", trace_id="t1", enabled=True, sample_rate=1.0)
    with capture(ctx):
        record_constraint(
            constraint_type="volume_ceiling",
            target="chest",
            value=17,
            effect="isolation_slot_skipped",
            day="Poniedziałek",
        )

    assert len(ctx.events) == 1
    event = ctx.events[0]
    assert event.stage == "constraint"
    assert event.decision == "applied"
    assert event.inputs["constraint_type"] == "volume_ceiling"
    assert event.inputs["target"] == "chest"
    assert event.inputs["day"] == "Poniedziałek"
    assert event.outputs["value"] == 17
    assert event.outputs["effect"] == "isolation_slot_skipped"


# ─── Testy anonimizacji zagnieżdżonych struktur ───────────────────────────


def test_anonymize_dict_removes_nested_personal_fields():
    """anonymize_dict usuwa pola osobowe rekurencyjnie, także w zagnieżdżonych dictach."""
    data = {
        "user_id": "u123",
        "email": "user@example.com",
        "profile": {
            "name": "Jan Kowalski",
            "user_key": "uk456",
            "goal": "masa mięśniowa",
            "nested": {
                "nickname": "Janosik",
                "deep": {"identity_id": "id789", "value": 42},
            },
        },
        "assessment": {
            "training_level": "intermediate",
            "linked_discord_id": "discord123",
        },
        "non_personal": "zawartość",
    }
    result = anonymize_dict(data, drop_personal=True)

    assert "user_id" not in result
    assert "email" not in result
    assert result["non_personal"] == "zawartość"
    assert "name" not in result["profile"]
    assert "user_key" not in result["profile"]
    assert result["profile"]["goal"] == "masa mięśniowa"
    assert "nickname" not in result["profile"]["nested"]
    assert "identity_id" not in result["profile"]["nested"]["deep"]
    assert result["profile"]["nested"]["deep"]["value"] == 42
    assert "linked_discord_id" not in result["assessment"]
    assert result["assessment"]["training_level"] == "intermediate"


def test_anonymize_trace_dict_removes_user_id():
    """anonymize_trace_dict usuwa user_id z trace."""
    trace = {
        "trace_id": "t1",
        "user_id": "u123",
        "type": "generation",
        "inputs": {
            "profile": {"user_id": "u123", "name": "Jan", "goal": "masa"},
        },
        "decisions": [
            {"stage": "split_selection", "inputs": {"user_id": "u123"}}
        ],
    }
    result = anonymize_trace_dict(trace, drop_personal=True)
    assert "user_id" not in result
    assert "user_id" not in result["inputs"]["profile"]
    assert "user_id" not in result["decisions"][0]["inputs"]


def test_anonymize_dict_preserves_non_personal_nested():
    """anonymize_dict zachowuje nieosobowe dane w zagnieżdżonych strukturach."""
    data = {
        "workout": {
            "exercises": [
                {"exercise_key": "barbell_bench_press", "sets": 4, "reps": "10"},
                {"exercise_key": "barbell_row", "sets": 3, "reps": "10"},
            ],
            "volume_budget": {"chest": [10, 14], "back": [10, 14]},
        },
        "user_id": "u1",
    }
    result = anonymize_dict(data, drop_personal=True)
    assert "user_id" not in result
    assert result["workout"]["exercises"][0]["exercise_key"] == "barbell_bench_press"
    assert result["workout"]["exercises"][0]["sets"] == 4
    assert result["workout"]["volume_budget"]["chest"] == [10, 14]


# ─── Testy adaptacji ON/OFF z normalizacją UUID ──────────────────────────


def _make_user(session, *, user_key, goal="masa mięśniowa"):
    from app.models import UserDB
    user = UserDB(
        user_key=user_key,
        name="Test",
        weight=80.0,
        gender="mężczyzna",
        goal=goal,
        training_experience="intermediate",
        strength_training_experience="intermediate",
        weekly_plan_json=json.dumps(
            {
                "_planner": {
                    "weekly_summary": {"klatka": [2, 8]},
                    "volume_budget": {
                        "volume_targets": {"chest": [10, 14]},
                        "allocated_by_muscle": {"chest": 12},
                        "direct_sets": {"chest": 12},
                    },
                },
                "days": [
                    {
                        "day": "Poniedziałek",
                        "workout": {
                            "exercises": [
                                {
                                    "exercise_key": "barbell_bench_press",
                                    "exercise_name": "Wyciskanie leżąc",
                                    "sets": 3,
                                    "reps": "10",
                                    "weight_kg": 60.0,
                                }
                            ]
                        },
                    }
                ],
            },
            ensure_ascii=False,
        ),
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def _normalize_plan(plan):
    """Usuwa pola niedeterministyczne (UUID, timestampy) do porównania."""
    if isinstance(plan, dict):
        return {k: _normalize_plan(v) for k, v in plan.items() if k not in ("id", "user_id", "logged_at", "created_at")}
    if isinstance(plan, list):
        return [_normalize_plan(x) for x in plan]
    return plan


def _extract_exercise_summary(plan):
    """Wyciąga kluczowe pola ćwiczeń z planu do porównania ON/OFF."""
    summary = []
    if isinstance(plan, dict):
        days = plan.get("days", [])
        for day in days:
            workout = day.get("workout", {})
            exercises = workout.get("exercises", [])
            for ex in exercises:
                summary.append({
                    "exercise_key": ex.get("exercise_key"),
                    "exercise_name": ex.get("exercise_name"),
                    "sets": ex.get("sets"),
                    "reps": ex.get("reps"),
                    "weight_kg": ex.get("weight_kg"),
                })
    return summary


def test_adaptation_on_off_equivalence():
    """Adaptacja z diagnostyką ON i OFF daje równoważny wynik (kluczowe pola ćwiczeń)."""
    from sqlmodel import Session, create_engine, SQLModel
    from app.models import UserDB, TrainingSessionDB, TrainingSetResultDB
    from app.training.routes import _build_adaptive_plan

    today = date.today()
    exercise_keys = ["barbell_bench_press"]

    results = []
    for run in range(2):
        engine = create_engine("sqlite:///:memory:")
        SQLModel.metadata.create_all(engine)
        session = Session(engine)

        user = _make_user(session, user_key=f"test:adapt_user_{run}")
        session.add(user)
        session.commit()
        session.refresh(user)

        for i in range(6):
            d = today - timedelta(days=i * 2)
            ts = TrainingSessionDB(
                user_id=user.id,
                session_date=d,
                status="completed",
                final_rpe=7,
                planned_snapshot_json=json.dumps(
                    {"exercises": [{"exercise_key": k, "exercise_name": k, "sets": 3, "reps": "10", "weight_kg": 60.0} for k in exercise_keys]}
                ),
            )
            session.add(ts)
            session.commit()
            session.refresh(ts)
            for key in exercise_keys:
                for set_num in range(1, 4):
                    session.add(
                        TrainingSetResultDB(
                            session_id=ts.id,
                            user_id=user.id,
                            exercise_key=key,
                            exercise_name=key,
                            set_number=set_num,
                            actual_reps=10,
                            actual_weight_kg=60.0,
                            actual_rpe=7.0,
                            completed=True,
                        )
                    )
            session.commit()

        ctx = DiagnosticContext(run_id=f"r{run}", user_id=user.id, trace_id=f"t{run}", enabled=(run == 0), sample_rate=1.0)
        with capture(ctx):
            adapted, source_ids, summary = _build_adaptive_plan(user.id, session)

        ex_summary = _extract_exercise_summary(adapted)
        results.append((ex_summary, summary, bool(ctx.events)))

    # Porównaj kluczowe pola ćwiczeń
    assert results[0][0] == results[1][0], "Ćwiczenia w planie adaptacji powinny być identyczne ON/OFF"
    assert results[0][1] == results[1][1], "Podsumowanie powinno być identyczne"
    assert results[0][2] is True, "Diagnostyka ON powinna rejestrować zdarzenia"
    assert results[1][2] is False, "Diagnostyka OFF nie powinna rejestrować zdarzeń"


def test_adaptation_chain_progress():
    """Adaptacja rejestruje pełny łańcuch: evaluation → adaptation → whole-plan."""
    ctx = DiagnosticContext(run_id="r1", user_id="u1", trace_id="t1", enabled=True, sample_rate=1.0)
    with capture(ctx):
        _event("exercise_evaluation", decision="progress", inputs={"exercise_key": "barbell_bench_press"}, outputs={"completion_pct": 100})
        _event("exercise_adaptation", decision="progress", inputs={"exercise_key": "barbell_bench_press"}, outputs={"action": "progress_load"})
        _event("whole_plan_adaptation", decision="increase_volume", outputs={"volume_adjust": 1})
        _event("adaptation_complete", outputs={"summary": {"progress": 1}})

    stages = [e.stage for e in ctx.events]
    assert "exercise_evaluation" in stages
    assert "exercise_adaptation" in stages
    assert "whole_plan_adaptation" in stages
    assert "adaptation_complete" in stages


# ─── Testy bezpieczeństwa: diagnostyka nie przerywa działania ─────────────


def test_event_swallows_exception_in_callback():
    """safe_capture pochłania wyjątki z funkcji rejestrującej."""
    def failing():
        raise RuntimeError("błąd instrumentacji")

    result = safe_capture(failing)
    assert isinstance(result, TraceEvent)
    assert result.stage == "instrumentation_error"
    assert "RuntimeError" in result.error


def test_generator_output_unchanged_with_diagnostics():
    """build_decision daje identyczny wynik z i bez kontekstu diagnostycznego."""
    from app.decision_engine import build_decision

    goal_states = [
        {
            "goal": {"id": "g1"},
            "sufficient_data": True,
            "on_track": True,
            "trend": "up",
            "supporting_session_ids": ["s1"],
        }
    ]

    result_off = build_decision(goal_states=goal_states)

    ctx = DiagnosticContext(run_id="r1", user_id="u1", trace_id="t1", enabled=True, sample_rate=1.0)
    with capture(ctx):
        result_on = build_decision(goal_states=goal_states)

    assert result_off == result_on
    assert result_off["mutates_plan"] is False
    assert result_off["algorithm_version"] == "deterministic-decision-v1"


# ─── Testy fingerprint i determinizm ───────────────────────────────────────


def test_trace_fingerprint_deterministic():
    """trace_fingerprint jest deterministyczny niezależnie od kolejności kluczy."""
    fp1 = trace_fingerprint({"a": 1, "b": 2, "c": {"x": 10}})
    fp2 = trace_fingerprint({"c": {"x": 10}, "b": 2, "a": 1})
    assert fp1 == fp2
    assert len(fp1) == 64  # SHA-256 hex


def test_serialize_deserialize_roundtrip():
    """Serializacja i deserializacja trace zachowuje wszystkie dane."""
    from app.diagnostics.types import build_generation_trace

    trace = build_generation_trace(trace_id="rt1", user_id="u1", git_sha="sha1")
    event = TraceEvent(stage="test", decision="ok", inputs={"x": 1}, outputs={"y": 2})
    trace.decisions.append(event)

    json_str = serialize_trace(trace)
    data = json.loads(json_str) if isinstance(json_str, str) else json_str
    assert data["trace_id"] == "rt1"
    assert data["git_sha"] == "sha1"
    assert len(data["decisions"]) == 1
    assert data["decisions"][0]["stage"] == "test"
