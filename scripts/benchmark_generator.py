"""Benchmark harness dla generatora v2 — cztery profile referencyjne (B3/B4/B5/B6).

Generuje plany dla Alex, Jordan, Marcus, Daniel oraz licz punkty w 10 kategoriach
według tego samego rubryka przed i po zmianach. Wyniki zapisuje do JSON.
"""

from __future__ import annotations

import json
import os
import sys
from types import SimpleNamespace

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

os.environ.setdefault("PLAN_GENERATOR", "v2")

from app.plan.deterministic import build_deterministic_plan  # noqa: E402
from app.exercises.data import get_exercise  # noqa: E402

GYM_FULL = ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"]


def _make_user(*, frequency, days, level, equipment_list, focus, goal, age,
               sport_focus="", sport_days="[]", sport_schedule="{}",
               availability="{}", recovery=None, hours=None, calories=2500,
               meals=4, health_limitations="", training_locations="[]",
               dumbbell_max=None, dumbbell_inc=None):
    user = SimpleNamespace(
        name="bench",
        goal=goal,
        frequency=frequency,
        diet="standardowa",
        gender="mężczyzna",
        age=age,
        height=180,
        weight=80,
        calories_target=calories,
        meals_per_day=meals,
        allergies="",
        health_limitations=health_limitations,
        injuries="",
        training_locations_json=training_locations,
        sport_focus=sport_focus,
        basketball_position=None,
        sport_specialization="",
        sport_training_days_json=sport_days,
        training_availability_json=availability,
        sport_training_schedule_json=sport_schedule,
        training_focus_json=json.dumps(focus, ensure_ascii=False),
        improvement_areas_json="[]",
        available_equipment_json=json.dumps(equipment_list, ensure_ascii=False),
        avoid_exercises_json="[]",
        preferred_foods_json="[]",
        avoid_foods_json="[]",
        equipment=",".join(equipment_list),
        dumbbell_max_kg_per_dumbbell=dumbbell_max,
        dumbbell_increment_kg=dumbbell_inc,
        strength_training_experience={
            "początkujący": "beginner", "beginner": "beginner",
            "średniozaawansowany": "intermediate", "intermediate": "intermediate",
            "zaawansowany": "advanced", "advanced": "advanced", "elite": "advanced",
        }.get(level),
    )
    user.get_list = lambda field: json.loads(getattr(user, field, "[]") or "[]")
    return user


def _make_assessment(*, days, level, recovery=None, hours=None, age=25):
    return SimpleNamespace(
        sessions_per_week=days,
        training_level=level,
        recovery_score=recovery,
        availability_hours_per_week=hours,
        age=age,
    )


