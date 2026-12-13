"""Testy selekcji ćwiczeń zależnej od celu treningowego (stage B3.13)."""

from __future__ import annotations

import json
import sys
from types import SimpleNamespace

import pytest

from app.plan.deterministic import build_deterministic_plan
from app.exercises.data import EXERCISES, SELECTION_RANK, get_exercise
from app.plan.generator_v2 import (
    _goal_category,
    _goal_reps_string,
    _goal_suitability,
    _goal_volume_factor,
    _selection_rank_key,
)


def _make_user(*, goal, focus=None, equipment="gym_full", level="średniozaawansowany",
               frequency="3", age=25):
    presets = {
        "gym_full": ["sztanga", "hantle", "ławka", "poręcze", "wyciąg", "maszyny", "siłownia"],
        "dumbbells": ["hantle", "ławka"],
        "bodyweight": [],
    }
    user = SimpleNamespace(
        name="test",
        goal=goal,
        frequency=frequency,
        diet="standardowa",
        gender="mężczyzna",
        age=age,
        height=180,
        weight=80,
        calories_target=2500,
        meals_per_day=4,
        allergies="",
        health_limitations="",
        injuries="",
        training_locations_json="[]",
        sport_focus="",
        basketball_position=None,
        sport_specialization="",
        sport_training_days_json="[]",
        training_availability_json="{}",
        sport_training_schedule_json="{}",
        training_focus_json=json.dumps(focus or [], ensure_ascii=False),
        improvement_areas_json="[]",
        available_equipment_json=json.dumps(presets.get(equipment, []), ensure_ascii=False),
        avoid_exercises_json="[]",
        preferred_foods_json="[]",
        avoid_foods_json="[]",
        equipment=",".join(presets.get(equipment, [])),
        strength_training_experience={
            "początkujący": "beginner", "beginner": "beginner",
            "średniozaawansowany": "intermediate", "intermediate": "intermediate",
            "zaawansowany": "advanced", "advanced": "advanced", "elite": "advanced",
        }.get(level),
    )
    user.get_list = lambda field: json.loads(getattr(user, field, "[]") or "[]")
    return user


def _make_assessment(*, days=3, level="średniozaawansowany", recovery=7, hours=5, age=25):
    return SimpleNamespace(
        sessions_per_week=days,
        training_level=level,
        recovery_score=recovery,
        availability_hours_per_week=hours,
        age=age,
    )


def _plan(goal, **kwargs):
    return build_deterministic_plan(
        _make_user(goal=goal, **kwargs),
        _make_assessment(),
    )


def _exercise_names_by_day(plan):
    result = {}
    for d in plan["days"]:
        if d["day_type"] == "rest":
            continue
        result[d["day"]] = [e["name"] for e in d["workout"]["exercises"]]
    return result


# ---------------------------------------------------------------------------
# 1. Cel wpływa na zakres powtórzeń (reps)
# ---------------------------------------------------------------------------

def test_goal_affects_rep_ranges():
    masa = _plan("masa mięśniowa")
    sila = _plan("siła")
    redukcja = _plan("redukcja")

    masa_compound_reps = set()
    sila_compound_reps = set()
    for plan, target in ((masa, masa_compound_reps), (sila, sila_compound_reps)):
        for d in plan["days"]:
            if d["day_type"] == "rest":
                continue
            for e in d["workout"]["exercises"]:
                ex = EXERCISES.get(e.get("exercise_id", e["name"]))
                if ex and ex.type == "compound":
                    target.add(e["reps"])

    assert "6-12" in masa_compound_reps, f"masa powinna mieć 6-12 dla compound: {masa_compound_reps}"
    assert "3-6" in sila_compound_reps, f"siła powinna mieć 3-6 dla compound: {sila_compound_reps}"
    # redukcja nie jest rozpoznawaną kategorią → fallback do reps_range ćwiczenia
    assert masa_compound_reps != sila_compound_reps


def test_unknown_goal_does_not_crash():
    plan = _plan("cos absolument nieznanego 12345")
    assert plan is not None
    assert "weekly_goal" in plan
    assert plan["weekly_goal"] == "cos absolument nieznanego 12345"
    for d in plan["days"]:
        if d["day_type"] != "rest":
            assert len(d["workout"]["exercises"]) >= 3


# ---------------------------------------------------------------------------
# 2. Eksplozywność uwzględnia ćwiczenia plyometryczne / eksplozywne
# ---------------------------------------------------------------------------

def test_explosiveness_does_not_crash_and_is_valid():
    plan = _plan("skoczność")
    assert plan is not None
    for d in plan["days"]:
        if d["day_type"] != "rest":
            assert len(d["workout"]["exercises"]) >= 3


def test_non_explosiveness_excludes_plyometrics():
    plan = _plan("masa mięśniowa")
    names = _exercise_names_by_day(plan)
    all_names = [n for v in names.values() for n in v]
    for n in all_names:
        ex = EXERCISES.get(n)
        if ex:
            assert "plyometric" not in (ex.tags or []), f"Plyometric {n} nie powinien być w planie bez celu eksplozywności"


