"""EVOLVE Training Generator Quality Assessment.
Generates plans for 7 realistic user profiles using the real production
generator (build_deterministic_plan with PLAN_GENERATOR=v2) and evaluates
each with the EVOLVE Training Quality Evaluator v1.
"""
from __future__ import annotations

import json
import os
import sys
from types import SimpleNamespace

_REPO_ROOT = os.path.dirname(os.path.abspath(__file__))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

os.environ.setdefault("PLAN_GENERATOR", "v2")

from app.plan.deterministic import build_deterministic_plan  # noqa: E402
from app.evaluation import (  # noqa: E402
    EvaluationContext,
    QualityReport,
    evaluate_plan,
)
from app.exercises.data import get_exercise  # noqa: E402


# ============================================================================
# Profile builders — UŻYWA TYLKO rzeczywistych pól profilu EVOLVE
# ============================================================================

GYM_FULL = ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"]
DUMBBELLS = ["hantle", "ławka"]
BODYWEIGHT = []


def _make_user(
    *,
    name: str,
    age: int,
    height: float,
    weight: float,
    target_weight: float,
    gender: str,
    goal: str,
    frequency: str,
    diet: str,
    training_focus: list[str],
    improvement_areas: list[str],
    available_equipment: list[str],
    avoid_exercises: list[str],
    strength_training_experience: str | None,
    equipment_preset: str,
    health_limitations: str = "",
    injuries: str = "",
    meals_per_day: int = 4,
    sport_focus: str = "",
    sport_specialization: str = "",
    sport_training_days: list[str] | None = None,
    training_availability: dict | None = None,
    training_locations: list | None = None,
) -> SimpleNamespace:
    """Buduje obiekt użytkownika z polami obsługiwanymi przez EVOLVE."""
    user = SimpleNamespace(
        name=name,
        age=age,
        height=height,
        weight=weight,
        target_weight=target_weight,
        gender=gender,
        goal=goal,
        frequency=frequency,
        diet=diet,
        training_focus=training_focus,
        improvement_areas=improvement_areas,
        sports=[],
        available_equipment=available_equipment,
        avoid_exercises=avoid_exercises,
        substitutes_history={},
        meals_per_day=meals_per_day,
        notes="",
        calories_target=2500,
        allergies="",
        preferred_foods=[],
        avoid_foods=[],
        health_limitations=health_limitations,
        injuries=injuries,
        strength_training_experience=strength_training_experience,
        equipment=equipment_preset,
        dumbbell_type=None,
        dumbbell_max_kg_per_dumbbell=None,
        dumbbell_increment_kg=None,
        sport_focus=sport_focus,
        sport_specialization=sport_specialization,
        basketball_position=None,
        training_experience=None,
        training_locations_json=json.dumps(training_locations or [], ensure_ascii=False),
        available_equipment_json=json.dumps(available_equipment, ensure_ascii=False),
        avoid_exercises_json=json.dumps(avoid_exercises, ensure_ascii=False),
        training_focus_json=json.dumps(training_focus, ensure_ascii=False),
        improvement_areas_json=json.dumps(improvement_areas, ensure_ascii=False),
        sport_training_days_json=json.dumps(sport_training_days or [], ensure_ascii=False),
        training_availability_json=json.dumps(training_availability or {}, ensure_ascii=False),
        sport_training_schedule_json="{}",
    )
    user.get_list = lambda field: json.loads(getattr(user, field, "[]") or "[]")
    return user


def _make_assessment(
    *,
    sessions_per_week: int | None = None,
    training_level: str | None = None,
    recovery_score: int | None = None,
    availability_hours_per_week: float | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        sessions_per_week=sessions_per_week,
        training_level=training_level,
        recovery_score=recovery_score,
        availability_hours_per_week=availability_hours_per_week,
    )


# ============================================================================
# 7 Realistyczne profile użytkowników
# ============================================================================

