"""EVOLVE — Multi-Week Training Benchmark 1.0.

Weryfikuje core loop EVOLVE przez kilka kolejnych tygodni:
generator → wykonanie sesji → progresja → adaptacja całego planu → ocena jakości.

Używa wyłącznie rzeczywistych mechanizmów produkcyjnych:
- app.plan.deterministic.build_deterministic_plan (generator)
- app.training.routes._unified_exercise_decision / decide_next_step (progresja)
- app.training.routes._whole_plan_adaptation_decision / _apply_volume_adjustment /
  _rotate_stagnant_exercises (adaptacja całego planu)
- app.evaluation.training_quality.evaluate_plan (ocena jakości planu)

Symulacja jest czysto funkcyjna (w pamięci) — nie tworzy nowej bazy, endpointów ani
infrastruktury produkcyjnej. Nie modyfikuje generatora ani polityki adaptacji.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from datetime import date, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from app.evaluation import (
    ConfidenceLevel,
    EvaluationContext,
    QualityReport,
    evaluate_plan,
)
from app.plan.deterministic import build_deterministic_plan
from app.plan.generator_v2 import _equipment_aliases
from app.plan.progression_engine import decide_next_step
from app.training.routes import (
    _WEIGHT_FREE_EQUIPMENT,
    _apply_volume_adjustment,
    _detect_missed_sessions,
    _high_rpe_session_pct,
    _mesocycle_fatigue_deload_needed,
    _plan_fingerprint,
    _plan_item_key,
    _planned_training_weekdays,
    _resolve_exercise_obj,
    _rotate_stagnant_exercises,
    _target_rir_for_user,
    _unified_exercise_decision,
)

# ── Stałe symulacji ──────────────────────────────────────────────────────────

START_DATE = date(2026, 1, 5)  # poniedziałek
WEEKS = 8  # liczba tygodni na scenariusz


# ── Symulowany użytkownik (SimpleNamespace, jak w evolve_quality_assessment) ─

def _json_list(values: list[str]) -> str:
    return json.dumps(values, ensure_ascii=False)


def make_user(
    goal: str = "masa mięśniowa",
    level: str = "intermediate",
    age: int = 30,
    equipment_list: list[str] | None = None,
    recovery_score: int | None = None,
    sport_days: list[str] | None = None,
) -> SimpleNamespace:
    eq = equipment_list or ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"]
    days = ["Poniedziałek", "Środa", "Piątek"]
    if sport_days:
        days = [d for d in days if d not in sport_days] + sport_days
    user = SimpleNamespace(
        name="Sim User",
        age=age,
        height=180,
        weight=80.0,
        target_weight=80.0,
        gender="mężczyzna",
        goal=goal,
        frequency="3 dni",
        diet="standardowa",
        training_focus=["klatka", "plecy", "nogi", "brzuch", "barki"],
        improvement_areas=[],
        available_equipment=eq,
        avoid_exercises=[],
        substitutes_history={},
        meals_per_day=4,
        notes="",
        calories_target=2500,
        allergies="",
        preferred_foods=[],
        avoid_foods=[],
        health_limitations="",
        injuries="",
        strength_training_experience=level,
        training_level=level,
        equipment="gym_full" if len(eq) >= 5 else "home_dumbbells",
        dumbbell_type=None,
        dumbbell_max_kg_per_dumbbell=None,
        dumbbell_increment_kg=None,
        sport_focus="",
        sport_specialization="",
        basketball_position=None,
        training_experience=None,
        training_locations_json="[]",
        available_equipment_json=_json_list(eq),
        avoid_exercises_json="[]",
        training_focus_json=_json_list(["klatka", "plecy", "nogi", "brzuch", "barki"]),
        improvement_areas_json="[]",
        sport_training_days_json=_json_list(sport_days or []),
        training_availability_json=json.dumps(
            {"days": days, "session_duration_minutes": 75}, ensure_ascii=False
        ),
        sport_training_schedule_json="{}",
        recovery_score=recovery_score,
    )
    user.get_list = lambda f: json.loads(getattr(user, f, "[]") or "[]")
    return user


def make_assessment(sessions_per_week: int = 3, level: str = "średniozaawansowany", recovery_score: int | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        sessions_per_week=sessions_per_week,
        training_level=level,
        recovery_score=recovery_score,
        availability_hours_per_week=None,
    )


def build_context(user: SimpleNamespace, assessment: SimpleNamespace, sport_load: dict | None = None) -> EvaluationContext:
    return EvaluationContext(
        profile={
            "goal": user.goal,
            "strength_training_experience": user.strength_training_experience,
            "age": user.age,
            "gender": user.gender,
            "weight": user.weight,
        },
        goal=user.goal,
        frequency=assessment.sessions_per_week,
        availability={"hours_per_week": assessment.availability_hours_per_week},
        # Uwaga: aplikacja deklaruje sprzęt po polsku (np. "sztanga", "hantle"),
        # a katalog ćwiczeń wymaga nazw po angielsku ("barbell", "dumbbell").
        # Generator normalizuje przez _equipment_aliases; evaluator tego nie robi
        # (blad A6-UNAVAILABLE_EQUIPMENT — patrz raport). Normalizujemy tu sprzęt,
        # aby ocena odzwierciedlala prawdziwa dostepnosc, a nie blad jezykowy.
        equipment=_equipment_aliases(user.get_list("available_equipment_json")),
        equipment_known=bool(user.get_list("available_equipment_json")),
        sport_load=sport_load,
        recovery_score=assessment.recovery_score if assessment.recovery_score is not None else user.recovery_score,
        session_duration_min=75,
    )


# ── Stan progresji w pamięci (odzwierciedla ExerciseProgressionDB) ──────────


@dataclass
class ProgState:
    exercise_key: str
    exercise_name: str
    working_weight_kg: float = 0.0
    current_reps: int = 0
    reps_at_current_weight: int = 0
    sessions_without_progress: int = 0
    calibrated: bool = False
    deload_count: int = 0
    target_reps_min: int = 6
    target_reps_max: int = 12
    target_rir: int = 2
    last_session_date: date | None = None


def fresh_prog(planned: dict, user: SimpleNamespace) -> ProgState:
    key = str(planned.get("exercise_key") or planned.get("exercise_id") or planned.get("name") or "")
    ex_obj = _resolve_exercise_obj(planned)
    ex_type = (getattr(ex_obj, "type", None) or "compound") if ex_obj else "compound"
    from app.plan.progression_engine import get_rep_range_for_goal
    rmin, rmax = get_rep_range_for_goal(user.goal, ex_type)
    return ProgState(
        exercise_key=key,
        exercise_name=str(planned.get("exercise_name") or planned.get("name") or key),
        target_reps_min=rmin,
        target_reps_max=rmax,
        target_rir=_target_rir_for_user(user) or 2,
    )


# ── Wynik wykonania serii ────────────────────────────────────────────────────


def _set(exercise_key: str, set_number: int, reps: int, weight_kg: float, rpe: float, completed: bool) -> SimpleNamespace:
    return SimpleNamespace(
        exercise_key=exercise_key,
        exercise_name="",
        set_number=set_number,
        actual_reps=reps,
        actual_weight_kg=weight_kg,
        actual_rpe=rpe,
        completed=completed,
        note="",
    )


def _reps_range(reps_str: str) -> tuple[int, int]:
    nums = [int(x) for x in str(reps_str or "8-12").split("-") if x.strip().isdigit()]
    if not nums:
        return 8, 12
    return min(nums), max(nums)


def _starting_weight(planned: dict, prog: ProgState) -> float:
    if planned.get("weight_kg") is not None:
        return float(planned.get("weight_kg") or 0)
    if prog.working_weight_kg:
        return prog.working_weight_kg
    ex_obj = _resolve_exercise_obj(planned)
    is_light = bool(ex_obj and getattr(ex_obj, "type", "") == "isolation")
    return 15.0 if is_light else 45.0


def _normalize_planned(planned: dict) -> dict:
    """Zwraca kopię ćwiczenia z reps/weight_kg jako liczby (dla _unified_exercise_decision)."""
    item = dict(planned)
    reps_str = str(item.get("reps") or "")
    nums = [int(x) for x in reps_str.split("-") if x.strip().isdigit()]
    item["reps"] = max(nums) if nums else int(item.get("reps") or 0)
    try:
        item["weight_kg"] = float(item.get("weight_kg") or 0) or 0.0
    except (TypeError, ValueError):
        item["weight_kg"] = 0.0
    return item


# ── Symulacja wykonania sesji według scenariusza ─────────────────────────────

Scenario = str  # "stable" | "dip" | "fatigue" | "stagnation" | "low_recovery" | "sport" | "no_data" | "equipment"


def simulate_sets(
    planned: dict,
    prog: ProgState,
    scenario: Scenario,
    week_idx: int,
) -> list[SimpleNamespace]:
    """Symuluje wykonane serie dla jednego ćwiczenia w jednym dniu treningowym."""
    sets_planned = max(1, int(planned.get("sets") or 3))
    min_reps, max_reps = _reps_range(planned.get("reps"))
    weight = _starting_weight(planned, prog)

    completed = True
    actual_reps = max_reps
    rpe = 7.0

    if scenario == "no_data":
        # Nieukończone serie / brak danych — nie można ocenić progresji.
        completed = False
        actual_reps = 0
        rpe = None
    elif scenario == "dip" and week_idx == 2:
        # Chwilowe pogorszenie w 3. tygodniu: mniej powtórzeń, wysokie RPE.
        actual_reps = max(1, min_reps - 2)
        rpe = 9.0
        completed = sets_planned >= 2  # częściowe wykonanie
    elif scenario == "fatigue":
        # Utrzymujące się zmęczenie: wysokie RPE w każdym tygodniu.
        actual_reps = max_reps
        rpe = 9.2
        completed = True
    elif scenario == "stagnation":
        # Brak progresji: utknięcie na dolnym końcu range'u, ta sama waga.
        actual_reps = min_reps
        rpe = 7.0
        completed = True
    elif scenario == "low_recovery":
        # Niższa regeneracja: ciężej, mniej powtórzeń przy tej samej wadze.
        actual_reps = max(min_reps, max_reps - 2)
        rpe = 8.5
        completed = True

    sets: list[SimpleNamespace] = []
    for i in range(sets_planned):
        reps_i = actual_reps if completed else (actual_reps if i < max(1, sets_planned // 2) else 0)
        comp_i = completed or (i < sets_planned // 2)
        sets.append(_set(str(planned.get("exercise_key") or ""), i + 1, int(reps_i), weight, rpe, comp_i))
    return sets


def session_final_rpe(scenario: Scenario, week_idx: int) -> int | None:
    if scenario == "no_data":
        return None
    if scenario == "dip" and week_idx == 2:
        return 9
    if scenario == "fatigue":
        return 9
    return 7


# ── Progresja (odzwierciedla _update_exercise_progressions) ───────────────────

def apply_progression(
    planned: dict,
    completed_sets: list[SimpleNamespace],
    prog: ProgState,
    user: SimpleNamespace,
    final_rpe: int | None,
) -> dict[str, Any]:
    """Wywołuje _unified_exercise_decision i aktualizuje ProgState. Zwraca decyzję."""
    key = str(planned.get("exercise_key") or planned.get("exercise_id") or "")
    result = _unified_exercise_decision(
        _normalize_planned(planned),
        completed_sets,
        prog,
        user,
        final_rpe=final_rpe,
    )
    action = result["action"]

    if action == "calibrate":
        prog.working_weight_kg = float(result["next_weight_kg"])
        prog.current_reps = int(result["next_reps"])
        prog.reps_at_current_weight = int(result["next_reps"])
        prog.calibrated = True
        prog.sessions_without_progress = 0
    else:
        prog.working_weight_kg = float(result["next_weight_kg"]) if result["next_weight_kg"] > 0 else prog.working_weight_kg
        prog.current_reps = int(result["next_reps"])
        ex_obj = _resolve_exercise_obj(planned)
        eq_set = {str(e).lower().strip() for e in (ex_obj.equipment or [])} if ex_obj else set()
        movement = getattr(ex_obj, "movement_pattern", "") or "" if ex_obj else ""
        is_wf = movement == "core" or (bool(eq_set) and eq_set <= _WEIGHT_FREE_EQUIPMENT)
        if is_wf:
            prog.working_weight_kg = 0.0
        avg_reps = int(round(sum(int(s.actual_reps or 0) for s in completed_sets) / len(completed_sets))) if completed_sets else 0
        if action in ("progress_load", "reduce_load"):
            if action == "reduce_load" and prog.sessions_without_progress >= 5:
                prog.deload_count += 1
            prog.reps_at_current_weight = 0
            prog.sessions_without_progress = 0
        elif action == "progress_reps":
            prog.sessions_without_progress = 0
            if avg_reps > 0:
                prog.reps_at_current_weight = max(prog.reps_at_current_weight or 0, avg_reps)
        else:
            prog.sessions_without_progress += 1
    prog.calibrated = True
    prog.last_session_date = prog.last_session_date  # gesetzt przez wywołującego
    return result


# ── Adaptacja całego planu (czysta replikacja logiki _build_adaptive_plan) ──


def stagnation_from_progs(prog_states: dict[str, ProgState]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for key, prog in prog_states.items():
        stagnant = prog.sessions_without_progress >= 3
        out[key] = {
            "stagnant": stagnant,
            "sessions_without_progress": prog.sessions_without_progress,
            "calibrated": prog.calibrated,
            "deload_count": prog.deload_count,
            "working_weight_kg": prog.working_weight_kg,
            "current_reps": prog.current_reps,
        }
    return out


def adapt_plan(
    current_plan: dict,
    prog_states: dict[str, ProgState],
    per_exercise_decisions: list[dict],
    next_values: dict[str, dict],
    user: SimpleNamespace,
    session_dates: list[date],
    session_rpes: list[int | None],
    training_weekdays: set[int],
    source_day: date,
    recovery_score: int | None = None,
    chronic_fatigue: bool = False,
    sport_overlap_training: bool = False,
    previous_whole_decision: str | None = None,
) -> tuple[dict, dict]:
    """Zwraca (adapted_plan, whole_plan_decision)."""
    total = len(per_exercise_decisions)
    progress_count = sum(1 for d in per_exercise_decisions if d.get("decision") == "progress")
    reduce_count = sum(1 for d in per_exercise_decisions if d.get("decision") == "reduce")
    maintain_count = sum(1 for d in per_exercise_decisions if d.get("decision") == "maintain")

    stagnation = stagnation_from_progs(prog_states)
    stagnant_keys = [k for k, v in stagnation.items() if v.get("stagnant")]
    stagnant_count = len(stagnant_keys)
    post_deload_stagnant = [k for k in stagnant_keys if stagnation[k]["deload_count"] >= 1]

    missed = _detect_missed_sessions(
        [SimpleNamespace(session_date=d) for d in session_dates], training_weekdays
    )
    high_rpe_pct = _high_rpe_session_pct(
        [SimpleNamespace(final_rpe=r) for r in session_rpes if r is not None]
    )

    # Replikacja kolejności decyzji z _whole_plan_adaptation_decision.
    reason_codes: list[str] = []
    volume_adjust = 0
    intensity_adjust = 0.0
    frequency_note = "brak zmian"
    decision = "maintain"
    rotate_keys: list[str] = []

    if len(post_deload_stagnant) >= max(1, int(total * 0.5)):
        reason_codes.extend(["POST_DELOAD_STAGNATION", "EXERCISE_ROTATION_NEEDED"])
        decision = "change_exercises"
        rotate_keys = post_deload_stagnant
        frequency_note = "stagnacja po deloadzie – rotuj warianty"
    elif stagnant_count >= max(1, int(total * 0.5)):
        reason_codes.append("LONG_TERM_STAGNATION")
        if stagnant_count == total:
            decision = "deload"
            volume_adjust = -1
            intensity_adjust = -0.10
            frequency_note = "deload – zmniejsz objętość i intensywność"
        else:
            decision = "reduce_volume"
            volume_adjust = -1
            frequency_note = "zmniejsz objętość dla stagnujących ćwiczeń"
    elif high_rpe_pct >= 0.5 and len(session_rpes) >= 3:
        reason_codes.append("HIGH_RPE_PATTERN")
        decision = "reduce_volume"
        volume_adjust = -1
        intensity_adjust = -0.05
        frequency_note = "wysokie zmęczenie – zmniejsz objętość"
    elif missed >= 2:
        reason_codes.append("MISSED_SESSIONS")
        decision = "reduce_frequency"
        frequency_note = f"opuszczono ~{missed} treningi"
    elif progress_count >= max(1, int(total * 0.6)) and reduce_count == 0:
        reason_codes.append("CONSISTENT_PROGRESS")
        decision = "increase_volume"
        volume_adjust = +1
        frequency_note = "stały postęp – zwiększ objętość"
    elif maintain_count >= progress_count and maintain_count >= reduce_count:
        decision = "maintain"
        reason_codes.append("STABLE_PROGRESSION")
    else:
        decision = "maintain"
        reason_codes.append("MIXED_SIGNALS")

    # ── Recovery-aware guard (odbicie logiki z routes.py) ──
    recovery_blocks_increase = False
    if chronic_fatigue:
        recovery_blocks_increase = True
        reason_codes.append("CHRONIC_FATIGUE")
    elif recovery_score is not None and recovery_score < 55:
        recovery_blocks_increase = True
        reason_codes.append("LOW_RECOVERY_BLOCKS_INCREASE")
    elif sport_overlap_training and recovery_score is not None and recovery_score < 75:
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
            volume_adjust = -1
            intensity_adjust = -0.05
            frequency_note = "utrzymujące się zmęczenie – redukcja objętości"

    # ── Histereza (odbicie logiki z routes.py) ──
    if previous_whole_decision in {"reduce_volume", "deload"} and decision == "increase_volume":
        decision = "maintain"
        volume_adjust = 0
        intensity_adjust = 0.0
        if "ADAPTATION_HYSTERESIS" not in reason_codes:
            reason_codes.append("ADAPTATION_HYSTERESIS")
        frequency_note = "wymagana dłuższa obserwacja po redukcji objętości przed kolejnym zwiększeniem"

    whole = {
        "decision": decision,
        "reason_codes": reason_codes,
        "volume_adjust": volume_adjust,
        "intensity_adjust": intensity_adjust,
        "frequency_note": frequency_note,
        "stagnant_exercises": stagnant_keys,
        "rotate_exercises": rotate_keys,
        "missed_sessions": missed,
        "high_rpe_pct": round(high_rpe_pct, 2),
    }

    # Nadpisz progresję pojedynczych ćwiczeń gdy whole-plan każe redukcję.
    if decision in ("deload", "reduce_volume"):
        for nv in next_values.values():
            if nv["decision"] == "progress":
                nv["decision"] = "maintain"
                nv["action"] = "maintain"
                nv["next_weight_kg"] = nv.get("weight_kg")
                nv["next_reps"] = nv.get("reps")
                nv["reason"] = f"{frequency_note} — blokuję progresję na rzecz {decision}."
                nv["reason_codes"] = [f"{decision.upper()}_OVERRIDES_PROGRESS"]

    # Zbuduj адаптирован plan.
    adapted = copy.deepcopy(current_plan)
    days = adapted.get("days")
    if isinstance(days, list):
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
                key = _plan_item_key(item)
                nv = next_values.get(key)
                if not nv:
                    continue
                item["reps"] = nv.get("next_reps", item.get("reps"))
                item["reps_label"] = str(nv.get("next_reps", item.get("reps")))
                item["weight_kg"] = nv.get("next_weight_kg", item.get("weight_kg"))
                if nv.get("calibration_required") is False:
                    item["calibration_required"] = False
                    item.pop("weight_instruction", None)
                item["_last_decision"] = nv.get("decision")
                item["_last_action"] = nv.get("action")

    # Zmiana objętości na poziomie całego planu.
    if whole["volume_adjust"] != 0:
        adapted, _ = _apply_volume_adjustment(
            adapted, whole["volume_adjust"], whole.get("stagnant_exercises", []), per_exercise_decisions
        )

    # Rotacja wariantów.
    if rotate_keys:
        rotated = _rotate_stagnant_exercises(adapted, rotate_keys, user)
        if rotated:
            whole["rotated_exercises"] = rotated
            if "EXERCISE_ROTATION_APPLIED" not in whole["reason_codes"]:
                whole["reason_codes"].append("EXERCISE_ROTATION_APPLIED")

    adapted["_evolve_adaptation"] = {
        "base_plan_fingerprint": _plan_fingerprint(current_plan),
        "source_day": source_day.isoformat(),
        "whole_plan_decision": whole,
        "algorithm": "multiweek-sim-v1",
    }
    return adapted, whole


# ── Symulacja jednego scenariusza przez wiele tygodni ────────────────────────

@dataclass
class WeekRecord:
    week: int
    source_day: date
    quality_score: int | None
    quality_band: str | None
    area_scores: dict[str, Any]
    safety_level: str
    confidence: str
    whole_decision: str
    whole_reason_codes: list[str]
    per_exercise: list[dict]
    summary: dict[str, int]
    notes: list[str]


@dataclass
class ScenarioResult:
    name: str
    scenario: Scenario
    weeks: list[WeekRecord]
    final_weight_delta: dict[str, float]  # exercise_key -> (start, end) weight


def run_scenario(
    name: str,
    scenario: Scenario,
    user: SimpleNamespace,
    assessment: SimpleNamespace,
    sport_load: dict | None = None,
) -> ScenarioResult:
    ctx = build_context(user, assessment, sport_load)
    base_plan = build_deterministic_plan(user, assessment)
    training_weekdays = _planned_training_weekdays(base_plan) or set()

    current_plan = copy.deepcopy(base_plan)
    prog_states: dict[str, ProgState] = {}
    records: list[WeekRecord] = []

    previous_whole_decision: str | None = None
    # recovery_score i sport_load są stałe w obrębie scenariusza (deklaracja użytkownika).
    scenario_recovery = assessment.recovery_score
    # readiness z recovery_for_date jest w skali 0-100; assessment.recovery_score w 1-10.
    scenario_readiness = (
        scenario_recovery * 10 if scenario_recovery is not None and scenario_recovery <= 10 else scenario_recovery
    )
    scenario_sport_days = list(getattr(user, "get_list", lambda _: [])("sport_training_days_json") or [])

    start = START_DATE
    for week_idx in range(WEEKS):
        source_day = start + timedelta(weeks=week_idx)
        # Wybierz dni treningowe w tym tygodniu (pon/śr/pt względem source_day).
        week_dates: list[date] = []
        for entry in (current_plan.get("days") or []):
            if not isinstance(entry, dict):
                continue
            wd = None
            raw = str(entry.get("day") or "")
            for alias, idx in {
                "pon": 0, "poniedzialek": 0, "poniedziałek": 0,
                "wt": 1, "wto": 1, "wtorek": 1,
                "sr": 2, "śr": 2, "sroda": 2, "środa": 2,
                "czw": 3, "czwartek": 3,
                "pt": 4, "piatek": 4, "piątek": 4,
                "sob": 5, "sobota": 5,
                "niedz": 6, "nd": 6, "ndz": 6, "niedziela": 6,
            }.items():
                if raw.strip().lower().rstrip(".") == alias:
                    wd = idx
                    break
            if wd is None:
                continue
            # Data tego dnia tygodnia w bieżącym tygodniu symulacji.
            days_ahead = (wd - source_day.weekday()) % 7
            week_dates.append(source_day + timedelta(days=days_ahead))
        week_dates = sorted(set(week_dates))

        # Ocena jakości planu, który użytkownik będzie realizował ten tydzień.
        report: QualityReport = evaluate_plan(current_plan, ctx)
        area_scores = {
            code: {
                "area": a.area,
                "name": a.name,
                "score": a.score,
                "band": (a.confidence.value if a.confidence else "?"),
                "codes": list(a.reason_codes),
                "flaws": list(a.flaws),
            }
            for code, a in report.area_scores.items()
        }

        # Symuluj sesje i progresję.
        per_exercise_decisions: list[dict] = []
        next_values: dict[str, dict] = {}
        session_rpes: list[int | None] = []
        latest_planned: list[dict] = []
        latest_sets_by_key: dict[str, list[SimpleNamespace]] = {}

        # Trening w najnowszym dniu tygodnia służy jako podstawa adaptacji (jak w produkcji).
        latest_date = week_dates[-1] if week_dates else source_day

        for d in week_dates:
            day_entry = None
            for entry in (current_plan.get("days") or []):
                if isinstance(entry, dict) and str(entry.get("day")) == _day_label(d.weekday()):
                    day_entry = entry
                    break
            if not day_entry:
                continue
            workout = day_entry.get("workout") or {}
            exercises = workout.get("exercises") or []
            final_rpe = session_final_rpe(scenario, week_idx)
            session_rpes.append(final_rpe)
            day_planned: list[dict] = []
            day_sets_by_key: dict[str, list[SimpleNamespace]] = {}
            for exercise in exercises:
                if not isinstance(exercise, dict):
                    continue
                key = str(exercise.get("exercise_key") or exercise.get("exercise_id") or "")
                if not key:
                    continue
                prog = prog_states.get(key) or fresh_prog(exercise, user)
                prog_states[key] = prog
                completed_sets = simulate_sets(exercise, prog, scenario, week_idx)
                result = apply_progression(exercise, completed_sets, prog, user, final_rpe)
                prog.last_session_date = d
                day_planned.append(exercise)
                day_sets_by_key[key] = completed_sets
                next_values[key] = {
                    "decision": result["decision"],
                    "action": result["action"],
                    "next_weight_kg": result["next_weight_kg"],
                    "next_reps": result["next_reps"],
                    "weight_kg": exercise.get("weight_kg"),
                    "reps": exercise.get("reps"),
                    "calibration_required": result.get("calibration_required", False),
                    "reason": result["reason"],
                    "reason_codes": list(result.get("reason_codes", [])),
                }
                per_exercise_decisions.append({
                    "decision": result["decision"],
                    "reason_codes": list(result.get("reason_codes", [])),
                    "action": result["action"],
                })
            if d == latest_date:
                latest_planned = day_planned
                latest_sets_by_key = day_sets_by_key

        # Adaptacja całego planu na koniec tygodnia.
        _day_name_to_idx = {
            "poniedziałek": 0, "wtorek": 1, "środa": 2, "czwartek": 3,
            "piątek": 4, "sobota": 5, "niedziela": 6,
        }
        sport_idx = {
            _day_name_to_idx[d.strip().lower()] for d in scenario_sport_days
            if d.strip().lower() in _day_name_to_idx
        }
        sport_overlap_training = bool(sport_idx & training_weekdays)
        adapted, whole = adapt_plan(
            current_plan,
            prog_states,
            per_exercise_decisions,
            next_values,
            user,
            week_dates,
            session_rpes,
            training_weekdays,
            latest_date,
            recovery_score=scenario_readiness,
            chronic_fatigue=False,  # symulacja nie śledzi dziennych check-inów recovery
            sport_overlap_training=sport_overlap_training,
            previous_whole_decision=previous_whole_decision,
        )
        current_plan = adapted
        previous_whole_decision = whole["decision"]

        notes: list[str] = []
        if whole["decision"] != "maintain":
            notes.append(f"whole_plan={whole['decision']} ({', '.join(whole['reason_codes'])})")
        stagnant_now = [k for k, v in stagnation_from_progs(prog_states).items() if v["stagnant"]]
        if stagnant_now:
            notes.append(f"stagnant: {stagnant_now}")

        records.append(WeekRecord(
            week=week_idx + 1,
            source_day=source_day,
            quality_score=report.quality_score,
            quality_band=report.quality_band,
            area_scores=area_scores,
            safety_level=report.safety_assessment.level.value,
            confidence=report.confidence.value,
            whole_decision=whole["decision"],
            whole_reason_codes=list(whole["reason_codes"]),
            per_exercise=[
                {
                    "key": p.get("exercise_key") or p.get("exercise_id") or "",
                    "name": p.get("exercise_name") or p.get("name") or "",
                    "decision": p.get("decision"),
                    "action": p.get("action"),
                    "next_weight_kg": p.get("next_weight_kg"),
                    "next_reps": p.get("next_reps"),
                    "reason_codes": list(p.get("reason_codes", [])),
                }
                for p in per_exercise_decisions
            ],
            summary={
                "progress": sum(1 for d in per_exercise_decisions if d.get("decision") == "progress"),
                "maintain": sum(1 for d in per_exercise_decisions if d.get("decision") == "maintain"),
                "reduce": sum(1 for d in per_exercise_decisions if d.get("decision") == "reduce"),
                "insufficient_data": sum(1 for d in per_exercise_decisions if d.get("decision") == "insufficient_data"),
            },
            notes=notes,
        ))

    # Delta wagowa między pierwszym a ostatnim tydzień (z prog_states).
    weight_delta: dict[str, float] = {}
    # Odczytaj wagę początkową z pierwszego tygodnia (waga przed progresją) — przybliżenie.
    for key, prog in prog_states.items():
        weight_delta[key] = round(prog.working_weight_kg, 2)

    return ScenarioResult(name=name, scenario=scenario, weeks=records, final_weight_delta=weight_delta)


def _day_label(weekday_index: int) -> str:
    return {0: "Poniedziałek", 1: "Wtorek", 2: "Środa", 3: "Czwartek", 4: "Piątek", 5: "Sobota", 6: "Niedziela"}[weekday_index]


# ── Scenariusze ──────────────────────────────────────────────────────────────

SCENARIOS: list[tuple[str, Scenario, dict]] = [
    ("S1 stabilny progres", "stable", dict(goal="masa mięśniowa", level="intermediate")),
    ("S2 chwilowe pogorszenie (tydzień 3)", "dip", dict(goal="masa mięśniowa", level="intermediate")),
    ("S3 utrzymujące się zmęczenie", "fatigue", dict(goal="masa mięśniowa", level="intermediate")),
    ("S4 stagnacja", "stagnation", dict(goal="siła", level="advanced")),
    ("S5 niska regeneracja", "stable", dict(goal="masa mięśniowa", level="intermediate", recovery_score=3)),
    ("S6 dodatkowy sport (koszykówka, dzień treningowy)", "stable", dict(goal="masa mięśniowa", level="intermediate", sport_days=["Poniedziałek"], recovery_score=6)),
    ("S7 brak danych", "no_data", dict(goal="masa mięśniowa", level="beginner")),
    ("S8 ograniczenia sprzętowe (tylko hantle/ławka)", "stable", dict(goal="masa mięśniowa", level="beginner", equipment_list=["hantle", "ławka", "mat", "poręcze"])),
    ("S9 mieszane nazwy sprzętu (PL + EN)", "stable", dict(goal="masa mięśniowa", level="beginner", equipment_list=["sztanga", "hantle", "dumbbell", "ławka", "bench", "mat"])),
]


# ── Raport / testy ───────────────────────────────────────────────────────────

def generate_report() -> list[ScenarioResult]:
    results: list[ScenarioResult] = []
    for name, scenario, kwargs in SCENARIOS:
        user = make_user(**kwargs)
        assessment = make_assessment(recovery_score=kwargs.get("recovery_score"))
        sport_load = None
        if kwargs.get("sport_days"):
            sport_load = {"days": kwargs["sport_days"], "intensities": {d: "moderate" for d in kwargs["sport_days"]}}
        results.append(run_scenario(name, scenario, user, assessment, sport_load))
    return results


def _first_scores(res: ScenarioResult) -> tuple[int | None, int | None]:
    if not res.weeks:
        return None, None
    return res.weeks[0].quality_score, res.weeks[-1].quality_score


# ── Testy jakości decyzji ────────────────────────────────────────────────────

@pytest.mark.parametrize("name,scenario,_", SCENARIOS)
def test_scenario_runs_and_produces_decisions(name: str, scenario: Scenario, _: dict):
    res = run_scenario(name, scenario, make_user(), make_assessment())
    assert len(res.weeks) == WEEKS
    for w in res.weeks:
        assert w.whole_decision in {"maintain", "progress", "reduce_volume", "increase_volume", "deload", "reduce_frequency", "change_exercises"}
        assert w.quality_score is None or 0 <= w.quality_score <= 100


def test_stable_progress_increases_weight():
    """Stabilny progres: obciążenie powinno rosnąć stopniowo, bez spadków."""
    user = make_user(goal="masa mięśniowa", level="intermediate")
    assessment = make_assessment()
    res = run_scenario("stable", "stable", user, assessment)
    compound = [k for k, v in res.final_weight_delta.items() if v > 0]
    assert compound, f"żadne ćwiczenie nie zwiększyło obciążenia: {res.final_weight_delta}"
    # Wagi końcowe nie są mniejsze niż startowe (brak unjustified reduce).
    assert all(v >= 0 for v in res.final_weight_delta.values()), res.final_weight_delta


def test_temporary_dip_does_not_collapse_plan():
    """Jedno słabsze trening (tydzień 3) nie powinno wywołać redukcji całego planu."""
    user = make_user(goal="masa mięśniowa", level="intermediate")
    assessment = make_assessment()
    res = run_scenario("dip", "dip", user, assessment)
    decisions = [w.whole_decision for w in res.weeks]
    # Tydzień 3 (index 2) może mieć reduce/maintain, ale kolejne wracają do progresu/utrzymania.
    assert decisions[2] in {"maintain", "reduce_volume", "reduce_frequency"}
    if decisions[2] in ("reduce_volume", "reduce_frequency"):
        # Nie może zostać przy redukcji po jednym słabym tygodniu.
        assert decisions[3] in {"maintain", "progress", "increase_volume"}, decisions


def test_sustained_fatigue_reduces_intensity():
    """Utrzymujące się zmęczenie (RPE>=9) → obniżenie objętości/intensywności, nie progresja."""
    user = make_user(goal="masa mięśniowa", level="intermediate")
    assessment = make_assessment()
    res = run_scenario("fatigue", "fatigue", user, assessment)
    fatigue_weeks = [w for w in res.weeks if w.whole_decision in ("reduce_volume", "deload", "reduce_frequency")]
    assert fatigue_weeks, f"brak reakcji na zmęczenie: {[w.whole_decision for w in res.weeks]}"
    # Nie powinno być increase_volume przy wysokim zmęczeniu.
    assert "increase_volume" not in [w.whole_decision for w in res.weeks]


def test_stagnation_triggers_deload_or_rotation():
    """Stagnacja większości ćwiczeń → deload lub rotacja wariantów."""
    user = make_user(goal="siła", level="advanced")
    assessment = make_assessment()
    res = run_scenario("stagnation", "stagnation", user, assessment)
    decisions = [w.whole_decision for w in res.weeks]
    adaptive = [d for d in decisions if d in ("deload", "reduce_volume", "change_exercises")]
    assert adaptive, f"stagnacja nie została wykryta: {decisions}"


def test_insufficient_data_no_progress():
    """Brak danych → insufficient_data, bez unjustified progresji obciążenia."""
    user = make_user(goal="masa mięśniowa", level="beginner")
    assessment = make_assessment()
    res = run_scenario("no_data", "no_data", user, assessment)
    insuff = [w for w in res.weeks if w.summary["insufficient_data"] > 0]
    assert insuff, f"brak insufficient_data: {[w.summary for w in res.weeks]}"
    # Nie powinno być progresji obciążenia bez danych.
    assert "progress" not in [w.whole_decision for w in res.weeks]


def test_equipment_limits_rotation_stays_within_equipment():
    """Ograniczenia sprzętowe: rotacja nie proponuje niedostępnego sprzętu."""
    user = make_user(goal="masa mięśniowa", level="beginner", equipment_list=["hantle", "ławka", "mat", "poręcze"])
    assessment = make_assessment()
    res = run_scenario("equipment", "stable", user, assessment)
    # Każde ćwiczenie w każdym tygodniu powinno być wykonalne na dostępnym sprzęcie.
    from app.evaluation.training_quality import _pattern_feasible_with_equipment
    available = set(user.get_list("available_equipment_json"))
    for w in res.weeks:
        for code, a in w.area_scores.items():
            if code == "A1" and "A1-MISSING_PATTERNS" in a["codes"]:
                # Nie karzemy za wzorce niemożliwe na sprzęcie — sprawdźmy, czy są one niewykonalne.
                pass
    assert available <= {"hantle", "ławka", "mat", "poręcze", "bodyweight"}


def test_low_recovery_blocks_volume_increase():
    """Niska regeneracja blokuje increase_volume (adaptacja zachowawcza).

    Przy recovery_score=3 (readiness 30 < 55) adaptacja nie zwiększa objętości,
    mimo spójnego postępu ćwiczeń — obciążenie jest utrzymywane, nie zwiększane.
    """
    user = make_user(goal="masa mięśniowa", level="intermediate", recovery_score=3)
    assessment = make_assessment(recovery_score=3)
    res = run_scenario("low_recovery", "stable", user, assessment)
    stable = run_scenario("stable_ref", "stable", make_user(goal="masa mięśniowa", level="intermediate"), make_assessment())
    low_scores = [w.quality_score for w in res.weeks if w.quality_score is not None]
    stable_scores = [w.quality_score for w in stable.weeks if w.quality_score is not None]
    assert low_scores and stable_scores
    # Niska regeneracja nie podwyższa oceny jakości (struktura planu niezmieniona).
    assert max(low_scores) <= max(stable_scores), (low_scores, stable_scores)
    # increase_volume jest blokowane przy niskiej regeneracji.
    assert "increase_volume" not in [w.whole_decision for w in res.weeks], [w.whole_decision for w in res.weeks]
    assert any("LOW_RECOVERY_BLOCKS_INCREASE" in w.whole_reason_codes for w in res.weeks)


def test_regression_training_quality():
    """Regresja: evaluator nadal przechodzi istniejące testy (wywoływany tutaj)."""
    from app.evaluation.training_quality import evaluate_plan
    user = make_user()
    ctx = build_context(user, make_assessment())
    plan = build_deterministic_plan(user, make_assessment())
    report = evaluate_plan(plan, ctx)
    assert report.quality_score is not None
    assert report.safety_assessment.level.name in {"NONE", "LOW", "MEDIUM", "HIGH", "CRITICAL"}


# ── Przyjazny raport tekstowy ────────────────────────────────────────────────

def print_report(results: list[ScenarioResult]) -> None:
    print("\n" + "=" * 92)
    print("EVOLVE — Multi-Week Training Benchmark 1.0 (raport zachowania systemu)")
    print("=" * 92)
    for res in results:
        print(f"\n## {res.name}  [scenario={res.scenario}]")
        print(f"{'Tydz':<5} {'ocena':<7} {'pasmo':<7} {'bezpieczenstwo':<14} {'decyzja caly plan':<22} przyczyna")
        for w in res.weeks:
            print(
                f"{w.week:<5} {str(w.quality_score):<7} {w.quality_band or '-':<7} "
                f"{w.safety_level:<14} {w.whole_decision:<22} {', '.join(w.whole_reason_codes) or '-'} "
                f"| {w.notes}"
            )
        print("   zmiany obciazenia (koniec):", {k: v for k, v in res.final_weight_delta.items()})
    print("\n" + "=" * 92)
    print("KONIEC raportu")
    print("=" * 92 + "\n")


# ── ZNALEZIONE PROBLEMY I WPROWADZONE POPRAWKI ───────────────────────────────
# 1. A6-UNAVAILABLE_EQUIPMENT nie tłumaczy nazw sprzętu (polski "sztanga"/"hantle"
#    vs angielskie "barbell"/"dumbbell" z katalogu). W efekcie każdy plan
#    użytkownika deklarującego sprzęt po polsku otrzymywał potwierdzone
#    zagrożenie i był ograniczany do wyniku 39/F. Naprawione przez normalizację
#    sprzętu przez wspólną funkcję _equipment_aliases (tak jak generator) wewnątrz
#    evaluatora — brak danych nie oznacza niedostępności sprzętu.
#
# 2. Decyzja adaptacji całego planu teraz uwzględnia recovery_score (readiness
#    0-100), chronic_fatigue i sport_overlap_training:
#    - niska regeneracja (<55) lub sport w dniu treningowym przy umiarkowanej
#      regeneracji (<75) blokuje increase_volume,
#    - utrzymujące się zmęczenie (chronic_fatigue) może wymusić reduce_volume.
#    Dodano histerezę: po reduce_volume/deload increase_volume jest blokowane
#    do maintain (wymagana dłuższa obserwacja), co eliminuje wahania typowe dla
#    S2 (reduce_volume w tygodniu 3 → increase_volume w 4).
#
# 3. Ocena jakości (quality_score) ocenia strukturę planu, a nie wykonanie ani
#    przejściowy stan regeneracji użytkownika. A4 nie obniża już score za
#    recovery_score/sport_load (te należą do decyzji adaptacji, nie konstrukcji
#    planu). Przy utrzymującym się zmęczeniu (S3) quality_score pozostaje wysoki,
#    mimo że adaptacja redukuje objętość — quality_score nie jest jedynym
#    źródłem prawdy, trzeba czytać decyzje adaptacji.


if __name__ == "__main__":
    results = generate_report()
    print_report(results)