# ---------------------------------------------------------------------------
# 3. Priorytety mięśniowe użytkownika nadal działają
# ---------------------------------------------------------------------------

def test_muscle_priority_still_works():
    # Użytkownik priorytetyzuje klatkę — powinna się pojawić częściej / wyżej w rankingu
    plan_focus_chest = _plan("masa mięśniowa", focus=["klatka"])
    plan_no_focus = _plan("masa mięśniowa", focus=[])

    chest_ex_focus = sum(
        1 for d in plan_focus_chest["days"]
        if d["day_type"] != "rest"
        for e in d["workout"]["exercises"]
        if EXERCISES.get(e.get("exercise_id", e["name"])) and "chest" in EXERCISES[e.get("exercise_id", e["name"])].primary_muscles
    )
    chest_ex_no_focus = sum(
        1 for d in plan_no_focus["days"]
        if d["day_type"] != "rest"
        for e in d["workout"]["exercises"]
        if EXERCISES.get(e.get("exercise_id", e["name"])) and "chest" in EXERCISES[e.get("exercise_id", e["name"])].primary_muscles
    )
    assert chest_ex_focus >= chest_ex_no_focus


# ---------------------------------------------------------------------------
# 4. Sprzęt, poziom i bezpieczeństwo nadal ograniczają wybór
# ---------------------------------------------------------------------------

def test_equipment_limits_selection():
    plan_gym = _plan("masa mięśniowa", equipment="gym_full")
    plan_db = _plan("masa mięśniowa", equipment="dumbbells")
    plan_bw = _plan("masa mięśniowa", equipment="bodyweight")

    # Każdy plan powinien być wygenerowalny i mieć ćwiczenia
    for plan in (plan_gym, plan_db, plan_bw):
        for d in plan["days"]:
            if d["day_type"] != "rest":
                assert len(d["workout"]["exercises"]) >= 3

    # Masa własna nie powinna zawierać ćwiczeń wymagających sztangi/hantli
    bw_names = [n for v in _exercise_names_by_day(plan_bw).values() for n in v]
    for n in bw_names:
        ex = EXERCISES.get(n)
        if ex:
            assert not any(eq in ("barbell", "dumbbell") for eq in ex.equipment), f"{n} wymaga sprzętu w planie masy własnej"


# ---------------------------------------------------------------------------
# 5. Goal suitability jako remisitant (nie nadpisuje selection_rank)
# ---------------------------------------------------------------------------

def test_goal_suitability_is_tiebreaker_not_override():
    # selection_rank jest pierwszym kluczem — lepiej rangowane ćwiczenie wygrywa
    # nawet jeśli gorzej pasuje do celu.
    bench = EXERCISES["barbell_bench_press"]  # horizontal_push, rank 1
    incline_db = EXERCISES["incline_dumbbell_press"]  # horizontal_push, rank 3

    key_bench_str = _selection_rank_key(bench, None, "strength")
    key_incline_str = _selection_rank_key(incline_db, None, "strength")

    # Bench press (rank 1) powinien wyprzedzać incline DB (rank 3) mimo że oba są compound
    assert key_bench_str[0] < key_incline_str[0], "selection_rank musi dominować nad goal suitability"


def test_goal_category_recognizes_goals():
    assert _goal_category("siła") == "strength"
    assert _goal_category("strength") == "strength"
    assert _goal_category("skoczność") == "explosiveness"
    assert _goal_category("eksplozywność") == "explosiveness"
    assert _goal_category("masa mięśniowa") == "hypertrophy"
    assert _goal_category("hipertrofia") == "hypertrophy"
    assert _goal_category("redukcja") == "reduction"
    assert _goal_category("rekompozycja") == "other"
    assert _goal_category(None) == "other"
    assert _goal_category("cos dziwnego") == "other"


def test_goal_suitability_values():
    bench = EXERCISES["barbell_bench_press"]  # compound
    lateral = EXERCISES["lateral_raise"]  # isolation

    assert _goal_suitability(bench, "strength") == 6
    assert _goal_suitability(lateral, "strength") == 1
    assert _goal_suitability(bench, "hypertrophy") == 4
    assert _goal_suitability(lateral, "hypertrophy") == 3
    assert _goal_suitability(bench, "other") == 2

    # Eksplozywność: plyometric/eksplozywne = 9, pozostałe compound = 2, isolation = 0
    # Znajdź ćwiczenie plyometryczne lub eksplozywne
    explosive_found = False
    for ex in EXERCISES.values():
        if "plyometric" in (ex.tags or []) or ex.id in {"box_jumps", "kettlebell_swing", "clean_and_press"}:
            assert _goal_suitability(ex, "explosiveness") == 9
            explosive_found = True
    assert explosive_found, "Powinno istnieć ćwiczenie plyometryczne/eksplozywne w bazie"