PROFILES = [
    {
        "key": "p1_beginner_full_body",
        "label": "Początkujący — trening całego ciała (3 dni, pełna siłownia)",
        "user": _make_user(
            name="Jan Kowalski",
            age=28,
            height=180,
            weight=82,
            target_weight=80,
            gender="mężczyzna",
            goal="masa mięśniowa",
            frequency="3 dni",
            diet="standardowa",
            training_focus=["klatka", "plecy", "nogi", "brzuch", "barki"],
            improvement_areas=[],
            available_equipment=GYM_FULL,
            avoid_exercises=[],
            strength_training_experience="beginner",
            equipment_preset="gym_full",
            meals_per_day=4,
            training_availability={
                "days": ["Poniedziałek", "Środa", "Piątek"],
                "session_duration_minutes": 75,
            },
        ),
        "assessment": _make_assessment(
            sessions_per_week=3,
            training_level="początkujący",
            recovery_score=None,
            availability_hours_per_week=None,
        ),
    },
    {
        "key": "p2_intermediate_hypertrophy",
        "label": "Średniozaawansowany — hipertrofia (4 dni, górne/dolne)",
        "user": _make_user(
            name="Anna Nowak",
            age=32,
            height=168,
            weight=62,
            target_weight=60,
            gender="kobieta",
            goal="masa mięśniowa",
            frequency="4 dni",
            diet="standardowa",
            training_focus=["klatka", "plecy", "nogi", "brzuch", "barki"],
            improvement_areas=["barki", "pośladki"],
            available_equipment=GYM_FULL,
            avoid_exercises=[],
            strength_training_experience="intermediate",
            equipment_preset="gym_full",
            meals_per_day=4,
            training_availability={
                "days": ["Poniedziałek", "Wtorek", "Czwartek", "Piątek"],
                "session_duration_minutes": 75,
            },
        ),
        "assessment": _make_assessment(
            sessions_per_week=4,
            training_level="średniozaawansowany",
            recovery_score=None,
            availability_hours_per_week=None,
        ),
    },
    {
        "key": "p3_advanced_strength",
        "label": "Zaawansowany — siła (4 dni, pełna siłownia)",
        "user": _make_user(
            name="Piotr Wiśniewski",
            age=35,
            height=185,
            weight=95,
            target_weight=95,
            gender="mężczyzna",
            goal="siła",
            frequency="4 dni",
            diet="standardowa",
            training_focus=["nogi", "plecy", "klatka"],
            improvement_areas=[],
            available_equipment=GYM_FULL,
            avoid_exercises=[],
            strength_training_experience="advanced",
            equipment_preset="gym_full",
            meals_per_day=4,
            training_availability={
                "days": ["Poniedziałek", "Wtorek", "Czwartek", "Piątek"],
                "session_duration_minutes": 90,
            },
        ),
        "assessment": _make_assessment(
            sessions_per_week=4,
            training_level="zaawansowany",
            recovery_score=None,
            availability_hours_per_week=None,
        ),
    },
    {
        "key": "p4_specialization_chest_arms",
        "label": "Specjalizacja — klatka i ramiona (4 dni, skupienie na górnej części)",
        "user": _make_user(
            name="Marek Zieliński",
            age=29,
            height=178,
            weight=75,
            target_weight=78,
            gender="mężczyzna",
            goal="masa mięśniowa",
            frequency="4 dni",
            diet="standardowa",
            training_focus=["klatka", "barki", "biceps", "triceps"],
            improvement_areas=["klatka", "barki"],
            available_equipment=GYM_FULL,
            avoid_exercises=[],
            strength_training_experience="intermediate",
            equipment_preset="gym_full",
            meals_per_day=4,
            training_availability={
                "days": ["Poniedziałek", "Wtorek", "Czwartek", "Piątek"],
                "session_duration_minutes": 75,
            },
        ),
        "assessment": _make_assessment(
            sessions_per_week=4,
            training_level="średniozaawansowany",
            recovery_score=None,
            availability_hours_per_week=None,
        ),
    },
    {
        "key": "p5_athlete_basketball",
        "label": "Koszykarz — siła + wymagający sport (koszykówka 3x/tydzień)",
        "user": _make_user(
            name="Tomasz Lewandowski",
            age=24,
            height=195,
            weight=90,
            target_weight=90,
            gender="mężczyzna",
            goal="masa mięśniowa",
            frequency="3 dni",
            diet="standardowa",
            training_focus=["nogi", "core", "barki"],
            improvement_areas=["nogi", "core"],
            available_equipment=GYM_FULL,
            avoid_exercises=[],
            strength_training_experience="intermediate",
            equipment_preset="gym_full",
            sport_focus="koszykówka",
            sport_specialization="motoryka",
            sport_training_days=["Poniedziałek", "Środa", "Piątek"],
            meals_per_day=4,
            training_availability={
                "days": ["Wtorek", "Czwartek", "Sobota"],
                "session_duration_minutes": 75,
            },
        ),
        "assessment": _make_assessment(
            sessions_per_week=3,
            training_level="średniozaawansowany",
            recovery_score=None,
            availability_hours_per_week=None,
        ),
    },
    {
        "key": "p6_limited_time_equipment",
        "label": "Ograniczony czas i sprzęt — 2 dni, hantle + ławka",
        "user": _make_user(
            name="Katarzyna Dąbrowska",
            age=38,
            height=165,
            weight=68,
            target_weight=65,
            gender="kobieta",
            goal="redukcja tkanki tłuszczowej",
            frequency="2 dni",
            diet="standardowa",
            training_focus=["klatka", "plecy", "nogi", "brzuch"],
            improvement_areas=[],
            available_equipment=["hantle", "ławka"],
            avoid_exercises=[],
            strength_training_experience="beginner",
            equipment_preset="dumbbells",
            meals_per_day=4,
            training_availability={
                "days": ["Wtorek", "Sobota"],
                "session_duration_minutes": 45,
            },
        ),
        "assessment": _make_assessment(
            sessions_per_week=2,
            training_level="początkujący",
            recovery_score=None,
            availability_hours_per_week=None,
        ),
    },
    {
        "key": "p7_low_recovery_stress",
        "label": "Niska regeneracja — stres, mało snu (3 dni, profil niskiej regeneracji)",
        "user": _make_user(
            name="Andrzej Krawczyk",
            age=42,
            height=175,
            weight=88,
            target_weight=85,
            gender="mężczyzna",
            goal="masa mięśniowa",
            frequency="3 dni",
            diet="standardowa",
            training_focus=["klatka", "plecy", "nogi", "brzuch"],
            improvement_areas=[],
            available_equipment=GYM_FULL,
            avoid_exercises=[],
            strength_training_experience="beginner",
            equipment_preset="gym_full",
            meals_per_day=4,
            training_availability={
                "days": ["Poniedziałek", "Środa", "Piątek"],
                "session_duration_minutes": 60,
            },
        ),
        "assessment": _make_assessment(
            sessions_per_week=3,
            training_level="początkujący",
            recovery_score=3,
            availability_hours_per_week=None,
        ),
    },
]


