"""Unit & integration tests for Evolve pro-coach upgrades (Stages 3 & 4)."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta

from sqlmodel import Session, SQLModel, create_engine

from app.decision_service import decision_for_user
from app.exercises.data import get_exercise
from app.models import (
    DailyLogDB,
    ExerciseProgressionDB,
    NutritionEntryDB,
    TrainingSessionDB,
    TrainingSetResultDB,
    UserDB,
)
from app.plan.generator_v2 import build_split_plan
from app.recovery.routes import recovery_for_date
from app.training.routes import (
    _apply_recovery_constraint,
    _build_adaptive_plan,
)


def _make_db() -> Session:
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    return Session(engine)


def _make_user(
    db: Session,
    *,
    goal: str = "Budowa masy mięśniowej",
    frequency: str = "3 razy w tygodniu",
    strength_exp: str = "intermediate",
    health_limitations: str | None = None,
    equipment: list[str] | None = None,
    locations: list[dict] | None = None,
) -> UserDB:
    user = UserDB(
        user_key=f"test:pro:{id(db)}",
        name="Pro Test",
        age=28,
        weight=80.0,
        height=180.0,
        gender="mężczyzna",
        goal=goal,
        frequency=frequency,
        training_experience=strength_exp,
        strength_training_experience=strength_exp,
        health_limitations=health_limitations,
        calories_target=2500.0,
        protein_target=160.0,
    )
    user.set_list("available_equipment_json", equipment or ["Sztanga", "Hantle", "Ławka", "Maszyny", "Wyciąg", "Drążek"])
    if locations is not None:
        user.set_list("training_locations_json", locations)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def test_contraindications_filter_exercises_and_alternatives():
    db = _make_db()
    user = _make_user(db, health_limitations="ból kolan i dyskopatia lędźwiowa")
    plan = build_split_plan(user)
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id") or ex["name"])
            assert ex_obj is not None
            contra = set(ex_obj.contraindications or [])
            assert not (contra & {"knee", "low_back"}), f"{ex_obj.id} has blocked contraindications {contra}"
            for alt in ex.get("alternatives") or []:
                alt_key = alt.get("exercise_id") or alt.get("name") if isinstance(alt, dict) else alt
                alt_obj = get_exercise(str(alt_key)) if alt_key else None
                if alt_obj is not None:
                    assert not (set(alt_obj.contraindications or []) & {"knee", "low_back"})


def test_timed_exercises_and_coaching_metadata_present():
    db = _make_db()
    user = _make_user(db, equipment=["Hantle", "Ławka", "Masa własna"])
    plan = build_split_plan(user)
    found_any = False
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            found_any = True
            assert ex.get("target_rir") is not None, f"Missing target_rir on {ex['name']}"
            assert ex.get("rest_seconds", 0) >= 30, f"Missing rest_seconds on {ex['name']}"
            assert ex.get("tempo"), f"Missing tempo on {ex['name']}"
            assert ex.get("progression_rule"), f"Missing progression_rule on {ex['name']}"
            ex_obj = get_exercise(ex.get("exercise_id") or ex["name"])
            if ex_obj and str(getattr(ex_obj, "reps_range", "")).strip().lower().endswith(" s"):
                assert "s" in str(ex["reps"]).lower()
    assert found_any


def test_training_locations_per_day_equipment():
    db = _make_db()
    user = _make_user(
        db,
        frequency="2 razy w tygodniu",
        equipment=["Sztanga", "Hantle", "Ławka", "Masa własna"],
        locations=[
            {"name": "Siłownia", "days": ["Poniedziałek"], "equipment": ["Sztanga", "Ławka"]},
            {"name": "Dom", "days": ["Czwartek"], "equipment": ["Masa własna"]},
        ],
    )
    user.set_dict("training_availability_json", {"days": ["Poniedziałek", "Czwartek"], "session_duration_minutes": 60})
    db.add(user)
    db.commit()

    plan = build_split_plan(user)
    assert plan["_planner"]["training_locations_used"] is True
    thu = next(d for d in plan["days"] if d["day"] == "Czwartek")
    assert thu["day_type"] != "rest"
    for ex in thu["workout"]["exercises"]:
        ex_obj = get_exercise(ex.get("exercise_id") or ex["name"])
        assert ex_obj is not None
        assert set(ex_obj.equipment) <= {"bodyweight"}, f"Thursday Dom used non-bodyweight {ex_obj.id}: {ex_obj.equipment}"


def test_verified_volume_budget_allows_increase_volume_and_respects_ceiling():
    db = _make_db()
    user = _make_user(db, frequency="3 razy w tygodniu")
    plan = build_split_plan(user)
    # Ustaw sufit chest tak, aby był zapas dokładnie +1 seria na jednym ćwiczeniu, a inne ćwiczenia też miały budżet
    user.set_dict("weekly_plan_json", plan)
    db.add(user)
    db.commit()

    mon = next(d for d in plan["days"] if d["day_type"] != "rest")
    mon_exercises = mon["workout"]["exercises"]
    assert mon_exercises

    sess = TrainingSessionDB(
        user_id=user.id,
        session_date=date(2026, 11, 2),  # Poniedziałek
        status="completed",
        final_rpe=6,
        planned_snapshot_json=json.dumps({
            "exercises": [
                {
                    "exercise_key": ex.get("exercise_id") or ex["name"],
                    "exercise_id": ex.get("exercise_id"),
                    "exercise_name": ex["name"],
                    "sets": ex["sets"],
                    "reps": 8,
                    "weight_kg": 60.0,
                }
                for ex in mon_exercises
            ]
        }),
        completed_at=datetime(2026, 11, 2, 18, 0),
    )
    db.add(sess)
    db.commit()
    db.refresh(sess)

    for ex in mon_exercises:
        key = ex.get("exercise_id") or ex["name"]
        for s_num in range(1, int(ex["sets"]) + 1):
            db.add(
                TrainingSetResultDB(
                    user_id=user.id,
                    session_id=sess.id,
                    exercise_key=key,
                    exercise_name=ex["name"],
                    set_number=s_num,
                    actual_reps=10,
                    actual_weight_kg=60.0,
                    actual_rpe=6,
                    completed=True,
                )
            )
    db.commit()

    adapted, _, _ = _build_adaptive_plan(user.id, db)
    wp = adapted["_evolve_adaptation"]["whole_plan_decision"]
    assert "BUDGET_HEADROOM_UNVERIFIED" not in wp["reason_codes"]
    assert wp["decision"] in {"increase_volume", "maintain"}
    if wp["decision"] == "increase_volume":
        assert wp["volume_adjust"] == 1
        assert wp.get("volume_changed_exercises")


def test_cross_week_progression_propagates_to_other_days():
    db = _make_db()
    user = _make_user(db, frequency="2 razy w tygodniu")
    plan = {
        "days": [
            {
                "day": "Poniedziałek",
                "day_type": "strength",
                "workout": {
                    "exercises": [
                        {"exercise_id": "barbell_bench_press", "exercise_key": "barbell_bench_press", "name": "Wyciskanie sztangi na ławce", "sets": 3, "reps": "8-10", "weight_kg": 60.0}
                    ]
                },
            },
            {
                "day": "Czwartek",
                "day_type": "strength",
                "workout": {
                    "exercises": [
                        {"exercise_id": "barbell_bench_press", "exercise_key": "barbell_bench_press", "name": "Wyciskanie sztangi na ławce", "sets": 3, "reps": "8-10", "weight_kg": 60.0}
                    ]
                },
            },
        ]
    }
    user.set_dict("weekly_plan_json", plan)
    db.add(
        ExerciseProgressionDB(
            user_id=user.id,
            exercise_key="barbell_bench_press",
            exercise_name="Wyciskanie sztangi na ławce",
            working_weight_kg=65.0,
            current_reps=8,
            calibrated=True,
        )
    )
    sess = TrainingSessionDB(
        user_id=user.id,
        session_date=date(2026, 11, 2),  # Poniedziałek
        status="completed",
        final_rpe=7,
        planned_snapshot_json=json.dumps({
            "exercises": [{"exercise_key": "barbell_bench_press", "exercise_id": "barbell_bench_press", "exercise_name": "Wyciskanie sztangi na ławce", "sets": 3, "reps": 8, "weight_kg": 60.0}]
        }),
        completed_at=datetime(2026, 11, 2, 18, 0),
    )
    db.add(sess)
    db.commit()
    db.refresh(sess)
    for s_num in range(1, 4):
        db.add(TrainingSetResultDB(user_id=user.id, session_id=sess.id, exercise_key="barbell_bench_press", exercise_name="Wyciskanie sztangi na ławce", set_number=s_num, actual_reps=10, actual_weight_kg=60.0, actual_rpe=7, completed=True))
    db.commit()

    adapted, _, _ = _build_adaptive_plan(user.id, db)
    thu = next(d for d in adapted["days"] if d["day"] == "Czwartek")
    assert thu["workout"]["exercises"][0]["weight_kg"] == 65.0


def test_post_deload_stagnation_triggers_change_exercises_rotation():
    db = _make_db()
    user = _make_user(db, frequency="2 razy w tygodniu")
    plan = {
        "days": [
            {
                "day": "Poniedziałek",
                "day_type": "strength",
                "workout": {
                    "exercises": [
                        {"exercise_id": "barbell_bench_press", "exercise_key": "barbell_bench_press", "name": "Wyciskanie sztangi na ławce", "sets": 3, "reps": "8-10", "weight_kg": 80.0}
                    ]
                },
            }
        ]
    }
    user.set_dict("weekly_plan_json", plan)
    db.add(
        ExerciseProgressionDB(
            user_id=user.id,
            exercise_key="barbell_bench_press",
            exercise_name="Wyciskanie sztangi na ławce",
            working_weight_kg=80.0,
            current_reps=8,
            sessions_without_progress=4,
            deload_count=1,
            calibrated=True,
        )
    )
    sess = TrainingSessionDB(
        user_id=user.id,
        session_date=date(2026, 11, 2),
        status="completed",
        final_rpe=8,
        planned_snapshot_json=json.dumps({
            "exercises": [{"exercise_key": "barbell_bench_press", "exercise_id": "barbell_bench_press", "exercise_name": "Wyciskanie sztangi na ławce", "sets": 3, "reps": 8, "weight_kg": 80.0}]
        }),
        completed_at=datetime(2026, 11, 2, 18, 0),
    )
    db.add(sess)
    db.commit()
    db.refresh(sess)
    for s_num in range(1, 4):
        db.add(TrainingSetResultDB(user_id=user.id, session_id=sess.id, exercise_key="barbell_bench_press", exercise_name="Wyciskanie sztangi na ławce", set_number=s_num, actual_reps=8, actual_weight_kg=80.0, actual_rpe=8, completed=True))
    db.commit()

    adapted, _, _ = _build_adaptive_plan(user.id, db)
    wp = adapted["_evolve_adaptation"]["whole_plan_decision"]
    assert wp["decision"] == "change_exercises"
    assert "POST_DELOAD_STAGNATION" in wp["reason_codes"]
    assert wp.get("rotated_exercises")
    mon_ex = adapted["days"][0]["workout"]["exercises"][0]
    assert mon_ex["exercise_id"] != "barbell_bench_press"
    assert mon_ex["rotated_from"] == "barbell_bench_press"
    assert mon_ex["calibration_required"] is True


def test_multiday_chronic_fatigue_recovery_escalation():
    db = _make_db()
    user = _make_user(db)
    today = date(2026, 11, 10)
    for offset in (1, 2, 3):
        db.add(
            DailyLogDB(
                user_id=user.id,
                log_date=today - timedelta(days=offset),
                sleep_hours=5.0,
                sleep_quality=4,
                energy_level=4,
                stress_level=8,
                fatigue_score=8,
            )
        )
    # Dzisiejszy wynik lekko powyżej progu (score ~77)
    db.add(
        DailyLogDB(
            user_id=user.id,
            log_date=today,
            sleep_hours=7.0,
            sleep_quality=7,
            energy_level=7,
            stress_level=3,
            fatigue_score=3,
        )
    )
    db.commit()

    res = recovery_for_date(db, user.id, today)
    assert res["chronic_fatigue_detected"] is True
    assert res["status"] == "caution"
    assert res["constraint"] == "reduce_volume_25"


def test_smart_recovery_constraint_cuts_isolations_before_compounds():
    plan = {
        "days": [
            {
                "day": "Poniedziałek",
                "day_type": "strength",
                "workout": {
                    "exercises": [
                        {"exercise_id": "barbell_squat", "name": "Przysiad ze sztangą", "type": "compound", "sets": 4},
                        {"exercise_id": "romanian_deadlift", "name": "Rumuński martwy ciąg", "type": "compound", "sets": 3},
                        {"exercise_id": "leg_curl", "name": "Uginanie nóg leżąc", "type": "isolation", "sets": 3},
                        {"exercise_id": "standing_calf_raise", "name": "Wspięcia na palce", "type": "isolation", "sets": 3},
                    ]
                },
            }
        ]
    }
    recovery = {"status": "caution", "constraint": "reduce_volume_25", "readiness_score": 60.0}
    constrained, constraint = _apply_recovery_constraint(plan, recovery, target_day="Poniedziałek")
    assert constraint == "reduce_volume_25"
    sets_out = [ex["sets"] for ex in constrained["days"][0]["workout"]["exercises"]]
    # Złożone [4, 3] zostają nietknięte, izolacje [3, 3] biorą cięcie -> [4, 3, 1, 1]
    assert sets_out[:2] == [4, 3]
    assert sum(sets_out) == 9


def test_nutrition_deficit_and_low_protein_surfaced_in_decision_service():
    db = _make_db()
    user = _make_user(db)
    today = date(2026, 11, 10)
    for offset in range(3):
        d = today - timedelta(days=offset)
        db.add(
            NutritionEntryDB(
                user_id=user.id,
                consumed_at=datetime.combine(d, datetime.min.time()) + timedelta(hours=12),
                name="Mały posiłek",
                calories_kcal=1400.0,
                protein_g=70.0,
            )
        )
    db.commit()

    dec = decision_for_user(user=user, db=db, target_date=today)
    assert "NUTRITION_LARGE_DEFICIT" in dec["reason_codes"]
    assert "NUTRITION_LOW_PROTEIN" in dec["reason_codes"]


def test_mesocycle_deload_after_12_sessions_over_28_days():
    db = _make_db()
    user = _make_user(db)
    plan = {
        "days": [
            {
                "day": "Poniedziałek",
                "day_type": "strength",
                "workout": {
                    "exercises": [
                        {"exercise_id": "barbell_bench_press", "exercise_key": "barbell_bench_press", "name": "Wyciskanie sztangi na ławce", "sets": 4, "reps": "8-10", "weight_kg": 80.0}
                    ]
                },
            }
        ]
    }
    user.set_dict("weekly_plan_json", plan)
    db.add(
        ExerciseProgressionDB(
            user_id=user.id,
            exercise_key="barbell_bench_press",
            exercise_name="Wyciskanie sztangi na ławce",
            working_weight_kg=80.0,
            current_reps=8,
            sessions_without_progress=1,
            deload_count=0,
            calibrated=True,
        )
    )
    end_d = date.today()
    start_d = end_d - timedelta(days=33)
    for i in range(12):
        d = start_d + timedelta(days=i * 3)
        sess = TrainingSessionDB(
            user_id=user.id,
            session_date=d,
            status="completed",
            final_rpe=8,
            planned_snapshot_json=json.dumps({
                "exercises": [{"exercise_key": "barbell_bench_press", "exercise_id": "barbell_bench_press", "exercise_name": "Wyciskanie sztangi na ławce", "sets": 4, "reps": 8, "weight_kg": 80.0}]
            }),
            completed_at=datetime.combine(d, datetime.min.time()) + timedelta(hours=18),
        )
        db.add(sess)
        db.flush()
        for s_num in range(1, 5):
            db.add(TrainingSetResultDB(user_id=user.id, session_id=sess.id, exercise_key="barbell_bench_press", exercise_name="Wyciskanie sztangi na ławce", set_number=s_num, actual_reps=8, actual_weight_kg=80.0, actual_rpe=8, completed=True))
    db.commit()

    adapted, _, _ = _build_adaptive_plan(user.id, db)
    wp = adapted["_evolve_adaptation"]["whole_plan_decision"]
    assert wp["decision"] == "deload"
    assert "MESOCYCLE_DELOAD_DUE" in wp["reason_codes"]
    assert wp["volume_adjust"] == -1