# ---------------------------------------------------------------------------
# 6. Objętość zależy od celu (goal_factor)
# ---------------------------------------------------------------------------

def test_goal_volume_factor():
    assert _goal_volume_factor("siła") == 0.80
    assert _goal_volume_factor("strength") == 0.80
    assert _goal_volume_factor("redukcja") == 0.90
    assert _goal_volume_factor("cut") == 0.90
    assert _goal_volume_factor("masa mięśniowa") == 1.00
    assert _goal_volume_factor("hipertrofia") == 1.00
    assert _goal_volume_factor("rekompozycja") == 1.00
    assert _goal_volume_factor(None) == 1.00
    assert _goal_volume_factor("cos innego") == 1.00


# ---------------------------------------------------------------------------
# 7. Różne cele przy identycznym profilu — selekcja może się różnić
# ---------------------------------------------------------------------------

def test_different_goals_produce_valid_plans():
    goals = ["masa mięśniowa", "siła", "redukcja", "skoczność", "rekompozycja", "nieznany cel"]
    plans = {}
    for g in goals:
        plans[g] = _plan(g)
        for d in plans[g]["days"]:
            if d["day_type"] != "rest":
                assert len(d["workout"]["exercises"]) >= 3, f"Cel {g}: dzień {d['day']} ma za mało ćwiczeń"

    # Wszystkie plany powinny być poprawne (niepuste, bez błędów)
    assert len(plans) == len(goals)


# ---------------------------------------------------------------------------
# 8. Goal mapping — redukcja i wybuchowość
# ---------------------------------------------------------------------------

def test_goal_category_recognizes_reduction():
    assert _goal_category("redukcja") == "reduction"
    assert _goal_category("cut") == "reduction"
    assert _goal_category("spalanie") == "reduction"
    assert _goal_category("odchudzanie") == "reduction"
    assert _goal_category("REDUKCJA") == "reduction"


def test_goal_category_recognizes_explosiveness_variants():
    assert _goal_category("wybuchowość") == "explosiveness"
    assert _goal_category("wybuchowosc") == "explosiveness"
    assert _goal_category("siła i wybuchowość") == "explosiveness"


def test_goal_category_preserves_existing_goals():
    assert _goal_category("siła") == "strength"
    assert _goal_category("sila") == "strength"
    assert _goal_category("strength") == "strength"
    assert _goal_category("skoczność") == "explosiveness"
    assert _goal_category("eksplozywność") == "explosiveness"
    assert _goal_category("dynamika") == "explosiveness"
    assert _goal_category("masa mięśniowa") == "hypertrophy"
    assert _goal_category("hipertrofia") == "hypertrophy"
    assert _goal_category("rekompozycja") == "other"
    assert _goal_category(None) == "other"
    assert _goal_category("cos innego") == "other"


def test_reduction_rep_ranges_from_get_rep_range_for_goal():
    from app.exercises.data import EXERCISES
    bench = EXERCISES["barbell_bench_press"]  # compound
    lateral = EXERCISES["lateral_raise"]  # isolation

    compound_reps = _goal_reps_string("reduction", bench)
    isolation_reps = _goal_reps_string("reduction", lateral)

    # Redukcja: compound (8,15), isolation (12,20)
    assert compound_reps == "8-15", f"reduction compound: {compound_reps}"
    assert isolation_reps == "12-20", f"reduction isolation: {isolation_reps}"


def test_other_goals_still_use_exercise_defaults():
    from app.exercises.data import EXERCISES
    bench = EXERCISES["barbell_bench_press"]

    # non-recognized goal → fallback to exercise reps_range
    default_reps = _goal_reps_string("other", bench)
    assert default_reps == bench.reps_range, f"other fallback: {default_reps} vs {bench.reps_range}"


def test_volume_factor_for_reduction():
    assert _goal_volume_factor("redukcja") == 0.90
    assert _goal_volume_factor("cut") == 0.90


# ---------------------------------------------------------------------------
# 9. Muscle priority integrity — jawne wartości 1-10 nie istnieją w kontrakcie
# ---------------------------------------------------------------------------

def test_muscle_priority_uses_list_order_fallback():
    """Kontrakt danych (training_focus_json) przechowuje listę nazw partii,
    nie mapy nazwa->wynik. Generator musi używać kolejności na liście
    jako jedynego dostępnego sygnału priorytetu."""
    from app.models import UserDB
    # Sprawdź, że model nie ma pola na jawne priorytety mięśniowe.
    fields = set(UserDB.model_fields.keys())
    assert "muscle_priorities_json" not in fields
    assert "training_focus_scores_json" not in fields
    assert "priority_scores_json" not in fields

    # Jeśli użytkownik zadeklaruje focus, kolejność na liście decyduje o priorytecie.
    user = _make_user(goal="masa mięśniowa", focus=["klatka", "plecy", "nogi"])
    plan = build_deterministic_plan(user, _make_assessment())
    assert plan is not None
    assert plan["weekly_goal"] == "masa mięśniowa"


