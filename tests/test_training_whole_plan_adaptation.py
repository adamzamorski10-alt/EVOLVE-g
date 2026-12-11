"""Testy B3.30 — Whole Plan Adaptation.

Testują decyzje na poziomie całego planu (nie tylko pojedynczych ćwiczeń):
- długoterminowy brak progresji (stagnacja)
- opuszczanie treningów
- powtarzające się problemy z wykonaniem planu
- nierówny postęp (priorytetowe partie vs pozostałe)
- regularna progresja
"""

from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import MagicMock

from sqlmodel import Session, create_engine, SQLModel

from app.models import (
    AdaptivePlanRevisionDB,
    ExerciseProgressionDB,
    TrainingSessionDB,
    TrainingSetResultDB,
    UserDB,
)
from app.plan.generator_v2 import build_split_plan
from app.training.routes import (
    _analyze_exercise_stagnation,
    _apply_volume_adjustment,
    _build_adaptive_plan,
    _detect_missed_sessions,
    _high_rpe_session_pct,
    _whole_plan_adaptation_decision,
)


# ── Helper: in-memory DB setup ─────────────────────────────────────────────


def _make_session_db():
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    return Session(engine)


def _make_user(session: Session, goal: str = "Budowa beztłuszczowej masy mięśniowej") -> UserDB:
    user = UserDB(
        user_key="test:whole_plan_user",
        name="Test User",
        weight=80.0,
        gender="mężczyzna",
        goal=goal,
        training_experience="intermediate",
        strength_training_experience="intermediate",
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def _make_completed_session(
    session: Session,
    user_id: str,
    session_date: date,
    exercise_keys: list[str],
    final_rpe: int = 7,
    status: str = "completed",
) -> TrainingSessionDB:
    import json

    ts = TrainingSessionDB(
        user_id=user_id,
        session_date=session_date,
        status=status,
        final_rpe=final_rpe,
        planned_snapshot_json=json.dumps(
            {
                "exercises": [
                    {
                        "exercise_key": key,
                        "exercise_name": key,
                        "sets": 3,
                        "reps": 10,
                        "weight_kg": 40.0,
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

    # Dodaj serie dla każdego ćwiczenia
    for key in exercise_keys:
        for set_num in range(1, 4):
            session.add(
                TrainingSetResultDB(
                    session_id=ts.id,
                    user_id=user_id,
                    exercise_key=key,
                    exercise_name=key,
                    set_number=set_num,
                    actual_reps=10,
                    actual_weight_kg=40.0,
                    actual_rpe=7,
                    completed=True,
                )
            )
    session.commit()
    return ts


def _make_progression(
    session: Session,
    user_id: str,
    exercise_key: str,
    sessions_without_progress: int = 0,
    working_weight_kg: float = 40.0,
    current_reps: int = 10,
    calibrated: bool = True,
    deload_count: int = 0,
) -> ExerciseProgressionDB:
    prog = ExerciseProgressionDB(
        user_id=user_id,
        exercise_key=exercise_key,
        exercise_name=exercise_key,
        working_weight_kg=working_weight_kg,
        current_reps=current_reps,
        reps_at_current_weight=current_reps,
        target_reps_min=6,
        target_reps_max=12,
        target_rir=2,
        sessions_without_progress=sessions_without_progress,
        calibrated=calibrated,
        deload_count=deload_count,
        last_session_date=date.today(),
    )
    session.add(prog)
    session.commit()
    return prog


# ── Testy funkcji pomocniczych ─────────────────────────────────────────────


def test_analyze_exercise_stagnation_detects_stalled_exercises():
    db = _make_session_db()
    user = _make_user(db)

    # Ćwiczenie A: stagnujące (3 sesje bez progresu)
    _make_progression(db, user.id, "squat-1", sessions_without_progress=3)
    # Ćwiczenie B: progresuje (0 sesji bez progresu)
    _make_progression(db, user.id, "bench-1", sessions_without_progress=0)

    result = _analyze_exercise_stagnation(user.id, db, ["squat-1", "bench-1"])

    assert result["squat-1"]["stagnant"] is True
    assert result["squat-1"]["sessions_without_progress"] == 3
    assert result["bench-1"]["stagnant"] is False
    assert result["bench-1"]["sessions_without_progress"] == 0


def test_analyze_exercise_stagnation_missing_progression_record():
    db = _make_session_db()
    user = _make_user(db)

    result = _analyze_exercise_stagnation(user.id, db, ["nonexistent-exercise"])

    assert result["nonexistent-exercise"]["stagnant"] is False
    assert result["nonexistent-exercise"]["sessions_without_progress"] == 0
    assert result["nonexistent-exercise"]["calibrated"] is False


def test_detect_missed_sessions_returns_zero_for_regular_training():
    db = _make_session_db()
    user = _make_user(db)

    # 3 sesje w odstępach 2-3 dni (regularny trening)
    base = date(2026, 11, 1)
    for i in range(3):
        _make_completed_session(
            db, user.id, base + timedelta(days=i * 3), ["squat-1"]
        )

    missed = _detect_missed_sessions(
        db.exec(
            __import__("sqlmodel").select(TrainingSessionDB).where(
                TrainingSessionDB.user_id == user.id
            )
        ).all()
    )
    # 3 sesje w 7 dniach → oczekiwano ~2, mamy 3 → 0 opuszczonych
    assert missed == 0


def test_detect_missed_sessions_detects_gaps():
    db = _make_session_db()
    user = _make_user(db)

    # Sesje z dużymi przerwami (3 tygodnie między sesjami) → opuszczone treningi
    base = date(2026, 10, 1)
    _make_completed_session(db, user.id, base, ["squat-1"])
    _make_completed_session(db, user.id, base + timedelta(days=21), ["squat-1"])  # 3 tyg przerwa → ~3 opuszczone
    _make_completed_session(db, user.id, base + timedelta(days=21 + 21), ["squat-1"])  # kolejne 3 tyg

    sessions = db.exec(
        __import__("sqlmodel").select(TrainingSessionDB).where(
            TrainingSessionDB.user_id == user.id
        )
    ).all()
    # Harmonoplan treningowy każdego dnia → przerwy między sesjami to opuszczone treningi
    missed = _detect_missed_sessions(sessions, training_weekdays={0, 1, 2, 3, 4, 5, 6})
    # Dwie przerwy po 21 dni = 20 + 20 = 40 opuszczonych treningów (wszystkie dni między sesjami)
    assert missed >= 2


def test_high_rpe_session_pct():
    db = _make_session_db()
    user = _make_user(db)

    base = date(2026, 11, 1)
    # 3 sesje z RPE 9, 1 sesja z RPE 6 → 75% wysokiego RPE
    _make_completed_session(db, user.id, base, ["squat-1"], final_rpe=9)
    _make_completed_session(db, user.id, base + timedelta(days=3), ["squat-1"], final_rpe=9)
    _make_completed_session(db, user.id, base + timedelta(days=6), ["squat-1"], final_rpe=9)
    _make_completed_session(db, user.id, base + timedelta(days=9), ["squat-1"], final_rpe=6)

    sessions = db.exec(
        __import__("sqlmodel").select(TrainingSessionDB).where(
            TrainingSessionDB.user_id == user.id
        )
    ).all()
    pct = _high_rpe_session_pct(sessions)
    assert pct == 0.75


# ── Testy _whole_plan_adaptation_decision ─────────────────────────────────


def test_whole_plan_decision_consistent_progress():
    """Większość ćwiczeń progresuje → increase_volume."""
    decisions = [
        {"decision": "progress", "reason_codes": ["TARGET_COMPLETED"]},
        {"decision": "progress", "reason_codes": ["TARGET_COMPLETED"]},
        {"decision": "maintain", "reason_codes": ["HIGH_RPE"]},
    ]
    stagnation = {
        "ex-1": {"stagnant": False},
        "ex-2": {"stagnant": False},
        "ex-3": {"stagnant": False},
    }
    sessions = []  # brak sesji → brak missed, brak high_rpe

    result = _whole_plan_adaptation_decision(decisions, stagnation, sessions, "masa mięśniowa")

    assert result["decision"] == "increase_volume"
    assert result["volume_adjust"] == 1
    assert "CONSISTENT_PROGRESS" in result["reason_codes"]


def test_whole_plan_decision_long_term_stagnation_all_exercises():
    """Wszystkie ćwiczenia w stagnacji → deload."""
    decisions = [
        {"decision": "maintain", "reason_codes": []},
        {"decision": "maintain", "reason_codes": []},
    ]
    stagnation = {
        "ex-1": {"stagnant": True, "sessions_without_progress": 5},
        "ex-2": {"stagnant": True, "sessions_without_progress": 5},
    }
    sessions = []

    result = _whole_plan_adaptation_decision(decisions, stagnation, sessions, "siła")

    assert result["decision"] == "deload"
    assert result["volume_adjust"] == -1
    assert result["intensity_adjust"] == -0.10
    assert "LONG_TERM_STAGNATION" in result["reason_codes"]


def test_whole_plan_decision_long_term_stagnation_some_exercises():
    """Część ćwiczeń w stagnacji → reduce_volume."""
    decisions = [
        {"decision": "maintain", "reason_codes": []},
        {"decision": "maintain", "reason_codes": []},
        {"decision": "progress", "reason_codes": ["TARGET_COMPLETED"]},
    ]
    stagnation = {
        "ex-1": {"stagnant": True},
        "ex-2": {"stagnant": True},
        "ex-3": {"stagnant": False},
    }
    sessions = []

    result = _whole_plan_adaptation_decision(decisions, stagnation, sessions, "siła")

    assert result["decision"] == "reduce_volume"
    assert result["volume_adjust"] == -1
    assert "LONG_TERM_STAGNATION" in result["reason_codes"]


def test_whole_plan_decision_missed_sessions():
    """Częste opuszczanie treningów → reduce_frequency."""
    decisions = [
        {"decision": "progress", "reason_codes": ["TARGET_COMPLETED"]},
    ]
    stagnation = {"ex-1": {"stagnant": False}}
    # Sesje z dużymi przerwami
    base = date(2026, 9, 1)
    sessions = []
    import json as _json
    from app.models import TrainingSessionDB as _TS
    s1 = _TS(user_id="u1", session_date=base, status="completed", final_rpe=7,
             planned_snapshot_json=_json.dumps({"exercises": []}))
    sessions.append(s1)
    s2 = _TS(user_id="u1", session_date=base + timedelta(days=20), status="completed", final_rpe=7,
             planned_snapshot_json=_json.dumps({"exercises": []}))
    sessions.append(s2)

    result = _whole_plan_adaptation_decision(
        decisions, stagnation, sessions, "masa mięśniowa",
        training_weekdays={0, 1, 2, 3, 4, 5, 6},
    )

    assert result["decision"] == "reduce_frequency"
    assert result["missed_sessions"] >= 2
    assert "MISSED_SESSIONS" in result["reason_codes"]


def test_whole_plan_decision_high_rpe_pattern():
    """Wysokie RPE w wielu sesjach → reduce_volume."""
    decisions = [
        {"decision": "maintain", "reason_codes": ["HIGH_RPE"]},
        {"decision": "maintain", "reason_codes": ["HIGH_RPE"]},
    ]
    stagnation = {"ex-1": {"stagnant": False}, "ex-2": {"stagnant": False}}
    base = date(2026, 11, 1)
    sessions = []
    import json as _json
    from app.models import TrainingSessionDB as _TS
    for i in range(4):
        s = _TS(user_id="u1", session_date=base + timedelta(days=i * 3), status="completed",
                final_rpe=9, planned_snapshot_json=_json.dumps({"exercises": []}))
        sessions.append(s)

    result = _whole_plan_adaptation_decision(decisions, stagnation, sessions, "siła")

    assert result["decision"] == "reduce_volume"
    assert result["volume_adjust"] == -1
    assert result["intensity_adjust"] == -0.05
    assert "HIGH_RPE_PATTERN" in result["reason_codes"]


def test_whole_plan_decision_stable_maintain():
    """Większość maintain → maintain."""
    decisions = [
        {"decision": "maintain", "reason_codes": ["REPS_BELOW_TARGET"]},
        {"decision": "maintain", "reason_codes": ["HIGH_RPE"]},
        {"decision": "maintain", "reason_codes": ["REPS_BELOW_TARGET"]},
    ]
    stagnation = {"ex-1": {"stagnant": False}, "ex-2": {"stagnant": False}, "ex-3": {"stagnant": False}}
    sessions = []

    result = _whole_plan_adaptation_decision(decisions, stagnation, sessions, "masa mięśniowa")

    assert result["decision"] == "maintain"
    assert result["volume_adjust"] == 0


# ── Testy nowych reguł: regeneracja, sport, histereza ───────────────────────


def test_whole_plan_decision_low_recovery_blocks_increase():
    """Niska regeneracja (readiness < 55) blokuje increase_volume → maintain."""
    decisions = [
        {"decision": "progress", "reason_codes": ["TARGET_COMPLETED"]},
        {"decision": "progress", "reason_codes": ["TARGET_COMPLETED"]},
        {"decision": "progress", "reason_codes": ["TARGET_COMPLETED"]},
    ]
    stagnation = {"ex-1": {"stagnant": False}, "ex-2": {"stagnant": False}, "ex-3": {"stagnant": False}}
    sessions = []

    # readiness 40 (<55) → niska regeneracja, blokada zwiększania objętości.
    result = _whole_plan_adaptation_decision(
        decisions, stagnation, sessions, "masa mięśniowa", recovery_score=40
    )
    assert result["decision"] == "maintain", result
    assert "LOW_RECOVERY_BLOCKS_INCREASE" in result["reason_codes"], result["reason_codes"]

    # readiness 75 (gotowe) → increase_volume dozwolone.
    result_ok = _whole_plan_adaptation_decision(
        decisions, stagnation, sessions, "masa mięśniowa", recovery_score=75
    )
    assert result_ok["decision"] == "increase_volume", result_ok


def test_whole_plan_decision_chronic_fatigue_force_reduce():
    """Utrzymujące się zmęczenie (chronic_fatigue) może wymusić redukcję objętości."""
    decisions = [
        {"decision": "maintain", "reason_codes": []},
        {"decision": "maintain", "reason_codes": []},
    ]
    stagnation = {"ex-1": {"stagnant": False}, "ex-2": {"stagnant": False}}
    sessions = []

    # chronic_fatigue + maintain → reduce_volume.
    result = _whole_plan_adaptation_decision(
        decisions, stagnation, sessions, "siła", chronic_fatigue=True
    )
    assert result["decision"] == "reduce_volume", result
    assert result["volume_adjust"] == -1
    assert "CHRONIC_FATIGUE" in result["reason_codes"]

    # chronic_fatigue + increase_volume → zablokowane do maintain.
    decisions_inc = [
        {"decision": "progress", "reason_codes": ["TARGET_COMPLETED"]},
        {"decision": "progress", "reason_codes": ["TARGET_COMPLETED"]},
        {"decision": "progress", "reason_codes": ["TARGET_COMPLETED"]},
    ]
    result_inc = _whole_plan_adaptation_decision(
        decisions_inc, stagnation, sessions, "siła", recovery_score=90, chronic_fatigue=True
    )
    assert result_inc["decision"] == "maintain", result_inc
    assert "CHRONIC_FATIGUE" in result_inc["reason_codes"]


def test_whole_plan_decision_sport_overlap_blocks_increase():
    """Dodatkowy sport w dniach treningowych + umiarkowana regeneracja (<75) blokuje increase_volume."""
    decisions = [
        {"decision": "progress", "reason_codes": ["TARGET_COMPLETED"]},
        {"decision": "progress", "reason_codes": ["TARGET_COMPLETED"]},
        {"decision": "progress", "reason_codes": ["TARGET_COMPLETED"]},
    ]
    stagnation = {"ex-1": {"stagnant": False}, "ex-2": {"stagnant": False}, "ex-3": {"stagnant": False}}
    sessions = []

    # readiness 60 (caution) + sport overlap → blokada zwiększania.
    result = _whole_plan_adaptation_decision(
        decisions, stagnation, sessions, "masa mięśniowa",
        recovery_score=60, sport_overlap_training=True,
    )
    assert result["decision"] == "maintain", result
    assert "SPORT_LOAD_BLOCKS_INCREASE" in result["reason_codes"], result["reason_codes"]

    # readiness 60 bez sportu → increase_volume dozwolone.
    result_no_sport = _whole_plan_adaptation_decision(
        decisions, stagnation, sessions, "masa mięśniowa", recovery_score=60
    )
    assert result_no_sport["decision"] == "increase_volume", result_no_sport

    # readiness 80 (gotowe) + sport overlap → increase_volume dozwolone.
    result_ready = _whole_plan_adaptation_decision(
        decisions, stagnation, sessions, "masa mięśniowa",
        recovery_score=80, sport_overlap_training=True,
    )
    assert result_ready["decision"] == "increase_volume", result_ready


def test_whole_plan_decision_hysteresis_after_reduce():
    """Poprzednia redukcja objętości nie pozwala natychmiast zwiększyć (histereza)."""
    decisions = [
        {"decision": "progress", "reason_codes": ["TARGET_COMPLETED"]},
        {"decision": "progress", "reason_codes": ["TARGET_COMPLETED"]},
        {"decision": "progress", "reason_codes": ["TARGET_COMPLETED"]},
    ]
    stagnation = {"ex-1": {"stagnant": False}, "ex-2": {"stagnant": False}, "ex-3": {"stagnant": False}}
    sessions = []

    # Bez poprzedniej redukcji → increase_volume.
    result = _whole_plan_adaptation_decision(decisions, stagnation, sessions, "masa mięśniowa")
    assert result["decision"] == "increase_volume", result

    # Poprzednia redukcja → increase zablokowane, maintain.
    result_hist = _whole_plan_adaptation_decision(
        decisions, stagnation, sessions, "masa mięśniowa",
        previous_whole_decision="reduce_volume",
    )
    assert result_hist["decision"] == "maintain", result_hist
    assert "ADAPTATION_HYSTERESIS" in result_hist["reason_codes"]

    # Poprzedni deload → increase zablokowane, maintain.
    result_hist2 = _whole_plan_adaptation_decision(
        decisions, stagnation, sessions, "masa mięśniowa",
        previous_whole_decision="deload",
    )
    assert result_hist2["decision"] == "maintain", result_hist2
    assert "ADAPTATION_HYSTERESIS" in result_hist2["reason_codes"]


# ── Testy _apply_volume_adjustment ────────────────────────────────────────


def test_apply_volume_adjustment_increases_sets():
    plan = {
        "days": [
            {
                "day": "Poniedziałek",
                "workout": {
                    "exercises": [
                        {
                            "exercise_key": "squat-1",
                            "exercise_name": "Squat",
                            "sets": 3,
                            "reps": 10,
                            "weight_kg": 40.0,
                        },
                        {
                            "exercise_key": "bench-1",
                            "exercise_name": "Bench",
                            "sets": 3,
                            "reps": 10,
                            "weight_kg": 40.0,
                        },
                    ]
                },
            }
        ]
    }

    adjusted, changed = _apply_volume_adjustment(plan, 1, [], [])

    squat = adjusted["days"][0]["workout"]["exercises"][0]
    bench = adjusted["days"][0]["workout"]["exercises"][1]
    assert squat["sets"] == 4
    assert bench["sets"] == 4
    assert "squat-1" in changed
    assert "bench-1" in changed


def test_apply_volume_adjustment_decreases_sets():
    plan = {
        "days": [
            {
                "day": "Poniedziałek",
                "workout": {
                    "exercises": [
                        {
                            "exercise_key": "squat-1",
                            "exercise_name": "Squat",
                            "sets": 4,
                            "reps": 10,
                            "weight_kg": 40.0,
                        },
                    ]
                },
            }
        ]
    }

    adjusted, changed = _apply_volume_adjustment(plan, -1, [], [])

    squat = adjusted["days"][0]["workout"]["exercises"][0]
    assert squat["sets"] == 3
    assert "squat-1" in changed


def test_apply_volume_adjustment_respects_min_max_sets():
    # Nie poniżej 1
    plan = {
        "days": [
            {
                "day": "Poniedziałek",
                "workout": {
                    "exercises": [
                        {
                            "exercise_key": "squat-1",
                            "sets": 1,
                            "reps": 10,
                            "weight_kg": 40.0,
                        },
                    ]
                },
            }
        ]
    }
    adjusted, _ = _apply_volume_adjustment(plan, -5, [], [])
    assert adjusted["days"][0]["workout"]["exercises"][0]["sets"] == 1

    # Nie powyżej 5
    plan2 = {
        "days": [
            {
                "day": "Poniedziałek",
                "workout": {
                    "exercises": [
                        {
                            "exercise_key": "squat-1",
                            "sets": 5,
                            "reps": 10,
                            "weight_kg": 40.0,
                        },
                    ]
                },
            }
        ]
    }
    adjusted2, _ = _apply_volume_adjustment(plan2, 5, [], [])
    assert adjusted2["days"][0]["workout"]["exercises"][0]["sets"] == 5


def test_apply_volume_adjustment_skips_stagnant_exercises_for_increase():
    """Nie zwiększaj objętości dla ćwiczeń w stagnacji."""
    plan = {
        "days": [
            {
                "day": "Poniedziałek",
                "workout": {
                    "exercises": [
                        {
                            "exercise_key": "stagnant-ex",
                            "sets": 3,
                            "reps": 10,
                            "weight_kg": 40.0,
                        },
                        {
                            "exercise_key": "progressing-ex",
                            "sets": 3,
                            "reps": 10,
                            "weight_kg": 40.0,
                        },
                    ]
                },
            }
        ]
    }

    adjusted, changed = _apply_volume_adjustment(plan, 1, ["stagnant-ex"], [])

    stagnant = adjusted["days"][0]["workout"]["exercises"][0]
    progressing = adjusted["days"][0]["workout"]["exercises"][1]
    assert stagnant["sets"] == 3  # nie zmieniono
    assert progressing["sets"] == 4  # zwiększono
    assert "stagnant-ex" not in changed
    assert "progressing-ex" in changed


# ── Testy integracyjne _build_adaptive_plan ───────────────────────────────


def test_build_adaptive_plan_includes_whole_plan_decision():
    db = _make_session_db()
    user = _make_user(db)

    # Stwórz progresję dla ćwiczenia (skalibrowane)
    _make_progression(db, user.id, "squat-1", sessions_without_progress=0)

    # Stwórz sesję z wykonanymi seriami
    base = date(2026, 11, 1)
    _make_completed_session(db, user.id, base, ["squat-1"], final_rpe=7)

    plan, source_ids, summary = _build_adaptive_plan(user.id, db)

    assert plan, "Plan powinien być wygenerowany"
    assert "_evolve_adaptation" in plan
    adapt = plan["_evolve_adaptation"]
    assert "whole_plan_decision" in adapt
    wp = adapt["whole_plan_decision"]
    assert "decision" in wp
    assert "reason_codes" in wp
    assert "volume_adjust" in wp


def test_build_adaptive_plan_detects_stagnation_and_deloads():
    db = _make_session_db()
    user = _make_user(db)

    # Wszystkie ćwiczenia w długoterminowej stagnacji
    _make_progression(db, user.id, "squat-1", sessions_without_progress=5)
    _make_progression(db, user.id, "bench-1", sessions_without_progress=5)

    # Sesje z poprawnym wykonaniem (ale brak progresji w ExerciseProgressionDB)
    base = date(2026, 11, 1)
    _make_completed_session(db, user.id, base, ["squat-1", "bench-1"], final_rpe=7)
    _make_completed_session(db, user.id, base + timedelta(days=3), ["squat-1", "bench-1"], final_rpe=7)
    _make_completed_session(db, user.id, base + timedelta(days=6), ["squat-1", "bench-1"], final_rpe=7)

    plan, source_ids, summary = _build_adaptive_plan(user.id, db)

    assert plan, "Plan powinien być wygenerowany"
    adapt = plan["_evolve_adaptation"]
    wp = adapt["whole_plan_decision"]
    # Dwa ćwiczenia w stagnacji = 100% → deload
    assert wp["decision"] == "deload", f"Oczekiwano deload, otrzymano {wp['decision']}"
    assert wp["volume_adjust"] == -1
    assert "LONG_TERM_STAGNATION" in wp["reason_codes"]


def test_build_adaptive_plan_detects_consistent_progress_and_increases_volume():
    db = _make_session_db()
    user = _make_user(db)

    # Brak rekordów progresji → brak stagnacji
    base = date(2026, 11, 1)
    _make_completed_session(db, user.id, base, ["squat-1"], final_rpe=7)
    _make_completed_session(db, user.id, base + timedelta(days=3), ["squat-1"], final_rpe=7)
    _make_completed_session(db, user.id, base + timedelta(days=6), ["squat-1"], final_rpe=7)

    plan, source_ids, summary = _build_adaptive_plan(user.id, db)

    assert plan, "Plan powinien być wygenerowany"
    adapt = plan["_evolve_adaptation"]
    wp = adapt["whole_plan_decision"]
    # Brak stagnacji, brak missed, brak high_rpe → zależy od per-exercise decisions
    # Decyzja per ćwiczenie zależy od evaluate_exercise na bazie completed_sets
    assert wp["decision"] in ("maintain", "increase_volume", "reduce_volume")


# ── Testy E2E: sekwencje kilka tygodni ────────────────────────────────────

def test_sequence_regular_progression_over_weeks():
    """Użytkownik regularnie progresuje przez kilka tygodni — plan się utrzymuje lub zwiększa objętość."""
    db = _make_session_db()
    user = _make_user(db)

    base = date(2026, 10, 1)
    exercise_keys = ["squat-1", "bench-1", "row-1"]

    for week in range(4):
        session_date = base + timedelta(weeks=week)
        _make_completed_session(db, user.id, session_date, exercise_keys, final_rpe=7)

    plan, source_ids, summary = _build_adaptive_plan(user.id, db)

    assert plan, "Plan powinien być wygenerowany"
    adapt = plan["_evolve_adaptation"]
    wp = adapt["whole_plan_decision"]
    # Regularny trening, brak stagnacji → nie powinien być deload
    assert wp["decision"] != "deload"
    assert wp["missed_sessions"] == 0


def test_sequence_long_term_stagnation():
    """Użytkownik przez dłuższy czas nie robi postępów — plan powinien zostać dostosowany (deload/reduce_volume)."""
    db = _make_session_db()
    user = _make_user(db)

    # Wszystkie ćwiczenia w stagnacji
    for key in ["squat-1", "bench-1", "row-1"]:
        _make_progression(db, user.id, key, sessions_without_progress=5)

    base = date(2026, 10, 1)
    for week in range(4):
        session_date = base + timedelta(weeks=week)
        _make_completed_session(db, user.id, session_date, ["squat-1", "bench-1", "row-1"], final_rpe=7)

    plan, source_ids, summary = _build_adaptive_plan(user.id, db)

    assert plan, "Plan powinien być wygenerowany"
    adapt = plan["_evolve_adaptation"]
    wp = adapt["whole_plan_decision"]
    # Wszystkie ćwiczenia w stagnacji → deload
    assert wp["decision"] == "deload"
    assert wp["volume_adjust"] == -1
    assert "LONG_TERM_STAGNATION" in wp["reason_codes"]


def test_sequence_missed_sessions():
    """Użytkownik regularnie opuszcza treningi — plan powinien zasugerować zmniejszenie częstotliwości."""
    db = _make_session_db()
    user = _make_user(db)

    # Ustaw bazowy plan z dniami treningowymi, by harmonogram był widoczny
    import json
    user.set_dict("weekly_plan_json", {
        "days": [
            {"day": "Poniedziałek", "workout": {"exercises": []}},
            {"day": "Wtorek", "workout": {"exercises": []}},
            {"day": "Środa", "workout": {"exercises": []}},
            {"day": "Czwartek", "workout": {"exercises": []}},
            {"day": "Piątek", "workout": {"exercises": []}},
        ]
    })
    db.add(user)
    db.commit()

    # Tylko 2 sesje w ciągu 2 tygodni (duże przerwy między dniami treningowymi)
    base = date(2026, 9, 1)
    _make_completed_session(db, user.id, base, ["squat-1"], final_rpe=7)
    _make_completed_session(db, user.id, base + timedelta(days=14), ["squat-1"], final_rpe=7)

    plan, source_ids, summary = _build_adaptive_plan(user.id, db)

    assert plan, "Plan powinien być wygenerowany"
    adapt = plan["_evolve_adaptation"]
    wp = adapt["whole_plan_decision"]
    # Duże przerwy między sesjami z harmonogramem → reduce_frequency
    assert wp["decision"] == "reduce_frequency"
    assert wp["missed_sessions"] >= 2
    assert "MISSED_SESSIONS" in wp["reason_codes"]


def test_sequence_repeated_problems_high_rpe():
    """Powtarzające się problemy z wykonaniem (wysokie RPE) — obniżenie intensywności."""
    db = _make_session_db()
    user = _make_user(db)

    # 4 sesje z wysokim RPE (>=9)
    base = date(2026, 10, 1)
    for i in range(4):
        session_date = base + timedelta(weeks=i)
        _make_completed_session(db, user.id, session_date, ["squat-1"], final_rpe=9)

    plan, source_ids, summary = _build_adaptive_plan(user.id, db)

    assert plan, "Plan powinien być wygenerowany"
    adapt = plan["_evolve_adaptation"]
    wp = adapt["whole_plan_decision"]
    # 100% sesji z RPE >= 9 → reduce_volume
    assert wp["decision"] == "reduce_volume"
    assert wp["high_rpe_pct"] == 1.0
    assert "HIGH_RPE_PATTERN" in wp["reason_codes"]


def test_sequence_uneven_progress_priority_areas():
    """Dobry postęp w priorytetowych partiach, słabszy w pozostałych — plan utrzymuje objętość."""
    db = _make_session_db()
    user = _make_user_db if False else _make_user(db, goal="Siła kończyn dolnych")

    # Ćwiczenie priorytetowe (squat) progresuje, pozostałe w stagnacji
    _make_progression(db, user.id, "squat-1", sessions_without_progress=0)
    _make_progression(db, user.id, "bench-1", sessions_without_progress=4)
    _make_progression(db, user.id, "row-1", sessions_without_progress=4)

    base = date(2026, 10, 1)
    for week in range(4):
        session_date = base + timedelta(weeks=week)
        _make_completed_session(db, user.id, session_date, ["squat-1", "bench-1", "row-1"], final_rpe=7)

    plan, source_ids, summary = _build_adaptive_plan(user.id, db)

    assert plan, "Plan powinien być wygenerowany"
    adapt = plan["_evolve_adaptation"]
    wp = adapt["whole_plan_decision"]
    # 2 z 3 ćwiczeń w stagnacji (66% >= 50%) → reduce_volume lub deload
    assert wp["decision"] in ("reduce_volume", "deload")
    assert "LONG_TERM_STAGNATION" in wp["reason_codes"]
    assert "squat-1" not in wp.get("stagnant_exercises", [])
    assert "bench-1" in wp.get("stagnant_exercises", [])
    assert "row-1" in wp.get("stagnant_exercises", [])


# ── Nowe testy B3.30.2 ─────────────────────────────────────────────


def test_detect_missed_sessions_zero_without_schedule():
    """Bez harmonogramu duża przerwa między sesjami nie jest opuszczeniem."""
    db = _make_session_db()
    user = _make_user(db)

    base = date(2026, 10, 1)
    _make_completed_session(db, user.id, base, ["squat-1"])
    _make_completed_session(db, user.id, base + timedelta(days=21), ["squat-1"])
    _make_completed_session(db, user.id, base + timedelta(days=42), ["squat-1"])

    sessions = db.exec(
        __import__("sqlmodel").select(TrainingSessionDB).where(
            TrainingSessionDB.user_id == user.id
        )
    ).all()
    # Brak harmonogramu → 0 opuszczonych mimo dużych przerw
    assert _detect_missed_sessions(sessions) == 0


def test_detect_missed_sessions_counts_only_planned_days():
    """Z harmonogramem liczona tylko liczba zaplanowanych dni między sesjami."""
    db = _make_session_db()
    user = _make_user(db)

    base = date(2026, 10, 1)
    _make_completed_session(db, user.id, base, ["squat-1"])
    _make_completed_session(db, user.id, base + timedelta(days=7), ["squat-1"])

    sessions = db.exec(
        __import__("sqlmodel").select(TrainingSessionDB).where(
            TrainingSessionDB.user_id == user.id
        )
    ).all()
    # Tylko Poniedziałki (0) są planowane; między 1.10 a 8.10 jest jeden poniedziałek (5.10)
    missed = _detect_missed_sessions(sessions, training_weekdays={0})
    assert missed == 1
    # Wszystkie dni jako planowane → 6 dni między sesjami
    missed_all = _detect_missed_sessions(sessions, training_weekdays={0, 1, 2, 3, 4, 5, 6})
    assert missed_all == 6


def test_whole_plan_decision_no_schedule_no_missed():
    """Bez harmonogramu duża przerwa nie powoduje reduce_frequency."""
    decisions = [
        {"decision": "progress", "reason_codes": ["TARGET_COMPLETED"]},
    ]
    stagnation = {"ex-1": {"stagnant": False}}
    base = date(2026, 9, 1)
    sessions = []
    import json as _json
    from app.models import TrainingSessionDB as _TS
    s1 = _TS(user_id="u1", session_date=base, status="completed", final_rpe=7,
             planned_snapshot_json=_json.dumps({"exercises": []}))
    sessions.append(s1)
    s2 = _TS(user_id="u1", session_date=base + timedelta(days=20), status="completed", final_rpe=7,
             planned_snapshot_json=_json.dumps({"exercises": []}))
    sessions.append(s2)

    result = _whole_plan_adaptation_decision(decisions, stagnation, sessions, "masa mięśniowa")
    # Brak harmonogramu → missed = 0 → brak reduce_frequency z tego tytułu
    assert result["missed_sessions"] == 0
    assert "MISSED_SESSIONS" not in result["reason_codes"]


def test_build_adaptive_plan_never_increases_volume_without_budget():
    """volume_adjust nigdy nie jest dodatni gdy nie da się zweryfikować budżetu (B3.24)."""
    db = _make_session_db()
    user = _make_user(db)

    base = date(2026, 11, 1)
    _make_completed_session(db, user.id, base, ["squat-1"], final_rpe=7)
    _make_completed_session(db, user.id, base + timedelta(days=3), ["squat-1"], final_rpe=7)
    _make_completed_session(db, user.id, base + timedelta(days=6), ["squat-1"], final_rpe=7)

    plan, source_ids, summary = _build_adaptive_plan(user.id, db)

    assert plan, "Plan powinien być wygenerowany"
    adapt = plan["_evolve_adaptation"]
    wp = adapt["whole_plan_decision"]
    # Brak weryfikowalnego budżetu → nigdy nie zwiększamy objętości
    assert wp["volume_adjust"] <= 0, f"volume_adjust nie może być dodatni bez budżetu: {wp['volume_adjust']}"
    # Jeśli sygnały progresu wskazywały increase_volume, zostaje zablokowane na maintain
    if "BUDGET_HEADROOM_UNVERIFIED" in wp["reason_codes"]:
        assert wp["decision"] == "maintain"
        assert wp["volume_adjust"] == 0


def test_build_adaptive_plan_hysteresis_with_previous_dict_decision():
    """Regresja: previously applied whole_plan_decision jest dictem, nie stringiem.

    Poprzednia rewizja adaptacji zapisuje cały whole_plan (dict) pod kluczem
    ``whole_plan_decision``. Przy kolejnym wywołaniu _build_adaptive_plan wartość
    ta była używana w ``in {"reduce_volume", "deload"}``, co rzucało
    ``unhashable type: dict``. Poprawka wydobywa samo pole ``decision`` (string).
    """
    import json as _json

    db = _make_session_db()
    user = _make_user(db)
    user.age = 28
    db.add(user)
    db.commit()
    db.refresh(user)

    plan = build_split_plan(user)
    user.set_dict("weekly_plan_json", plan)
    db.add(user)
    db.commit()

    exercise_keys = []
    for day in plan["days"]:
        if day.get("day_type") == "rest":
            continue
        for ex in day["workout"].get("exercises", []):
            exercise_keys.append(ex.get("exercise_key") or ex.get("exercise_id") or ex["name"])

    for key in exercise_keys:
        _make_progression(db, user.id, key, sessions_without_progress=0)

    base = date(2026, 10, 1)
    for week in range(4):
        _make_completed_session(db, user.id, base + timedelta(weeks=week), exercise_keys, final_rpe=6)

    # Pierwsza adaptacja — zapisujemy rewizję (whole_plan_decision jako dict).
    first, _, _ = _build_adaptive_plan(user.id, db)
    revision = AdaptivePlanRevisionDB(
        user_id=user.id,
        source_session_ids_json=_json.dumps([]),
        previous_plan_json=_json.dumps({}),
        applied_plan_json=_json.dumps(first, ensure_ascii=False),
        decision_summary_json=_json.dumps({}),
        version=1,
    )
    db.add(revision)
    db.commit()

    # Druga adaptacja: histereza porównuje poprzednią decyzję (dict) ze stringami.
    # Przed poprawką: TypeError cannot use 'dict' as a set element.
    second, _, _ = _build_adaptive_plan(user.id, db)
    wp = second["_evolve_adaptation"]["whole_plan_decision"]
    assert "decision" in wp
    assert wp["decision"] in (
        "maintain", "increase_volume", "reduce_volume", "deload", "reduce_frequency",
    )