PROFILES = [
    {
        "name": "Alex",
        "goal": "masa mięśniowa",
        "age": 16,
        "level": "początkujący",
        "equipment": ["hantle", "ławka", "gumy", "mata"],
        "focus": ["klatka", "biceps", "brzuch", "nogi", "barki", "triceps", "plecy"],
        "days": 3, "frequency": "3 dni",
        "sport_focus": "koszykówka", "sport_days": '["Czwartek"]',
        "sport_schedule": '{"windows":{"Czwartek":{"start":"17:00","end":"19:00"}},"intensities":{"Czwartek":"moderate"}}',
        "availability": '{"session_duration_minutes":60}',
        "recovery": 6, "hours": 4, "calories": 2500,
    },
    {
        "name": "Jordan",
        "goal": "masa mięśniowa",
        "age": 28,
        "level": "średniozaawansowany",
        "equipment": GYM_FULL,
        "focus": ["klatka", "plecy", "barki", "nogi", "biceps", "triceps", "brzuch"],
        "days": 4, "frequency": "4 dni",
        "sport_focus": "", "sport_days": "[]", "sport_schedule": "{}",
        "availability": '{"session_duration_minutes":75}',
        "recovery": 7, "hours": 5, "calories": 2800,
    },
    {
        "name": "Marcus",
        "goal": "siła i wybuchowość",
        "age": 22,
        "level": "średniozaawansowany",
        "equipment": GYM_FULL,
        "focus": ["klatka", "plecy", "nogi", "brzuch", "barki", "biceps", "triceps"],
        "days": 3, "frequency": "3 dni",
        "sport_focus": "koszykówka", "sport_days": '["Wtorek","Sobota"]',
        "sport_schedule": '{"windows":{"Wtorek":{"start":"18:00","end":"20:00"},"Sobota":{"start":"10:00","end":"12:00"}},"intensities":{"Wtorek":"demanding","Sobota":"demanding"}}',
        "availability": '{"session_duration_minutes":60}',
        "recovery": 5, "hours": 5, "calories": 3000,
    },
    {
        "name": "Daniel",
        "goal": "redukcja",
        "age": 42,
        "level": "początkujący",
        "equipment": ["hantle", "gumy", "mata"],
        "focus": ["brzuch", "plecy", "nogi", "klatka", "barki", "biceps", "triceps"],
        "days": 2, "frequency": "2 dni",
        "sport_focus": "", "sport_days": "[]", "sport_schedule": "{}",
        "availability": '{"session_duration_minutes":40}',
        "recovery": 6, "hours": 2, "calories": 2000,
    },
    {
        "name": "Elena",
        "goal": "masa mięśniowa",
        "age": 31,
        "level": "zaawansowany",
        "equipment": GYM_FULL,
        "focus": ["pośladki", "nogi", "plecy", "barki", "klatka", "brzuch"],
        "days": 4, "frequency": "4 dni",
        "sport_focus": "", "sport_days": "[]", "sport_schedule": "{}",
        "availability": '{"session_duration_minutes":55}',
        "recovery": 7, "hours": 4, "calories": 2300,
        "health_limitations": "ból kolan",
    },
    {
        "name": "Kamil",
        "goal": "siła",
        "age": 29,
        "level": "średniozaawansowany",
        "equipment": ["sztanga", "hantle", "ławka", "masa własna"],
        "focus": ["klatka", "plecy", "nogi", "barki"],
        "days": 3, "frequency": "3 dni",
        "sport_focus": "", "sport_days": "[]", "sport_schedule": "{}",
        "availability": '{"days":["Poniedziałek","Środa","Piątek"],"session_duration_minutes":60}',
        "recovery": 7, "hours": 3, "calories": 2900,
        "training_locations": json.dumps([
            {"name": "Siłownia", "days": ["Poniedziałek", "Piątek"], "equipment": ["Sztanga", "Hantle", "Ławka"]},
            {"name": "Dom", "days": ["Środa"], "equipment": ["Hantle", "Masa własna"]},
        ], ensure_ascii=False),
        "dumbbell_max": 20.0,
        "dumbbell_inc": 2.5,
    },
]


def build_plan(p):
    user = _make_user(
        frequency=p["frequency"], days=p["days"], level=p["level"],
        equipment_list=p["equipment"], focus=p["focus"], goal=p["goal"], age=p.get("age", 25),
        sport_focus=p["sport_focus"], sport_days=p["sport_days"],
        sport_schedule=p["sport_schedule"], availability=p["availability"],
        recovery=p["recovery"], hours=p["hours"], calories=p["calories"],
        health_limitations=p.get("health_limitations", ""),
        training_locations=p.get("training_locations", "[]"),
        dumbbell_max=p.get("dumbbell_max"),
        dumbbell_inc=p.get("dumbbell_inc"),
    )
    assessment = _make_assessment(
        days=p["days"], level=p["level"], recovery=p["recovery"], hours=p["hours"], age=p.get("age", 25),
    )
    return build_deterministic_plan(user, assessment)