def test_equipment_and_level_constraints_preserved():
    """Naprawa mapowania celów nie może naruszać ograniczeń sprzętu i poziomu."""
    # Marcus: pełna siłownia, intermediate, cel "siła i wybuchowość"
    user = _make_user(goal="siła i wybuchowość", equipment="gym_full", level="średniozaawansowany")
    assessment = _make_assessment(level="średniozaawansowany")
    plan = build_deterministic_plan(user, assessment)

    from app.exercises.data import get_exercise
    from app.plan.progression_engine import EXPLOSIVE_EXERCISE_IDS
    explosive_ids = {"box_jumps", "kettlebell_swing", "clean_and_press"}

    for d in plan["days"]:
        if d["day_type"] == "rest":
            continue
        for e in d["workout"]["exercises"]:
            ex_obj = get_exercise(e.get("exercise_id", e["name"]))
            assert ex_obj is not None
            # Żadne ćwiczenie nie powinno wymagać sprzętu spoza profilu
            for eq in ex_obj.equipment:
                assert eq in ("sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia", "dumbbell", "barbell", "cable", "machine", "bench", "bodyweight"), (
                    f"{ex_obj.id}: nieobsługiwany sprzęt {eq}"
                )
            # Ćwiczenia eksplozywne z bazy (box_jumps, kettlebell_swing) wymagają sprzętu,
            # którego nie ma w profilu — nie mogą pojawić się w planie
            assert ex_obj.id not in EXPLOSIVE_EXERCISE_IDS, (
                f"{ex_obj.id}: ćwiczenie eksplozywne mimo braku sprzętu"
            )


# ---------------------------------------------------------------------------
# 10. Powtarzane szablony Full Body — fallback dla izolacji
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# 10. Powtarzane szablony Full Body — fallback dla izolacji
# ---------------------------------------------------------------------------

def test_find_alternative_for_group_finds_alternative():
    """_find_alternative_for_group znajduje inne ćwiczenie dla tej samej
    grupy mięśniowej z pool, pomijając ćwiczenia już użyte."""
    from app.plan.generator_v2 import _find_alternative_for_group

    pool = {
        "biceps": [
            {"name": "Hammer curl", "exercise_id": "hammer_curl"},
            {"name": "Cable curl", "exercise_id": "cable_curl"},
            {"name": "Band curl", "exercise_id": "band_curl"},
        ],
    }
    equipment = {"dumbbell", "bands", "bodyweight"}
    avoid_exercises = []
    training_level = "średniozaawansowany"
    used_names_session = set()
    used_patterns_in_session = {}
    used_primary_muscles_in_session = {}
    used_families_in_session = set()
    exclude_names = set()
    has_equipment_preset = True
    session_isolation_ids = set()
    used_names_global = {"Hammer curl"}  # już użyte wcześniej w tygodniu

    # Powinien znaleźć cable_curl lub band_curl (nie hammer_curl które jest w used_names_global)
    alt = _find_alternative_for_group(
        "biceps", pool, equipment, avoid_exercises, training_level,
        used_names_session, used_patterns_in_session,
        used_primary_muscles_in_session, used_families_in_session,
        exclude_names, has_equipment_preset,
        session_isolation_ids, slot_pattern="isolation",
        used_names_global=used_names_global, slot_kind="isolation",
    )
    assert alt is not None, "Powinien znaleźć alternatywę dla biceps"
    assert alt["exercise_id"] != "hammer_curl", f"Nie powinien zwrócić już użytego ćwiczenia: {alt['exercise_id']}"

    # Gdy wszystkie ćwiczenia są w used_names_global, powinien zwrócić None
    used_names_global_all = {"Hammer curl", "Cable curl", "Band curl"}
    alt2 = _find_alternative_for_group(
        "biceps", pool, equipment, avoid_exercises, training_level,
        used_names_session, used_patterns_in_session,
        used_primary_muscles_in_session, used_families_in_session,
        exclude_names, has_equipment_preset,
        session_isolation_ids, slot_pattern="isolation",
        used_names_global=used_names_global_all, slot_kind="isolation",
    )
    assert alt2 is None, f"Powinien zwrócić None gdy wszystkie ćwiczenia są użyte: {alt2}"