# ============================================================================
# Generowanie planów i ocena
# ============================================================================

def _plan_to_summary(plan: dict) -> dict:
    """Wyciąga kluczowe metryki z wygenerowanego planu."""
    training_days = [d for d in plan["days"] if d.get("day_type") != "rest"]
    exercises = []
    total_sets = 0
    total_minutes = 0
    for day in training_days:
        for ex in (day.get("workout", {}) or {}).get("exercises", []):
            exercises.append({
                "day": day.get("day"),
                "name": ex.get("name"),
                "exercise_id": ex.get("exercise_id") or ex.get("name"),
                "sets": ex.get("sets"),
                "reps": ex.get("reps"),
                "focus": (day.get("workout") or {}).get("focus"),
            })
            total_sets += int(ex.get("sets") or 0)
        total_minutes += int((day.get("workout") or {}).get("estimated_minutes", 0))
    return {
        "training_days": len(training_days),
        "total_exercises": len(exercises),
        "total_sets": total_sets,
        "total_minutes": total_minutes,
        "avg_minutes_per_session": round(total_minutes / len(training_days), 1) if training_days else 0,
        "split_key": plan.get("_planner", {}).get("split_key"),
        "weekly_goal": plan.get("weekly_goal"),
        "exercises": exercises,
        "schedule_diagnostics": plan.get("_planner", {}).get("schedule_diagnostics", {}),
        "reduced_days": plan.get("_planner", {}).get("reduced_days", []),
        "notes": plan.get("_planner", {}).get("notes", []),
    }


def _build_context(user: SimpleNamespace, assessment: SimpleNamespace, plan: dict) -> EvaluationContext:
    """Buduje EvaluationContext z profilu użytkownika."""
    equipment = set()
    for item in (user.available_equipment or []):
        key = item.strip().lower()
        # Mapuj polskie nazwy na kanoniczne (tak jak robi generator)
        mapping = {
            "sztanga": "barbell", "sztanga olimpijska": "barbell",
            "hantle": "dumbbell", "hantle regulowane": "dumbbell",
            "maszyny": "machine", "maszyna": "machine",
            "wyciąg": "cable", "kabel": "cable",
            "ławka": "bench", "drążek": "pullup_bar",
            "poręcz": "dip_station", "bodyweight": "bodyweight",
            "masa własna": "bodyweight", "siłownia": "gym", "gym": "gym", "full": "gym",
        }
        equipment.add(mapping.get(key, key))
    if user.equipment and "gym" in user.equipment.lower():
        equipment.add("gym")

    availability = {}
    try:
        availability = json.loads(user.training_availability_json or "{}")
    except (json.JSONDecodeError, TypeError):
        availability = {}

    profile = {
        "age": user.age,
        "gender": user.gender,
        "weight": user.weight,
        "strength_training_experience": user.strength_training_experience,
        "goal": user.goal,
        "frequency": user.frequency,
        "health_limitations": user.health_limitations,
        "injuries": user.injuries,
    }

    return EvaluationContext(
        profile=profile,
        goal=user.goal,
        frequency=_frequency_days(user.frequency),
        availability=availability,
        equipment=equipment,
        equipment_known=bool(user.available_equipment),
        avoid_exercises=user.avoid_exercises or [],
        contraindications=set(),
        recovery_score=assessment.recovery_score if assessment else None,
        session_duration_min=availability.get("session_duration_minutes"),
    )