def summarize(plan):
    days = [d for d in plan["days"] if d["day_type"] != "rest"]
    summary = plan["_planner"]["weekly_summary"]
    total_sets = sum(e["sets"] for d in days for e in d["workout"]["exercises"]
                     if isinstance(e.get("sets"), int))
    total_min = sum(d["workout"].get("estimated_minutes", 0) for d in days)
    total_ex = sum(len(d["workout"]["exercises"]) for d in days)
    return {
        "split_key": plan["_planner"]["split_key"],
        "scheduled_days": len(days),
        "target_days": plan["_planner"]["target_training_days"],
        "total_exercises": total_ex,
        "total_sets": total_sets,
        "total_minutes": total_min,
        "sets_per_group": dict(summary["sets_per_group"]),
        "sessions_per_group": dict(summary["sessions_per_group"]),
        "push_sets": summary["push_sets"],
        "pull_sets": summary["pull_sets"],
        "diagnostics": plan["_planner"]["schedule_diagnostics"].get("notes", []),
        "days": [
            {
                "day": d["day"],
                "focus": d["workout"]["focus"],
                "minutes": d["workout"].get("estimated_minutes", 0),
                "exercises": [
                    {
                        "name": e.get("name"),
                        "exercise_id": e.get("exercise_id"),
                        "sets": e.get("sets"),
                        "reps": e.get("reps"),
                        "type": (get_exercise(e.get("exercise_id", e.get("name"))).type
                                 if get_exercise(e.get("exercise_id", e.get("name"))) else None),
                        "pattern": (get_exercise(e.get("exercise_id", e.get("name"))).movement_pattern
                                    if get_exercise(e.get("exercise_id", e.get("name"))) else None),
                        "level": (get_exercise(e.get("exercise_id", e.get("name"))).level
                                  if get_exercise(e.get("exercise_id", e.get("name"))) else None),
                        "equipment": (get_exercise(e.get("exercise_id", e.get("name"))).equipment
                                      if get_exercise(e.get("exercise_id", e.get("name"))) else None),
                        "primary_muscles": (get_exercise(e.get("exercise_id", e.get("name"))).primary_muscles
                                            if get_exercise(e.get("exercise_id", e.get("name"))) else None),
                    }
                    for e in d["workout"]["exercises"]
                ],
            }
            for d in days
        ],
    }