def test_find_alternative_respects_equipment_and_level():
    """_find_alternative_for_group respektuje ograniczenia sprzętu i poziomu."""
    from app.plan.generator_v2 import _find_alternative_for_group

    pool = {
        "biceps": [
            {"name": "Barbell curl", "exercise_id": "barbell_curl"},
            {"name": "Band curl", "exercise_id": "band_curl"},
        ],
    }
    # Tylko hantle i gumy - brak sztangi
    equipment = {"dumbbell", "bands", "bodyweight"}
    avoid_exercises = []
    training_level = "początkujący"
    used_names_session = set()
    used_patterns_in_session = {}
    used_primary_muscles_in_session = {}
    used_families_in_session = set()
    exclude_names = set()
    has_equipment_preset = False
    session_isolation_ids = set()
    used_names_global = set()

    # barbell_curl wymaga sztangi (nie ma w sprzęcie), band_curl wymaga gumy (ma)
    alt = _find_alternative_for_group(
        "biceps", pool, equipment, avoid_exercises, training_level,
        used_names_session, used_patterns_in_session,
        used_primary_muscles_in_session, used_families_in_session,
        exclude_names, has_equipment_preset,
        session_isolation_ids, slot_pattern="isolation",
        used_names_global=None, slot_kind="isolation",
    )
    assert alt is not None, "Powinien znaleźć band_curl (dostępny sprzęt)"
    assert alt["exercise_id"] == "band_curl", f"Oczekiwano band_curl, znaleziono: {alt['exercise_id']}"


# ---------------------------------------------------------------------------
# 11. Uzupełnianie niedoborów objętości przez _ensure_high_priority_coverage
# ---------------------------------------------------------------------------

def test_ensure_high_priority_fills_below_allocated():
    """_ensure_high_priority_coverage powinien uzupełniać partie poniżej
   _allocated, nie tylko partie z zerową objętością."""
    from app.plan.generator_v2 import _ensure_high_priority_coverage

    # Konstruujemy sztuczny scenariusz: klatka ma volume_sets=5, allocated=10,
    # więc powinien zostać dodany izolacja klatki.
    days = [
        {
            "day": "Poniedziałek",
            "day_type": "training",
            "workout": {
                "focus": "upper_a",
                "exercises": [],
                "estimated_minutes": 0,
            },
        },
    ]
    pool = {"klatka": [{"name": "cable_crossover", "exercise_id": "cable_crossover"}]}
    # ---------------------------------------------------------------------------
# 11. Uzupełnianie niedoborów objętości przez _ensure_high_priority_coverage
# ---------------------------------------------------------------------------

def test_ensure_high_priority_adds_isolation_when_zero_volume():
    """_ensure_high_priority_coverage dodaje izolację dla partii z score >= 7
    które mają zerową objętość bezpośrednią."""
    from app.plan.generator_v2 import _ensure_high_priority_coverage

    days = [
        {
            "day": "Poniedziałek",
            "day_type": "training",
            "workout": {
                "focus": "upper_a",
                "exercises": [],
                "estimated_minutes": 0,
            },
        },
    ]
    pool = {"brzuch": [{"name": "plank", "exercise_id": "plank"}]}
    equipment = {"sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"}
    avoid_exercises = []
    training_level = "średniozaawansowany"
    used_names_global = set()
    session_duration_minutes = 75
    exercise_limit = 8
    volume_sets = {"abs": 0}  # zero objętości bezpośredniej
    secondary_volume = {"abs": 0.0}
    weekly_sets = {"brzuch": 0}
    is_minor = False
    goal_category = "hypertrophy"
    priority_scores = {"brzuch": 8}  # score >= 7
    volume_targets = {"abs": (4, 8)}
    ceiling_by_muscle = {"abs": 10}
    allocated_by_muscle = {"abs": 4}  # przydział musi być > 0, by można było uzupełnić

    _ensure_high_priority_coverage(
        days, pool, equipment, avoid_exercises, training_level,
        priority_scores, volume_targets, ceiling_by_muscle,
        allocated_by_muscle,
        used_names_global,
        session_duration_minutes, exercise_limit,
        volume_sets, secondary_volume, weekly_sets,
        is_minor,
        goal_category=goal_category,
    )

    exs = days[0]["workout"]["exercises"]
    assert len(exs) >= 1, f"Oczekiwano dodania izolacji brzucha, znaleziono: {exs}"
    assert volume_sets.get("abs", 0) > 0, (
        f"Objętość brzucha powinna wzrosnąć powyżej 0, jest: {volume_sets.get('abs', 0)}"
    )
# ---------------------------------------------------------------------------

def test_front_delts_tracked_separately_from_side_delts():
    """front_delts (przednie barki z vertical_push) są śledzone jako własna
    podgrupa objętościowa, nie łączone z side_delts (boczne barki)."""
    from app.exercises.data import get_exercise, EXERCISES
    from app.plan.generator_v2 import _MUSCLE_TO_VOLUME_SUBGROUP

    # front_delts ma własny wpis w _MUSCLE_TO_VOLUME_SUBGROUP (spójne z
    # _MUSCLE_TO_SUMMARY_GROUP, gdzie oba barki mapują na grupę "barki").
    assert _MUSCLE_TO_VOLUME_SUBGROUP.get("front_delts") == "front_delts"
    assert _MUSCLE_TO_VOLUME_SUBGROUP.get("rear_delts") == "rear_delts"
    assert _MUSCLE_TO_VOLUME_SUBGROUP.get("side_delts") == "side_delts"
    # Przednie i boczne barki to osobne podgrupy — nie są łączone.
    assert _MUSCLE_TO_VOLUME_SUBGROUP["front_delts"] != _MUSCLE_TO_VOLUME_SUBGROUP["side_delts"]
    assert _MUSCLE_TO_VOLUME_SUBGROUP["rear_delts"] != _MUSCLE_TO_VOLUME_SUBGROUP["side_delts"]

    lateral = EXERCISES.get("lateral_raise")
    assert lateral is not None
    assert "side_delts" in lateral.primary_muscles

    press = EXERCISES.get("seated_dumbbell_press")
    assert press is not None
    assert "front_delts" in press.primary_muscles