def _frequency_days(value: str | None) -> int:
    import re
    numbers = [int(x) for x in re.findall(r"\d+", str(value or ""))]
    return max(1, min(6, max(numbers))) if numbers else 3


# ============================================================================
# Main
# ============================================================================

def main():
    results = []
    for profile_info in PROFILES:
        key = profile_info["key"]
        label = profile_info["label"]
        user = profile_info["user"]
        assessment = profile_info["assessment"]

        print(f"\n{'='*80}")
        print(f"PROFIL: {label} ({key})")
        print(f"{'='*80}")

        # Generuj plan rzeczywistym generatorem produkcyjnym
        try:
            plan = build_deterministic_plan(user, assessment)
        except Exception as exc:
            print(f"  BŁĄD generowania: {exc}")
            results.append({"key": key, "label": label, "error": str(exc)})
            continue

        summary = _plan_to_summary(plan)
        print(f"  Split: {summary['split_key']}")
        print(f"  Dni treningowe: {summary['training_days']}")
        print(f"  Ćwiczenia: {summary['total_exercises']}, serie: {summary['total_sets']}")
        print(f"  Czas: {summary['total_minutes']} min total, {summary['avg_minutes_per_session']} min/sesja")
        print(f"  Zmniejszone dni: {summary['reduced_days']}")
        print(f"  Diagnostyka harmonogramu: {json.dumps(summary['schedule_diagnostics'], ensure_ascii=False)}")

        # Ocena evaluatorem v1
        ctx = _build_context(user, assessment, plan)
        report = evaluate_plan(plan, ctx)

        print(f"\n  EWALUACJA v1:")
        print(f"    quality_score: {report.quality_score} | band: {report.quality_band} | confidence: {report.confidence.value}")
        print(f"    safety_level: {report.safety_assessment.level.value}")
        print(f"    missing_data: {report.missing_data}")
        for area_code, area in report.area_scores.items():
            if area.score is not None:
                print(f"    {area_code} ({area.name}): {area.score}/100 | {area.justification[:120]}")
                if area.reason_codes:
                    print(f"      kody: {area.reason_codes}")
        if report.safety_assessment.confirmed_threats:
            print(f"    POTWIERDZONE ZAGROŻENIA: {[t.description for t in report.safety_assessment.confirmed_threats]}")
        if report.contract_issues:
            print(f"    CONTRACT ISSUES: {[i.description for i in report.contract_issues]}")
        if report.soft_findings:
            print(f"    SOFT FINDINGS: {[(f.code, f.description[:80]) for f in report.soft_findings]}")
        print(f"    Podsumowanie: {report.summary}")
        if report.recommendations:
            print(f"    Rekomendacje: {report.recommendations[:3]}")

        results.append({
            "key": key,
            "label": label,
            "plan_summary": summary,
            "quality_score": report.quality_score,
            "quality_band": report.quality_band,
            "confidence": report.confidence.value,
            "safety_level": report.safety_assessment.level.value,
            "area_scores": {
                code: {"score": a.score, "justification": a.justification, "reason_codes": a.reason_codes}
                for code, a in report.area_scores.items()
            },
            "safety_threats": [t.description for t in report.safety_assessment.confirmed_threats],
            "contract_issues": [i.description for i in report.contract_issues],
            "soft_findings": [(f.code, f.description) for f in report.soft_findings],
            "summary": report.summary,
            "recommendations": report.recommendations,
            "missing_data": report.missing_data,
            "exercises": summary["exercises"],
        })

    # Zapis wyników do pliku
    output_path = os.path.join(_REPO_ROOT, "evolution_quality_assessment.json")
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"\n\nWyniki zapisane do: {output_path}")

    # Krótka tabela podsumowująca
    print("\n" + "="*80)
    print("PODSUMOWANIE WYNIKÓW")
    print("="*80)
    for r in results:
        if "error" in r:
            print(f"  {r['key']}: BŁĄD - {r['error']}")
        else:
            print(f"  {r['key']}: score={r['quality_score']} band={r['quality_band']} "
                  f"confidence={r['confidence']} safety={r['safety_level']}")


if __name__ == "__main__":
    main()