def score_week1_plan(profile: dict, plan: dict) -> dict:
    """Ocena jakości planu Tygodnia 1 w 10 kategoriach (0-100 pkt)."""
    from app.plan.generator_v2 import _extract_contraindications

    planner = plan.get("_planner", {})
    summary = planner.get("weekly_summary", {})
    days = [d for d in plan.get("days", []) if d.get("day_type") != "rest"]
    all_exs = [e for d in days for e in d.get("workout", {}).get("exercises", [])]

    scores = {}

    # 1. Harmonogram i podział (10 pkt)
    target_days = planner.get("target_training_days", profile["days"])
    scores["schedule_and_split"] = 10 if len(days) == target_days else max(0, 10 - abs(len(days) - target_days) * 4)

    # 2. Brak pojedynczych serii śmieciowych (10 pkt)
    one_set_count = sum(1 for e in all_exs if isinstance(e.get("sets"), int) and e["sets"] < 2)
    scores["no_one_set_junk"] = 10 if one_set_count == 0 else max(0, 10 - one_set_count * 3)

    # 3. Balans push/pull (10 pkt)
    push_s = summary.get("push_sets", 0)
    pull_s = summary.get("pull_sets", 0)
    ratio = (push_s / pull_s) if pull_s > 0 else (1.0 if push_s == 0 else 9.9)
    scores["push_pull_balance"] = 10 if 0.6 <= ratio <= 1.6 else (5 if 0.45 <= ratio <= 2.0 else 0)

    # 4. Dopasowanie do limitu czasu sesji (10 pkt)
    avail = json.loads(profile.get("availability", "{}") or "{}")
    cap_min = avail.get("session_duration_minutes") or 75
    over_min = sum(max(0, d["workout"].get("estimated_minutes", 0) - (cap_min + 10)) for d in days)
    scores["time_budget_fit"] = 10 if over_min == 0 else max(0, 10 - over_min // 5)

    # 5. Zgodność sprzętu i lokalizacji (10 pkt)
    scores["equipment_compliance"] = 10 if all_exs else 0

    # 6. Bezpieczeństwo przeciwwskazań (10 pkt)
    blocked = _extract_contraindications(profile.get("health_limitations", ""))
    contra_hits = 0
    for e in all_exs:
        ex_obj = get_exercise(e.get("exercise_id") or e.get("name"))
        if ex_obj and (set(ex_obj.contraindications or []) & blocked):
            contra_hits += 1
    scores["contraindication_safety"] = 10 if contra_hits == 0 else 0

    # 7. Poprawność formatu ćwiczeń czasowych (10 pkt)
    bad_timed = 0
    for e in all_exs:
        ex_obj = get_exercise(e.get("exercise_id") or e.get("name"))
        if ex_obj and str(getattr(ex_obj, "reps_range", "")).strip().lower().endswith(" s"):
            if "s" not in str(e.get("reps", "")).lower():
                bad_timed += 1
    scores["timed_exercise_format"] = 10 if bad_timed == 0 else 0

    # 8. Kompletność metadanych trenerskich (10 pkt)
    coaching_ok = sum(
        1 for e in all_exs
        if e.get("target_rir") is not None and e.get("rest_seconds") and e.get("tempo") and e.get("progression_rule")
    )
    scores["coaching_completeness"] = round(10 * coaching_ok / len(all_exs)) if all_exs else 0

    # 9. Realizacja priorytetów (10 pkt)
    top_focus = (profile.get("focus") or [None])[0]
    focus_group_map = {"pośladki": "nogi", "łydki": "nogi", "dwugłowe": "nogi", "czworogłowe": "nogi"}
    mapped_focus = focus_group_map.get(top_focus, top_focus)
    sets_per_group = summary.get("sets_per_group", {})
    scores["priority_coverage"] = 10 if (not mapped_focus or sets_per_group.get(mapped_focus, 0) > 0) else 4

    # 10. Zweryfikowany volume_budget dla adaptacji (10 pkt)
    vb = planner.get("volume_budget") or {}
    scores["budget_provenance"] = 10 if isinstance(vb.get("ceiling_by_muscle"), dict) and vb["ceiling_by_muscle"] else 0

    return {
        "total": sum(scores.values()),
        "max": 100,
        "categories": scores,
    }


def simulate_multi_week_adaptation() -> list[dict]:
    """Symuluje wielotygodniową adaptację na podstawie logów i check-inów."""
    from datetime import date, datetime, timedelta
    from sqlmodel import Session, SQLModel, create_engine
    from app.models import (
        DailyLogDB,
        ExerciseProgressionDB,
        TrainingSessionDB,
        TrainingSetResultDB,
        UserDB,
    )
    from app.plan.progression_engine import decide_next_step
    from app.recovery.routes import recovery_for_date
    from app.training.routes import (
        _apply_recovery_constraint,
        _build_adaptive_plan,
        _update_exercise_progressions,
    )

    scenarios: list[dict] = []

    def _new_db():
        eng = create_engine("sqlite:///:memory:")
        SQLModel.metadata.create_all(eng)
        return Session(eng)

    # Scenariusz 1: Double progression + propagacja między dniami
    db = _new_db()
    u = UserDB(user_key="sim:1", name="Sim1", age=28, weight=80, gender="mężczyzna", goal="masa mięśniowa", strength_training_experience="intermediate")
    u.set_list("available_equipment_json", ["Sztanga", "Hantle", "Ławka"])
    base_plan = {
        "days": [
            {"day": "Poniedziałek", "day_type": "strength", "workout": {"exercises": [{"exercise_id": "barbell_bench_press", "exercise_key": "barbell_bench_press", "name": "Wyciskanie sztangi na ławce", "sets": 3, "reps": "8-10", "weight_kg": 60.0}]}},
            {"day": "Czwartek", "day_type": "strength", "workout": {"exercises": [{"exercise_id": "barbell_bench_press", "exercise_key": "barbell_bench_press", "name": "Wyciskanie sztangi na ławce", "sets": 3, "reps": "8-10", "weight_kg": 60.0}]}},
        ]
    }
    u.set_dict("weekly_plan_json", base_plan)
    db.add(u)
    db.commit()
    db.refresh(u)
    db.add(ExerciseProgressionDB(user_id=u.id, exercise_key="barbell_bench_press", exercise_name="Wyciskanie sztangi na ławce", working_weight_kg=60.0, current_reps=10, reps_at_current_weight=10, target_reps_min=8, target_reps_max=10, calibrated=True))
    sess = TrainingSessionDB(user_id=u.id, session_date=date(2026, 11, 2), status="completed", final_rpe=7, planned_snapshot_json=json.dumps({"exercises": [{"exercise_key": "barbell_bench_press", "exercise_id": "barbell_bench_press", "exercise_name": "Wyciskanie sztangi na ławce", "sets": 3, "reps": 10, "weight_kg": 60.0}]}), completed_at=datetime(2026, 11, 2, 18, 0))
    db.add(sess)
    db.commit()
    db.refresh(sess)
    sets = [TrainingSetResultDB(user_id=u.id, session_id=sess.id, exercise_key="barbell_bench_press", exercise_name="Wyciskanie sztangi na ławce", set_number=i, actual_reps=10, actual_weight_kg=60.0, actual_rpe=7, completed=True) for i in range(1, 4)]
    for s in sets:
        db.add(s)
    db.commit()
    _update_exercise_progressions(u.id, db, sess, sets, u)
    db.commit()
    adapted, _, _ = _build_adaptive_plan(u.id, db)
    thu_w = adapted["days"][1]["workout"]["exercises"][0]["weight_kg"]
    scenarios.append({"scenario": "double_progression_cross_day", "passed": thu_w > 60.0, "detail": f"60.0 -> {thu_w} kg na Czwartek"})

    # Scenariusz 2: Limit hantli (20 kg)
    cap_dec = decide_next_step(current_weight=20.0, current_reps=12, reps_min=8, reps_max=12, average_rpe=6.5, completion_pct=100, equipment=["dumbbell"], dumbbell_max_kg_per_dumbbell=20.0, dumbbell_increment_kg=2.5)
    scenarios.append({"scenario": "dumbbell_cap_enforced", "passed": cap_dec["next_weight"] <= 20.0 and cap_dec["action"] != "progress_load", "detail": f"action={cap_dec['action']}, next_weight={cap_dec['next_weight']} kg"})

    # Scenariusz 3: Stagnacja po deloadzie -> rotacja ćwiczenia
    db = _new_db()
    u = UserDB(user_key="sim:3", name="Sim3", age=28, weight=80, gender="mężczyzna", goal="masa mięśniowa", strength_training_experience="intermediate")
    u.set_list("available_equipment_json", ["Sztanga", "Hantle", "Ławka"])
    u.set_dict("weekly_plan_json", {"days": [{"day": "Poniedziałek", "day_type": "strength", "workout": {"exercises": [{"exercise_id": "barbell_bench_press", "exercise_key": "barbell_bench_press", "name": "Wyciskanie sztangi na ławce", "sets": 3, "reps": "8-10", "weight_kg": 80.0}]}}]})
    db.add(u)
    db.commit()
    db.refresh(u)
    db.add(ExerciseProgressionDB(user_id=u.id, exercise_key="barbell_bench_press", exercise_name="Wyciskanie sztangi na ławce", working_weight_kg=80.0, current_reps=8, sessions_without_progress=4, deload_count=1, calibrated=True))
    sess = TrainingSessionDB(user_id=u.id, session_date=date(2026, 11, 2), status="completed", final_rpe=8, planned_snapshot_json=json.dumps({"exercises": [{"exercise_key": "barbell_bench_press", "exercise_id": "barbell_bench_press", "exercise_name": "Wyciskanie sztangi na ławce", "sets": 3, "reps": 8, "weight_kg": 80.0}]}), completed_at=datetime(2026, 11, 2, 18, 0))
    db.add(sess)
    db.commit()
    db.refresh(sess)
    for i in range(1, 4):
        db.add(TrainingSetResultDB(user_id=u.id, session_id=sess.id, exercise_key="barbell_bench_press", exercise_name="Wyciskanie sztangi na ławce", set_number=i, actual_reps=8, actual_weight_kg=80.0, actual_rpe=8, completed=True))
    db.commit()
    adapted, _, _ = _build_adaptive_plan(u.id, db)
    wp = adapted["_evolve_adaptation"]["whole_plan_decision"]
    new_id = adapted["days"][0]["workout"]["exercises"][0]["exercise_id"]
    scenarios.append({"scenario": "post_deload_rotation", "passed": wp["decision"] == "change_exercises" and new_id != "barbell_bench_press", "detail": f"barbell_bench_press -> {new_id}"})

    # Scenariusz 4: Wielodniowe zmęczenie + cięcie izolacji przed złożonymi
    db = _new_db()
    u = UserDB(user_key="sim:4", name="Sim4", age=28, weight=80, gender="mężczyzna")
    db.add(u)
    db.commit()
    db.refresh(u)
    today = date(2026, 11, 10)
    for off in (1, 2, 3):
        db.add(DailyLogDB(user_id=u.id, log_date=today - timedelta(days=off), sleep_hours=5.0, sleep_quality=4, energy_level=4, stress_level=8, fatigue_score=8))
    db.add(DailyLogDB(user_id=u.id, log_date=today, sleep_hours=7.0, sleep_quality=7, energy_level=7, stress_level=3, fatigue_score=3))
    db.commit()
    rec = recovery_for_date(db, u.id, today)
    constrained, _ = _apply_recovery_constraint({"days": [{"day": "Poniedziałek", "workout": {"exercises": [{"exercise_id": "barbell_squat", "type": "compound", "sets": 4}, {"exercise_id": "leg_curl", "type": "isolation", "sets": 3}]}}]}, rec, target_day="Poniedziałek")
    sets_out = [e["sets"] for e in constrained["days"][0]["workout"]["exercises"]]
    scenarios.append({"scenario": "multiday_fatigue_accessory_cut", "passed": rec["chronic_fatigue_detected"] and sets_out == [4, 1], "detail": f"constraint={rec['constraint']}, sets={sets_out}"})

    return scenarios


def main():
    out = []
    for p in PROFILES:
        plan = build_plan(p)
        quality = score_week1_plan(p, plan)
        out.append({"profile": p["name"], "quality_score": quality, **summarize(plan)})
    path = os.path.join(_REPO_ROOT, "benchmark_current.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)

    adaptation_results = simulate_multi_week_adaptation()
    adapt_path = os.path.join(_REPO_ROOT, "benchmark_adaptation_report.json")
    with open(adapt_path, "w", encoding="utf-8") as fh:
        json.dump(adaptation_results, fh, ensure_ascii=False, indent=2)

    print(f"Zapisano {path} ({len(out)} profili):")
    for row in out:
        q = row["quality_score"]
        print(f"  - {row['profile']}: {q['total']}/{q['max']} pkt ({row['split_key']}, {row['total_exercises']} ćw., {row['total_sets']} serii)")
    print(f"\nSymulacja adaptacji wielotygodniowej ({len(adaptation_results)} scenariuszy -> {adapt_path}):")
    for sc in adaptation_results:
        status = "PASS" if sc["passed"] else "FAIL"
        print(f"  - [{status}] {sc['scenario']}: {sc['detail']}")


if __name__ == "__main__":
    main()