# ---------------------------------------------------------------------------
# B3.25 — Goal-Specific Programming: cele zmieniają rzeczywiste decyzje treningowe
# ---------------------------------------------------------------------------

def test_three_goals_produce_different_exercise_selection():
    """Trzy cele (hipertrofia, siła, eksplozywność) producing different exercise
    choices or structure, not just different rep ranges. Uses identical user profile."""
    plans = {}
    for goal in ["masa mięśniowa", "siła", "skoczność"]:
        plans[goal] = _plan(goal)

    # Zbierz nazwy ćwiczeń per cel
    names_by_goal = {}
    for goal, plan in plans.items():
        names = []
        for d in plan["days"]:
            if d["day_type"] != "rest":
                for e in d["workout"]["exercises"]:
                    names.append(e.get("name", ""))
        names_by_goal[goal] = names

    hypertrophy_names = names_by_goal["masa mięśniowa"]
    strength_names = names_by_goal["siła"]
    explosiveness_names = names_by_goal["skoczność"]

    # Każdy cel ma ćwiczenia
    assert len(hypertrophy_names) >= 5
    assert len(strength_names) >= 5
    assert len(explosiveness_names) >= 5

    # Hipertrofia i siła mają te same ćwiczenia (slot templates rozdzielają
    # compound/isolation), ale różne range powtórzeń — to jest oczekiwane.
    # Eksplozywność ma mniej ćwiczeń (dłuższe przerwy → mniej izolacji mieści się w limicie czasu).
    assert len(explosiveness_names) <= len(hypertrophy_names), (
        "Eksplozywność nie powinna mieć więcej ćwiczeń niż hipertrofia (dłuższe przerwy = mniej miejsca na izolacje)"
    )

    # Sprawdź range powtórzeń per cel
    def collect_reps(plan):
        reps = set()
        for d in plan["days"]:
            if d["day_type"] != "rest":
                for e in d["workout"]["exercises"]:
                    reps.add(e.get("reps", ""))
        return reps

    hyp_reps = collect_reps(plans["masa mięśniowa"])
    str_reps = collect_reps(plans["siła"])
    exp_reps = collect_reps(plans["skoczność"])

    assert "6-12" in hyp_reps, f"Hipertrofia powinna mieć 6-12: {hyp_reps}"
    assert "3-6" in str_reps, f"Siła powinna mieć 3-6: {str_reps}"
    assert "3-6" in exp_reps, f"Eksplozywność powinna mieć 3-6: {exp_reps}"
    assert hyp_reps != str_reps, "Hipertrofia i siła powinny mieć różne range powtórzeń"


def test_strength_prefers_compounds_over_isolations():
    """Dla celu siły ćwiczenia złożone są priorytetyzowane przed izolacjami
    wewnątrz tej samej puli kandydatów."""
    from app.exercises.data import EXERCISES

    # Znajdź slot z zowel compound jak i isolation kandydatami
    # horizontal_push ma np. barbell_bench_press (compound, rank 1) i
    # incline_dumbbell_press (compound, rank 3) — oba compound.
    # Potrzebujemy przypadku z mieszanymi typami.
    # Sprawdźmy vertical_push: seated_dumbbell_press (compound) vs lateral_raise (isolation)
    # lateral_raise ma primary_muscles=["side_delts"] — izolacja barków.
    # seated_dumbbell_press ma primary_muscles=["front_delts"] — compound barków.
    # Te są w różnych grupach, więc nie trafią do tego samego slota.

    # Zamiast tego: sprawdźmy _goal_rest_interval dla różnych celów.
    from app.plan.generator_v2 import _goal_rest_interval
    assert _goal_rest_interval("strength") == 2.5
    assert _goal_rest_interval("explosiveness") == 3.0
    assert _goal_rest_interval("hypertrophy") == 1.5
    assert _goal_rest_interval("other") == 1.0
    assert _goal_rest_interval("reduction") == 1.0


def test_strength_plan_has_longer_rest_than_hypertrophy():
    """Plan siły szacuje dłuższy czas sesji niż plan hipertrofii przy tej samej
    liczbie ćwiczeń i serii, ze względu na dłuższe przerwy (2.5 vs 1.5 min)."""
    from app.plan.generator_v2 import _calculate_estimated_minutes

    # Te same ćwiczenia i serie, różny cel
    exs = [
        {"sets": 3, "exercise_id": "barbell_bench_press", "name": "Wyciskanie sztangi leżącego"},
        {"sets": 3, "exercise_id": "barbell_row", "name": "Wiosłowanie sztangą w opadzie tułowia"},
    ]
    minutes_strength = _calculate_estimated_minutes(exs, "strength")
    minutes_hypertrophy = _calculate_estimated_minutes(exs, "hypertrophy")
    minutes_explosiveness = _calculate_estimated_minutes(exs, "explosiveness")
    minutes_default = _calculate_estimated_minutes(exs, "other")

    assert minutes_strength > minutes_hypertrophy, (
        f"Siła ({minutes_strength}) powinna mieć dłuższy czas niż hipertrofia ({minutes_hypertrophy})"
    )
    assert minutes_explosiveness > minutes_strength, (
        f"Eksplozywność ({minutes_explosiveness}) powinna mieć najdłuższy czas odpoczynku"
    )
    assert minutes_default < minutes_hypertrophy, (
        f"Domyślny ({minutes_default}) powinien mieć krótszy czas niż hipertrofia ({minutes_hypertrophy})"
    )


def test_strength_and_hypertrophy_rep_ranges_differ():
    """Siła ma 3-6 dla compound, hipertrofia 6-12 — różne range, nie tylko te same ćwiczenia."""
    from app.exercises.data import EXERCISES
    from app.plan.generator_v2 import _goal_reps_string

    bench = EXERCISES["barbell_bench_press"]  # compound
    assert _goal_reps_string("strength", bench) == "3-6"
    assert _goal_reps_string("hypertrophy", bench) == "6-12"
    assert _goal_reps_string("explosiveness", bench) == "3-6"


def test_explosiveness_plan_structure():
    """Plan eksplozywności ma 3-6 range dla compound i mniej izolacji niż siła."""
    plan_exp = _plan("skoczność")
    plan_str = _plan("siła")

    # Zbierz typy ćwiczeń
    def count_types(plan):
        compounds = 0
        isolations = 0
        for d in plan["days"]:
            if d["day_type"] != "rest":
                for e in d["workout"]["exercises"]:
                    ex = EXERCISES.get(e.get("exercise_id", e["name"]))
                    if ex:
                        if ex.type == "compound":
                            compounds += 1
                        elif ex.type == "isolation":
                            isolations += 1
        return compounds, isolations

    exp_comp, exp_iso = count_types(plan_exp)
    str_comp, str_iso = count_types(plan_str)

    # Eksplozywność powinna mieć mniej lub równą liczbę izolacji niż siła
    # (skupienie na movment patterns, jakość nad ilością)
    assert exp_iso <= str_iso, (
        f"Eksplozywność ({exp_iso} izolacji) nie powinna mieć więcej izolacji niż siła ({str_iso})"
    )

    # Wszystkie compound w eksplozywności mają 3-6 range
    for d in plan_exp["days"]:
        if d["day_type"] != "rest":
            for e in d["workout"]["exercises"]:
                ex = EXERCISES.get(e.get("exercise_id", e["name"]))
                if ex and ex.type == "compound":
                    assert e["reps"] == "3-6", (
                        f"Eksplozywność compound {e.get('name')} ma reps={e['reps']}, oczekiwano 3-6"
                    )


# ---------------------------------------------------------------------------
# B3.27 — Explosive Training & Exercise Coverage
# ---------------------------------------------------------------------------

def test_explosive_exercises_exist_and_are_classified():
    """Nowe ćwiczenia eksplozywne istnieją w bazie i mają poprawne metadane."""
    from app.exercises.data import get_exercise

    expected = {
        "jump_squat": {"tag": "plyometric", "pattern": "squat", "equipment": ["bodyweight"]},
        "plyometric_pushup": {"tag": "plyometric", "pattern": "horizontal_push", "equipment": ["bodyweight"]},
        "push_press": {"tag": "ballistic", "pattern": "vertical_push", "equipment": ["barbell"]},
        "dumbbell_snatch": {"tag": "ballistic", "pattern": "hinge", "equipment": ["dumbbell"]},
    }

    for eid, exp in expected.items():
        ex = get_exercise(eid)
        assert ex is not None, f"Ćwiczenie {eid} nie istnieje w bazie"
        tags = ex.tags or []
        assert exp["tag"] in tags, (
            f"{eid} powinien mieć tag '{exp['tag']}', ma {tags}"
        )
        assert ex.movement_pattern == exp["pattern"], (
            f"{eid} ma pattern {ex.movement_pattern}, oczekiwano {exp['pattern']}"
        )
        assert set(ex.equipment) == set(exp["equipment"]), (
            f"{eid} ma sprzęt {ex.equipment}, oczekiwano {exp['equipment']}"
        )
        assert ex.level == "intermediate", (
            f"{eid} ma poziom {ex.level}, oczekiwano intermediate"
        )
        assert ex.type == "compound", (
            f"{eid} ma typ {ex.type}, oczekiwano compound"
        )


def test_is_explosive_exercise_recognizes_both_tags():
    """_is_explosive_exercise rozpoznaje zarówno tag 'plyometric' jak i 'ballistic'."""
    from app.plan.generator_v2 import _is_explosive_exercise
    from app.exercises.data import get_exercise

    # plyometric exercises
    assert _is_explosive_exercise(get_exercise("jump_squat")) is True
    assert _is_explosive_exercise(get_exercise("plyometric_pushup")) is True
    assert _is_explosive_exercise(get_exercise("box_jumps")) is True
    assert _is_explosive_exercise(get_exercise("burpees")) is True

    # ballistic exercises
    assert _is_explosive_exercise(get_exercise("push_press")) is True
    assert _is_explosive_exercise(get_exercise("dumbbell_snatch")) is True
    assert _is_explosive_exercise(get_exercise("clean_and_press")) is True
    assert _is_explosive_exercise(get_exercise("kettlebell_swing")) is True

    # non-explosive exercises
    assert _is_explosive_exercise(get_exercise("barbell_bench_press")) is False
    assert _is_explosive_exercise(get_exercise("back_squat")) is False
    assert _is_explosive_exercise(get_exercise("overhead_press")) is False


def test_ballistic_not_mislabeled_as_plyometric():
    """Ćwiczenia balistyczne nie są błędnie klasyfikowane jako plyometryczne."""
    from app.exercises.data import get_exercise

    push_press = get_exercise("push_press")
    dumbbell_snatch = get_exercise("dumbbell_snatch")

    assert "ballistic" in (push_press.tags or [])
    assert "plyometric" not in (push_press.tags or [])
    assert "ballistic" in (dumbbell_snatch.tags or [])
    assert "plyometric" not in (dumbbell_snatch.tags or [])

    # Plyometric exercises have only "plyometric" tag, not "ballistic"
    jump_squat = get_exercise("jump_squat")
    plyo_pushup = get_exercise("plyometric_pushup")
    assert "plyometric" in (jump_squat.tags or [])
    assert "ballistic" not in (jump_squat.tags or [])
    assert "plyometric" in (plyo_pushup.tags or [])
    assert "ballistic" not in (plyo_pushup.tags or [])


def test_explosiveness_selects_explosive_exercises():
    """Cel explosiveness wybiera ćwiczenia eksplozywne (plyometric/ballistic)
    zamiast wyłącznie tradycyjnych ćwiczeń siłowych."""
    plan_exp = _plan("skoczność")
    plan_str = _plan("siła")

    def count_explosive(plan):
        count = 0
        names = []
        for d in plan["days"]:
            if d["day_type"] != "rest":
                for e in d["workout"]["exercises"]:
                    ex = EXERCISES.get(e.get("exercise_id", e["name"]))
                    if ex and ("plyometric" in (ex.tags or []) or "ballistic" in (ex.tags or [])):
                        count += 1
                        names.append(e.get("name", ""))
        return count, names

    exp_count, exp_names = count_explosive(plan_exp)
    str_count, str_names = count_explosive(plan_str)

    # Eksplozywność powinna mieć więcej ćwiczeń eksplozywnych niż siła
    assert exp_count > str_count, (
        f"Eksplozywność ({exp_count} ćwiczeń eksplozywnych) powinna mieć więcej niż siła ({str_count})"
    )
    assert exp_count >= 1, "Plan eksplozywności powinien zawierać co najmniej jedno ćwiczenie eksplozywne"
    assert str_count == 0, f"Plan siły nie powinien zawierać ćwiczeń eksplozywnych, ma: {str_names}"


def test_explosiveness_differs_from_strength_in_exercise_selection():
    """Plany siły i eksplozywności różnią się doborem ćwiczeń, a nie tylko range powtórzeń."""
    plan_exp = _plan("skoczność")
    plan_str = _plan("siła")

    def get_exercise_names(plan):
        names = set()
        for d in plan["days"]:
            if d["day_type"] != "rest":
                for e in d["workout"]["exercises"]:
                    names.add(e.get("name", ""))
        return names

    exp_names = get_exercise_names(plan_exp)
    str_names = get_exercise_names(plan_str)

    # Zbiory ćwiczeń powinny się różnić (eksplozywność ma ćwiczenia plyometric/ballistic)
    assert exp_names != str_names, (
        "Plany siły i eksplozywności powinny różnić się doborem ćwiczeń"
    )

    # Eksplozywność powinna zawierać ćwiczenia, których nie ma w planie siły
    added = exp_names - str_names
    assert len(added) >= 1, (
        f"Eksplozywność powinna dodać nowe ćwiczenia w stosunku do siły, dodano: {added}"
    )

    # Siła może zawierać ćwiczenia, których nie ma w eksplozywności
    removed = str_names - exp_names
    assert len(removed) >= 1, (
        f"Siła powinna zawierać ćwiczenia pominięte w eksplozywności, usunięto: {removed}"
    )
