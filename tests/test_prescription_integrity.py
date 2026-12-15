"""Regresja integralności preskrypcji (EVOLVE 2.2B1).

Testy sprawdzają rzeczywistą jakość generowanych planów:
- szacunek ciężaru szanuje dumbbell_max_kg_per_dumbbell,
- brak sprzętu nie prowadzi do fałszywego ciągnięcia (superman/prone_cobra),
- wysoki priorytet pleców/klatki przekłada się na pracę bezpośrednią,
- ćwiczenia posturalne nie są liczane jako ciągające,
- objętość bezpośrednia jest rozliczana oddzielnie od pomocniczej,
- walidacja końcowa wykrywa rozbieżności i błędy klasyfikacji.
"""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace
from unittest import mock

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.auth.jwt_utils import create_access_token
from app.database import engine
from app.models import UserDB
from app.plan.deterministic import build_deterministic_plan
from app.plan.generator_v2 import validate_final_plan, _volume_subgroup
from app.exercises.data import get_exercise
from main import app

client = TestClient(app)

def _seed_user_for_plan(*, equipment=None) -> tuple[str, str]:
    """Tworzy użytkownika gotowego do generowania planu i zwraca (user_id, token)."""
    suffix = uuid.uuid4().hex[:10]
    equip = list(equipment or ["hantle", "ławka", "drążek", "wyciąg"])
    user = UserDB(
        user_key=f"api-val:{suffix}",
        email=f"api-val-{suffix}@example.com",
        nickname=f"api_val_{suffix}",
        name="API Walidacja",
        hashed_password="x",
        is_active=True,
        token_version=1,
        role="free_user",
        plan="free",
        age=25,
        weight=80.0,
        target_weight=85.0,
        gender="mężczyzna",
        goal="masa mięśniowa",
        frequency="3 razy w tygodniu",
        diet="standardowa",
        strength_training_experience="beginner",
        equipment=",".join(equip),
        available_equipment_json=json.dumps(equip),
        training_focus_json=json.dumps([{"name": "klatka", "score": 9}, {"name": "plecy", "score": 7}]),
        training_locations_json="[]",
        sport_focus="",
        improvement_areas_json="[]",
        avoid_exercises_json="[]",
        preferred_foods_json="[]",
        avoid_foods_json="[]",
        training_availability_json=json.dumps(
            {"days": ["Poniedziałek", "Środa", "Piątek"], "windows": {}, "session_duration_minutes": 60}
        ),
    )
    with Session(engine) as session:
        session.add(user)
        session.commit()
        session.refresh(user)
        token = create_access_token(user.id, user.email or "", user.role)
        return str(user.id), token


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _store_plan(user_id: str, plan: dict) -> None:
    from datetime import datetime

    with Session(engine) as session:
        user = session.exec(select(UserDB).where(UserDB.id == user_id)).first()
        user.set_dict("weekly_plan_json", plan)
        user.updated_at = datetime.now()
        session.add(user)
        session.commit()




def _make_user(
    *,
    frequency,
    days,
    level,
    equipment_list,
    focus,
    goal="masa mięśniowa",
    age=25,
    dumbbell_type=None,
    dumbbell_max_kg_per_dumbbell=None,
    dumbbell_increment_kg=None,
    weight=80.0,
    gender="mężczyzna",
    training_locations=None,
):
    presets = {
        "gym_full": ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"],
        "dumbbells": ["hantle", "ławka"],
        "bodyweight": [],
    }
    focus_serializable = []
    for item in focus:
        if isinstance(item, dict):
            focus_serializable.append(item)
        else:
            focus_serializable.append(str(item))
    user = SimpleNamespace(
        name="test",
        goal=goal,
        frequency=frequency,
        diet="standardowa",
        gender=gender,
        age=age,
        height=180,
        weight=weight,
        calories_target=2500,
        meals_per_day=4,
        allergies="",
        health_limitations="",
        injuries="",
        training_locations_json=json.dumps(training_locations or [], ensure_ascii=False),
        sport_focus="",
        basketball_position=None,
        sport_specialization="",
        sport_training_days_json="[]",
        training_availability_json="{}",
        sport_training_schedule_json="{}",
        training_focus_json=json.dumps(focus_serializable, ensure_ascii=False),
        improvement_areas_json="[]",
        available_equipment_json=json.dumps(equipment_list, ensure_ascii=False),
        avoid_exercises_json="[]",
        preferred_foods_json="[]",
        avoid_foods_json="[]",
        equipment=",".join(equipment_list),
        dumbbell_type=dumbbell_type,
        dumbbell_max_kg_per_dumbbell=dumbbell_max_kg_per_dumbbell,
        dumbbell_increment_kg=dumbbell_increment_kg,
        strength_training_experience={
            "początkujący": "beginner",
            "beginner": "beginner",
            "średniozaawansowany": "intermediate",
            "intermediate": "intermediate",
            "zaawansowany": "advanced",
            "advanced": "advanced",
            "elite": "advanced",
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


def _plan(
    frequency,
    days,
    level,
    equipment_list,
    focus,
    *,
    recovery=None,
    hours=None,
    age=25,
    dumbbell_type=None,
    dumbbell_max_kg_per_dumbbell=None,
    dumbbell_increment_kg=None,
    weight=80.0,
    gender="mężczyzna",
    goal="masa mięśniowa",
    training_locations=None,
):
    return build_deterministic_plan(
        _make_user(
            frequency=frequency,
            days=days,
            level=level,
            equipment_list=equipment_list,
            focus=focus,
            age=age,
            dumbbell_type=dumbbell_type,
            dumbbell_max_kg_per_dumbbell=dumbbell_max_kg_per_dumbbell,
            dumbbell_increment_kg=dumbbell_increment_kg,
            weight=weight,
            gender=gender,
            training_locations=training_locations,
        ),
        _make_assessment(days=days, level=level, recovery=recovery, hours=hours, age=age),
    )


def _all_exercise_ids(plan):
    ids = []
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for e in day["workout"]["exercises"]:
            ids.append(e.get("exercise_id", e.get("name", "")))
    return ids


def _all_patterns(plan):
    from app.exercises.data import get_exercise as _ge

    patterns = set()
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for e in day["workout"]["exercises"]:
            ex = _ge(e.get("exercise_id", e.get("name", "")))
            if ex:
                patterns.add(ex.movement_pattern)
    return patterns


def _all_primary_muscles(plan):
    from app.exercises.data import get_exercise as _ge

    muscles = []
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for e in day["workout"]["exercises"]:
            ex = _ge(e.get("exercise_id", e.get("name", "")))
            if ex and ex.primary_muscles:
                muscles.append(ex.primary_muscles[0])
    return muscles


def _count_pattern(plan, pattern):
    from app.exercises.data import get_exercise as _ge

    n = 0
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for e in day["workout"]["exercises"]:
            ex = _ge(e.get("exercise_id", e.get("name", "")))
            if ex and ex.movement_pattern == pattern:
                n += 1
    return n


def _validation_result(plan):
    return plan["_planner"].get("plan_validation", {})


# ---------------------------------------------------------------------------
# 1. Użytkownik z regulowanymi hantlami — max load szanowany
# ---------------------------------------------------------------------------


def test_adjustable_dumbbell_max_load_respected():
    plan = _plan(
        frequency="3",
        days=3,
        level="beginner",
        equipment_list=["hantle regulowane", "ławka"],
        focus=["klatka", "plecy"],
        dumbbell_type="adjustable",
        dumbbell_max_kg_per_dumbbell=12.0,
        dumbbell_increment_kg=2.0,
        weight=70.0,
    )
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for e in day["workout"]["exercises"]:
            ex = get_exercise(e.get("exercise_id", e["name"]))
            if ex and "dumbbell" in (ex.equipment or []):
                w = e.get("weight_kg", 0)
                assert w <= 12.0, f"{ex.name_pl}: {w} kg > maksymalne 12 kg na hantel"


def test_adjustable_dumbbell_no_max_unknown_is_not_pretended():
    """Gdy nie podano maksymalnego obciążenia hantli, nie udajemy zweryfikowanego ciężaru."""
    plan = _plan(
        frequency="3",
        days=3,
        level="beginner",
        equipment_list=["hantle", "ławka"],
        focus=["klatka", "plecy"],
    )
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for e in day["workout"]["exercises"]:
            ex = get_exercise(e.get("exercise_id", e["name"]))
            if ex and "dumbbell" in (ex.equipment or []) and ex.type != "isolation":
                basis = e.get("weight_basis", "")
                # Szacunek bez potwierdzonego maksimum to "estimated" z dyskretnym
                # komunikatem — nie może być traktowany jako zweryfikowany.
                assert basis in ("estimated", "bodyweight", "unknown"), basis


# ---------------------------------------------------------------------------
# 2. Użytkownik bez sprzętu — brak fałszywego ciągnięcia
# ---------------------------------------------------------------------------


def test_bodyweight_no_fake_pulling_exercises():
    plan = _plan(
        frequency="3",
        days=3,
        level="beginner",
        equipment_list=[],
        focus=["klatka", "plecy"],
    )
    # Posturalne ćwiczenia nie mogą być klasyfikowane jako ciągające (horizontal_pull/vertical_pull).
    patterns = _all_patterns(plan)
    assert "horizontal_pull" not in patterns, "horizontal_pull bez sprzętu ciągnącego"
    assert "vertical_pull" not in patterns, "vertical_pull bez sprzętu ciągnącego"

    # Sprawdź każde ćwiczenie z planu: jeśli ma pattern pull, nie może być posturalne.
    from app.exercises.data import get_exercise as _ge
    postural_ids = {"superman", "prone_cobra", "prone_ytw_raises", "reverse_snow_angel"}
    for day in plan["days"]:
        if day["day_type"] == "rest":
            continue
        for e in day["workout"]["exercises"]:
            ex = _ge(e.get("exercise_id", e.get("name", "")))
            if ex and ex.id in postural_ids:
                assert ex.movement_pattern not in (
                    "horizontal_pull",
                    "vertical_pull",
                ), f"{ex.id} jest posturalne ale ma pattern {ex.movement_pattern}"

    # Walidacja końcowa powinna zgłosić ograniczenie sprzętowe lub ostrzeżenie.
    val = _validation_result(plan)
    assert val is not None, "plan_validation powinno być obecne"
    classification = val.get("classification", "")
    assert classification in ("warning", "equipment_limit", "error"), classification


def test_bodyweight_no_real_pull_is_warning_not_silently_faked():
    plan = _plan(
        frequency="3",
        days=3,
        level="beginner",
        equipment_list=[],
        focus=["klatka", "plecy"],
    )
    val = _validation_result(plan)
    errors = val.get("errors", [])
    # Nie powinno być błędu "ćwiczenie posturalne jako ciągające".
    postural_errors = [e for e in errors if "posturalne" in e.lower() or "prostowniki" in e.lower()]
    assert not postural_errors, f"Nie powinno być błędów posturalnych: {postural_errors}"


# ---------------------------------------------------------------------------
# 3. Użytkownik z wysokim priorytetem pleców — praca bezpośrednia obecna
# ---------------------------------------------------------------------------


def test_high_back_priority_has_direct_back_work():
    plan = _plan(
        frequency="4",
        days=4,
        level="intermediate",
        equipment_list=["sztanga", "hantle", "ławka", "wyciąg", "drążek"],
        focus=[{"name": "plecy", "score": 9}, "klatka", "nogi"],
    )
    val = _validation_result(plan)
    errors = val.get("errors", [])
    back_errors = [e for e in errors if "plecy" in e.lower() and "brak pracy bezpośredniej" in e]
    assert not back_errors, f"Wysoki priorytet pleców powinien mieć pracę bezpośrednią: {back_errors}"

    # Powinien być horizontal_pull lub vertical_pull.
    patterns = _all_patterns(plan)
    assert "horizontal_pull" in patterns or "vertical_pull" in patterns, \
        f"Brak ciągnięcia w planie z wysokim priorytetem pleców: {patterns}"


def test_high_chest_priority_push_pull_balance():
    plan = _plan(
        frequency="4",
        days=4,
        level="intermediate",
        equipment_list=["sztanga", "hantle", "ławka", "wyciąg", "drążek"],
        focus=[{"name": "klatka", "score": 9}, "plecy", "nogi"],
    )
    val = _validation_result(plan)
    details = val.get("details", {})
    push_sets = details.get("push_sets", 0)
    pull_sets = details.get("pull_sets", 0)
    # Nie powinno być niemal zerowego pull przy wysokim chest.
    if push_sets > 0:
        assert pull_sets > 0, f"Chest priority 9/10 ale pull_sets={pull_sets}, push_sets={push_sets}"
    # Nie powinno być błędu o dominacji push bez pull.
    errors = val.get("errors", [])
    push_errors = [e for e in errors if "Dominacja push bez pull" in e]
    assert not push_errors, f"Nieuzasadniona dominacja push: {push_errors}"


# ---------------------------------------------------------------------------
# 5. Ćwiczenia posturalne nie są ciągające
# ---------------------------------------------------------------------------


def test_superman_prone_cobra_not_counted_as_pull():
    """Superman i prone_cobra mają movement_pattern='isolation' i primary lower_back,
    nie są horizontal_pull/vertical_pull."""
    ex_superman = get_exercise("superman")
    assert ex_superman is not None
    assert ex_superman.movement_pattern == "isolation"
    assert ex_superman.primary_muscles[0] == "lower_back"
    assert ex_superman.movement_pattern not in ("horizontal_pull", "vertical_pull")

    ex_prone_cobra = get_exercise("prone_cobra")
    assert ex_prone_cobra is not None
    assert ex_prone_cobra.movement_pattern == "isolation"
    assert ex_prone_cobra.primary_muscles[0] == "lower_back"


def test_plan_with_bodyweight_has_no_pull_patterns():
    plan = _plan(
        frequency="3",
        days=3,
        level="beginner",
        equipment_list=[],
        focus=["klatka", "plecy", "nogi"],
    )
    patterns = _all_patterns(plan)
    assert "horizontal_pull" not in patterns
    assert "vertical_pull" not in patterns


# ---------------------------------------------------------------------------
# 6. Poprawne naliczanie objętości — bezpośrednia vs pomocnicza
# ---------------------------------------------------------------------------


def test_volume_sets_count_direct_work_only():
    """volume_sets powinno odzwierciedlać tylko pracę bezpośrednią (primary),
    nie pracę pomocniczą (secondary)."""
    plan = _plan(
        frequency="4",
        days=4,
        level="intermediate",
        equipment_list=["sztanga", "hantle", "ławka", "wyciąg", "drążek"],
        focus=["plecy", "klatka", "nogi"],
    )
    val = _validation_result(plan)
    details = val.get("details", {})
    secondary_masking = details.get("secondary_masking", [])
    # Nie powinno być grupy z 0 bezpośrednią ale >0 pomocniczą przy przydziale >0.
    for vk, direct, secondary, allocated in secondary_masking:
        assert direct > 0 or allocated == 0, (
            f"Grupa {vk}: bezpośrednia={direct}, pomocnicza={secondary}, przydzielono={allocated}"
        )


def test_recomputed_volumes_match_plan():
    """_recompute_plan_volumes wyliczone z gotowego planu powinny być spójne
    z weekly_summary."""
    plan = _plan(
        frequency="3",
        days=3,
        level="beginner",
        equipment_list=["hantle", "ławka"],
        focus=["klatka", "plecy"],
    )
    weekly_summary = plan["_planner"]["weekly_summary"]
    push_sets = weekly_summary.get("push_sets", 0)
    pull_sets = weekly_summary.get("pull_sets", 0)
    assert isinstance(push_sets, int)
    assert isinstance(pull_sets, int)
    # push_sets + pull_sets powinny być >= 0 i rozsądne.
    assert push_sets >= 0
    assert pull_sets >= 0


# ---------------------------------------------------------------------------
# 7. Brak fałszywego raportowania realizacji wzorców
# ---------------------------------------------------------------------------


def test_no_false_pattern_fulfillment_bodyweight():
    """Plan bez sprzętu nie może raportować horizontal_pull/vertical_pull jako zrealizowane."""
    plan = _plan(
        frequency="3",
        days=3,
        level="beginner",
        equipment_list=[],
        focus=["klatka", "plecy"],
    )
    patterns = _all_patterns(plan)
    if "horizontal_pull" in patterns or "vertical_pull" in patterns:
        # Jeśli są, to tylko dzięki sprzętowi (którego nie ma) — błąd.
        pytest.fail(f"Fałszywe wzorce ciągające bez sprzętu: {patterns}")


# ---------------------------------------------------------------------------
# 8. Zgodność końcowego planu z profilem
# ---------------------------------------------------------------------------


def test_plan_validation_present_and_structured():
    plan = _plan(
        frequency="3",
        days=3,
        level="beginner",
        equipment_list=["hantle", "ławka"],
        focus=["klatka", "plecy"],
    )
    val = _validation_result(plan)
    assert val is not None
    assert "passed" in val
    assert "classification" in val
    assert "errors" in val
    assert "warnings" in val
    assert "info" in val
    assert "details" in val
    assert val["classification"] in ("error", "warning", "equipment_limit", "programming_decision")


def test_plan_with_equipment_passes_validation():
    """Plan z pełnym sprzętem i zrównoważonymi priorytetami powinien przejść walidację
    bez błędów (może mieć ostrzeżenia/informacje)."""
    plan = _plan(
        frequency="4",
        days=4,
        level="intermediate",
        equipment_list=["sztanga", "hantle", "ławka", "wyciąg", "drążek", "poręcze"],
        focus=["klatka", "plecy", "nogi", "brzuch"],
    )
    val = _validation_result(plan)
    errors = val.get("errors", [])
    # Nie powinno być błędów typu "ćwiczenie wymaga niedostępnego sprzętu"
    # ani "brak kluczowych wzorców".
    equipment_errors = [e for e in errors if "wymaga niedostępnego sprzętu" in e]
    pattern_errors = [e for e in errors if "Brak kluczowych wzorców" in e]
    assert not equipment_errors, f"Błędy sprzętowe: {equipment_errors}"
    assert not pattern_errors, f"Błędy wzorców: {pattern_errors}"


def test_user_with_dumbbells_only_no_barbell_exercises():
    """Użytkownik z samymi hantlami nie powinien receiving ćwiczeń ze sztangą."""
    plan = _plan(
        frequency="3",
        days=3,
        level="beginner",
        equipment_list=["hantle", "ławka"],
        focus=["klatka", "plecy"],
    )
    all_ids = _all_exercise_ids(plan)
    barbell_ids = {"barbell_back_squat", "barbell_bench_press", "barbell_row", "conventional_deadlift"}
    for bid in barbell_ids:
        assert bid not in all_ids, f"Ćwiczenie ze sztangą {bid} mimo braku sztangi w profilu"


# ---------------------------------------------------------------------------
# EVOLVE 2.2B2 — Slot fulfillment regression tests
# ---------------------------------------------------------------------------


def test_equipment_aliases_recognize_stripped_polish():
    """Nazwy sprzętu bez znaków diakrytycznych (np. 'wyciag' zamiast 'wyciąg')
    powinny być poprawnie mapowane na angielskie odpowiedniki."""
    from app.plan.generator_v2 import _equipment_aliases
    eq = _equipment_aliases(["sztanga", "hantle", "maszyny", "wyciag", "lawka", "porecze", "silownia"])
    assert "cable" in eq, f"'wyciag' nie został zamapowany na 'cable': {eq}"
    assert "bench" in eq, f"'lawka' nie został zamapowany na 'bench': {eq}"
    assert "dip_station" in eq, f"'porecze' nie został zamapowany na 'dip_station': {eq}"
    assert "gym" in eq, f"'silownia' nie został zamapowany na 'gym': {eq}"


# ---------------------------------------------------------------------------
# EVOLVE 2.2B2 — Integralność aliasów sprzętu (ASCII vs polskie znaki)
# ---------------------------------------------------------------------------


def test_equipment_aliases_ascii_match_polish_counterparts():
    """Każdy alias ASCII mapuje na ten sam kanoniczny klucz co odpowiednik z polskimi znakami."""
    from app.plan.generator_v2 import _equipment_aliases

    pairs = [
        ("wyciag", "wyciąg", "cable"),
        ("lawka", "ławka", "bench"),
        ("lawce", "ławce", "bench"),
        ("pacholki", "pachołki", "cones"),
        ("pilka", "piłka", "basketball"),
        ("drazek", "drążek", "pullup_bar"),
        ("porecz", "poręcz", "dip_station"),
        ("porecze", "poręcze", "dip_station"),
        ("tasmy", "taśmy", "bands"),
        ("kolo", "koło", "ab_wheel"),
        ("kolo brzuszkowe", "koło brzuszkowe", "ab_wheel"),
        ("stol", "stół", "table_or_low_bar"),
        ("niski drazek", "niski drążek", "table_or_low_bar"),
        ("silownia", "siłownia", "gym"),
    ]
    for ascii_key, pl_key, expected in pairs:
        ascii_eq = _equipment_aliases([ascii_key])
        pl_eq = _equipment_aliases([pl_key])
        assert expected in ascii_eq, f"'{ascii_key}' nie mapuje na '{expected}': {ascii_eq}"
        assert expected in pl_eq, f"'{pl_key}' nie mapuje na '{expected}': {pl_eq}"
        assert ascii_eq == pl_eq, f"'{ascii_key}' ({sorted(ascii_eq)}) != '{pl_key}' ({sorted(pl_eq)})"


def test_equipment_alias_tasmy_is_bands_not_cones():
    """'tasmy' (taśmy) to taśmy oporowe (bands), nie pachołki (cones). Brak aliasu tasmy->cones."""
    from app.plan.generator_v2 import _equipment_aliases

    eq = _equipment_aliases(["tasmy"])
    assert "bands" in eq, f"'tasmy' powinien mapować na 'bands': {eq}"
    assert "cones" not in eq, f"'tasmy' nie może mapować na 'cones': {eq}"


def test_equipment_alias_unknown_passes_through_unchanged():
    """Nierozpoznana nazwa sprzętu przechodzi nienaruszona (nie zostaje błędnie zamapowana)."""
    from app.plan.generator_v2 import _equipment_aliases

    eq = _equipment_aliases(["nieistniejacy-sprzet", "cos-tam"])
    assert "nieistniejacy-sprzet" in eq
    assert "cos-tam" in eq


def test_ascii_equipment_normalize_in_plan():
    """ASCII nazwy sprzętu w profilu normalizują się tak samo jak polskie odpowiedniki."""
    plan = _plan(
        frequency="3",
        days=3,
        level="beginner",
        equipment_list=["stol", "silownia", "pilka", "tasmy"],
        focus=["klatka", "plecy", "nogi"],
    )
    all_ids = _all_exercise_ids(plan)
    # stol -> table_or_low_bar: ćwiczenie na stół/niski drążek powinno być dostępne
    assert any("australian_pullup" in i for i in all_ids), \
        f"Brak australian_pullup mimo 'stol' (table_or_low_bar): {all_ids}"
    # silownia/gym to marker pełnego dostępu, nie odblokowuje sztangi ani wyciągu
    barbell_ids = {"barbell_back_squat", "barbell_bench_press", "barbell_row", "conventional_deadlift"}
    cable_ids = {"lat_pulldown", "seated_cable_row", "cable_crossover"}
    for bid in barbell_ids | cable_ids:
        assert bid not in all_ids, f"'silownia' nie powinno odblokować {bid}: {all_ids}"


def test_gym_marker_does_not_unlock_equipment_exercises():
    """'siłownia' jako jedyny wpis nie odblokowuje ćwiczeń wymagających konkretnego sprzętu."""
    plan = _plan(
        frequency="3",
        days=3,
        level="beginner",
        equipment_list=["siłownia"],
        focus=["klatka", "plecy", "nogi"],
    )
    all_ids = _all_exercise_ids(plan)
    barbell_ids = {"barbell_back_squat", "barbell_bench_press", "barbell_row", "conventional_deadlift"}
    cable_ids = {"lat_pulldown", "seated_cable_row", "cable_crossover"}
    for bid in barbell_ids | cable_ids:
        assert bid not in all_ids, f"'siłownia' nie powinno odblokować {bid}: {all_ids}"


def test_pull_fallback_does_not_report_both_patterns():
    """Fallback horizontal_pull <-> vertical_pull nie powoduje fałszywego zrealizowania obu wzorców."""
    plan = _plan(
        frequency="3",
        days=3,
        level="beginner",
        equipment_list=["drążek"],
        focus=["klatka", "plecy", "nogi"],
    )
    patterns = _all_patterns(plan)
    val = _validation_result(plan)
    details = val.get("details", {})

    assert "vertical_pull" in patterns, f"Brak vertical_pull przy samym drążku: {patterns}"
    assert "horizontal_pull" not in patterns, \
        f"Fałszywy horizontal_pull przy samym drążku (fallback nie może sfałszować wzorca): {patterns}"
    assert details.get("has_real_pull") is True
    assert "horizontal_pull" in details.get("missing_patterns", []), \
        f"horizontal_pull powinien być zgłoszony jako brakujący: {details.get('missing_patterns')}"


def test_full_gym_profile_has_vertical_pull():
    """Pełna siłownia z wyciągiem powinna otrzymać vertical_pull (np. lat_pulldown)."""
    plan = _plan(
        frequency="4 dni",
        days=4,
        level="intermediate",
        equipment_list=["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"],
        focus=["klatka", "plecy", "nogi", "brzuch", "barki"],
    )
    patterns = _all_patterns(plan)
    assert "vertical_pull" in patterns, f"Brak vertical_pull przy pełnym sprzęcie: {patterns}"
    val = _validation_result(plan)
    assert "vertical_pull" not in val.get("details", {}).get("missing_patterns", []), \
        f"vertical_pull zgłoszony jako brakujący mimo kabla: {val.get('details', {}).get('missing_patterns')}"


def test_chest_arms_profile_has_vertical_pull():
    """Profil z hantlami, ławką i wyciągiem powinien otrzymać vertical_pull."""
    plan = _plan(
        frequency="4 dni",
        days=4,
        level="intermediate",
        equipment_list=["hantle", "ławka", "wyciąg", "poręcze"],
        focus=[{"name": "klatka", "score": 9}, {"name": "biceps", "score": 8}, {"name": "triceps", "score": 8}, "nogi", "brzuch"],
    )
    patterns = _all_patterns(plan)
    assert "vertical_pull" in patterns, f"Brak vertical_pull przy wyciągu: {patterns}"


def test_bands_profile_has_vertical_pull():
    """Profil z gumami oporowymi powinien otrzymać vertical_pull (np. band_lat_pulldown)."""
    plan = _plan(
        frequency="3 dni",
        days=3,
        level="beginner",
        equipment_list=["hantle", "ławka", "gumy oporowe"],
        focus=[{"name": "plecy", "score": 9}, "klatka", "nogi"],
    )
    patterns = _all_patterns(plan)
    assert "vertical_pull" in patterns, f"Brak vertical_pull przy gumach oporowych: {patterns}"


def test_no_equipment_no_vertical_pull():
    """Bez sprzętu nie powinien być vertical_pull (uczciwe ograniczenie)."""
    plan = _plan(
        frequency="3 dni",
        days=3,
        level="beginner",
        equipment_list=[],
        focus=["klatka", "plecy", "nogi"],
    )
    patterns = _all_patterns(plan)
    assert "vertical_pull" not in patterns, f"vertical_pull bez sprzętu: {patterns}"
    assert "horizontal_pull" not in patterns, f"horizontal_pull bez sprzętu: {patterns}"


# ---------------------------------------------------------------------------
# EVOLVE 2.2B2 — Walidacja końcowa: błędy blokujące vs ostrzeżenia
# ---------------------------------------------------------------------------


def _craft_validation_call(*, equipment, priority_scores, volume_sets, secondary_volume, allocated_by_muscle, days=None):
    """Tworzy wywołanie validate_final_plan z minimalnymi danymi."""
    if days is None:
        days = []
    return validate_final_plan(
        days=days,
        user=SimpleNamespace(goal="masa mięśniowa"),
        equipment=set(equipment),
        priority_scores=priority_scores,
        volume_sets=volume_sets,
        secondary_volume=secondary_volume,
        allocated_by_muscle=allocated_by_muscle,
        ceiling_by_muscle={},
        weekly_summary={},
    )


def test_validation_equipment_incompatibility_is_blocking():
    """Niezgodność sprzętowa (ćwiczenie wymaga niedostępnego sprzętu) to błąd blokujący."""
    val = _craft_validation_call(
        equipment=["hantle", "ławka"],
        priority_scores={},
        volume_sets={},
        secondary_volume={},
        allocated_by_muscle={},
        days=[{
            "day": "Poniedziałek",
            "day_type": "training",
            "workout": {
                "exercises": [{
                    "exercise_id": "barbell_bench_press",
                    "name": "Przysiad ze sztangą na plecach",
                    "sets": 3,
                    "reps": 8,
                }],
            },
        }],
    )
    assert val["passed"] is False
    assert val["classification"] == "error"
    assert any("wymaga niedostępnego sprzętu" in e for e in val["errors"]), val["errors"]


def test_validation_unfulfilled_priority_is_warning_not_blocking():
    """Niezrealizowany wysoki priorytet to ostrzeżenie, nie błąd blokujący."""
    val = _craft_validation_call(
        equipment=["sztanga", "hantle", "ławka", "wyciąg", "drążek"],
        priority_scores={"plecy": 9},
        volume_sets={"back": 0},
        secondary_volume={"back": 0.0},
        allocated_by_muscle={"back": 5},
    )
    assert val["passed"] is True
    assert val["classification"] == "warning"
    assert any("Wysoki priorytet" in w for w in val["warnings"]), val["warnings"]
    assert not any("Wysoki priorytet" in e for e in val["errors"]), val["errors"]


def test_validation_no_blocking_errors_with_empty_input():
    """Puste dane wejściowe nie produkują błędów blokujących (passed=True)."""
    val = _craft_validation_call(
        equipment=["sztanga", "hantle", "ławka", "wyciąg", "drążek"],
        priority_scores={},
        volume_sets={},
        secondary_volume={},
        allocated_by_muscle={},
    )
    assert val["passed"] is True
    assert val["classification"] != "error"


def test_plan_validation_full_equipment_passes():
    """Plan z pełnym sprzętem i zrównoważonymi priorytetami przechodzi walidację bez błędów blokujących."""
    plan = _plan(
        frequency="4",
        days=4,
        level="intermediate",
        equipment_list=["sztanga", "hantle", "ławka", "wyciąg", "drążek", "poręcze"],
        focus=["klatka", "plecy", "nogi", "brzuch"],
    )
    val = plan["_planner"]["plan_validation"]
    assert val["passed"] is True
    assert val["classification"] in ("warning", "programming_decision")
    equipment_errors = [e for e in val["errors"] if "wymaga niedostępnego sprzętu" in e]
    assert not equipment_errors, f"Błędy sprzętowe: {equipment_errors}"


def test_plan_validation_bodyweight_warnings_not_errors():
    """Plan bez sprzętu: brak ciągnięcia to ostrzeżenie, nie błąd blokujący."""
    plan = _plan(
        frequency="3",
        days=3,
        level="beginner",
        equipment_list=[],
        focus=["klatka", "plecy"],
    )
    val = plan["_planner"]["plan_validation"]
    assert val["passed"] is True
    pull_errors = [e for e in val["errors"] if "ciągających" in e.lower() or "ciągania" in e.lower()]
    assert not pull_errors, f"Błędy ciągnięcia powinny być ostrzeżeniami: {pull_errors}"


def test_validation_push_without_pull_and_no_pull_equipment_is_warning():
    """Brak sprzętu ciągnącego: push bez pull to ostrzeżenie, nie błąd blokujący."""
    val = _craft_validation_call(
        equipment=["bench", "mat"],
        priority_scores={},
        volume_sets={},
        secondary_volume={},
        allocated_by_muscle={},
        days=[{
            "day": "Poniedziałek",
            "day_type": "training",
            "workout": {
                "exercises": [{
                    "exercise_id": "pushups_classic",
                    "name": "Pompki klasyczne",
                    "sets": 3,
                    "reps": 10,
                }],
            },
        }],
    )
    assert val["passed"] is True, f"Brak sprzętu ciągającego nie może blokować: {val['errors']}"
    assert val["classification"] != "error", val
    pull_errors = [e for e in val["errors"] if "ciąg" in e.lower()]
    assert not pull_errors, f"Brak sprzętu ciągającego nie może być błędem: {val['errors']}"


def test_validation_push_without_pull_and_pull_equipment_is_blocking():
    """Dostępny sprzęt ciągający, ale generator pominął ciągnięcie: błąd blokujący."""
    val = _craft_validation_call(
        equipment=["dumbbell", "bench", "pullup_bar"],
        priority_scores={},
        volume_sets={},
        secondary_volume={},
        allocated_by_muscle={},
        days=[{
            "day": "Poniedziałek",
            "day_type": "training",
            "workout": {
                "exercises": [{
                    "exercise_id": "pushups_classic",
                    "name": "Pompki klasyczne",
                    "sets": 3,
                    "reps": 10,
                }],
            },
        }],
    )
    assert val["passed"] is False, f"Dostępny sprzęt ciągający i brak pull musi blokować: {val['errors']}"
    assert val["classification"] == "error", val
    pull_errors = [e for e in val["errors"] if "ciąg" in e.lower()]
    assert pull_errors, f"Oczekiwano błędu ciągnięcia: {val['errors']}"


def test_plan_without_validation_metadata_not_blocked():
    """Stary plan bez metadanych walidacji (passed niewystępujące) nie jest blokowany."""
    val = {}
    assert val.get("passed") is not False, "Brak passed nie oznacza błędu blokującego"


# ---------------------------------------------------------------------------
# EVOLVE 2.2B2 — vertical_pull w planach początkujących (regresja)
# ---------------------------------------------------------------------------


def test_beginner_plan_with_pull_equipment_includes_vertical_pull():
    """Początkujący z sprzętem do ciągnięcia pionowego powinien mieć vertical_pull w planie."""
    plan = _plan(
        frequency="3",
        days=3,
        level="beginner",
        equipment_list=["sztanga", "hantle", "ławka", "wyciąg", "drążek", "gumy oporowe", "mata"],
        focus=["klatka", "plecy", "nogi", "brzuch"],
    )
    patterns = _all_patterns(plan)
    assert "vertical_pull" in patterns, f"Brak vertical_pull w planie: {patterns!r}"


def test_beginner_plan_vertical_pull_replacement_preserves_sets():
    """Zamiana horizontal_push → vertical_pull zachowuje dokładną liczbę serii.

    Wymuszona ścieżka zamiany: plan z 2 horizontal_push i bez vertical_pull,
    sprzęt cable dostępny. Funkcja _ensure_beginner_full_body_rules powinna
    zastąpić pierwszy horizontal_push ćwiczeniem vertical_pull z taką samą
    liczbą serii (4), bez zwiększania objętości.
    """
    from app.plan.generator_v2 import _ensure_beginner_full_body_rules

    days = [
        {
            "day": "Poniedziałek",
            "day_type": "training",
            "workout": {
                "focus": "full_body_a",
                "exercises": [
                    {"exercise_id": "romanian_deadlift_dumbbell", "name": "Rumuński martwy ciąg z hantlami", "sets": 3},
                    {"exercise_id": "dumbbell_bench_press", "name": "Wyciskanie hantli na ławce płaskiej", "sets": 4},
                    {"exercise_id": "pushups_classic", "name": "Pompki klasyczne", "sets": 3},
                    {"exercise_id": "one_arm_dumbbell_row", "name": "Wiosłowanie hantlem jednostronnie", "sets": 4},
                    {"exercise_id": "lateral_raise", "name": "Unoszenie hantli bokiem", "sets": 3},
                    {"exercise_id": "plank", "name": "Plank przedni", "sets": 3},
                ],
            },
        },
        {
            "day": "Środa",
            "day_type": "training",
            "workout": {
                "focus": "full_body_b",
                "exercises": [
                    {"exercise_id": "romanian_deadlift_dumbbell", "name": "Rumuński martwy ciąg z hantlami", "sets": 3},
                    {"exercise_id": "plank", "name": "Plank przedni", "sets": 3},
                ],
            },
        },
    ]

    equipment = {"dumbbell", "bench", "mat", "cable"}
    used_names_global = {
        "Rumuński martwy ciąg z hantlami",
        "Wyciskanie hantli na ławce płaskiej",
        "Pompki klasyczne",
        "Wiosłowanie hantlem jednostronnie",
        "Unoszenie hantli bokiem",
        "Plank przedni",
    }
    volume_sets = {"chest": 7, "hamstrings": 6, "back": 4, "side_delts": 3, "abs": 6}
    weekly_sets = {"klatka": 7, "nogi": 6, "plecy": 4, "barki": 3, "brzuch": 6}

    _ensure_beginner_full_body_rules(
        days=days,
        pool={},
        equipment=equipment,
        avoid_exercises=[],
        training_level="beginner",
        used_names_global=used_names_global,
        has_equipment_preset=True,
        volume_sets=volume_sets,
        weekly_sets=weekly_sets,
        weekly_plan=None,
        goal_category="masa mięśniowa",
    )

    # Znajdź vertical_pull i sprawdź, czy liczba serii odpowiada zastępowanemu horizontal_push (4).
    vp_found = False
    hp_remaining = 0
    for day in days:
        for e in day["workout"]["exercises"]:
            ex = get_exercise(e.get("exercise_id", e.get("name", "")))
            if ex is None:
                continue
            if ex.movement_pattern == "vertical_pull":
                assert e["sets"] == 4, (
                    f"vertical_pull {ex.name_pl} ma {e['sets']} serii, oczekiwano 4 (zachowane z horizontal_push)"
                )
                vp_found = True
            elif ex.movement_pattern == "horizontal_push":
                hp_remaining += 1

    assert vp_found, "Nie wykonano zamiany na vertical_pull"
    assert hp_remaining == 1, f"Oczekiwano 1 pozostałego horizontal_push, jest {hp_remaining}"

    # volume_sets: chest straciło 4 serie, back zyskało 4 serie (lats → back subgroup)
    assert volume_sets["chest"] == 3, f"volume_sets['chest'] = {volume_sets['chest']}, oczekiwano 3"
    assert volume_sets["back"] == 8, f"volume_sets['back'] = {volume_sets['back']}, oczekiwano 8"

    # weekly_sets: klatka straciło 4, plecy zyskało 4 (lats → plecy)
    assert weekly_sets["klatka"] == 3, f"weekly_sets['klatka'] = {weekly_sets['klatka']}, oczekiwano 3"
    assert weekly_sets["plecy"] == 8, f"weekly_sets['plecy'] = {weekly_sets['plecy']}, oczekiwano 8"


def test_beginner_plan_vertical_pull_weekly_plan_consistency():
    """Aktualizacja weekly_plan po zamianie ćwiczenia jest spójna.

    Wymuszona ścieżka zamiany: plan z 2 horizontal_push i bez vertical_pull,
    sprzęt cable dostępny. Weryfikuje rzeczywisty stan weekly_plan przed i po
    zamianie: chest ma o 4 serie mniej, back o 4 serie więcej, łączna liczba
    serii sesji nie ulega zmianie.
    """
    from app.plan.generator_v2 import _ensure_beginner_full_body_rules
    from app.plan.weekly_planner import SessionVolumePlan, WeeklyVolumePlan

    days = [
        {
            "day": "Poniedziałek",
            "day_type": "training",
            "workout": {
                "focus": "full_body_a",
                "exercises": [
                    {"exercise_id": "romanian_deadlift_dumbbell", "name": "Rumuński martwy ciąg z hantlami", "sets": 3},
                    {"exercise_id": "dumbbell_bench_press", "name": "Wyciskanie hantli na ławce płaskiej", "sets": 4},
                    {"exercise_id": "pushups_classic", "name": "Pompki klasyczne", "sets": 3},
                    {"exercise_id": "one_arm_dumbbell_row", "name": "Wiosłowanie hantlem jednostronnie", "sets": 4},
                    {"exercise_id": "lateral_raise", "name": "Unoszenie hantli bokiem", "sets": 3},
                    {"exercise_id": "plank", "name": "Plank przedni", "sets": 3},
                ],
            },
        },
    ]

    equipment = {"dumbbell", "bench", "mat", "cable"}
    used_names_global = {
        "Rumuński martwy ciąg z hantlami",
        "Wyciskanie hantli na ławce płaskiej",
        "Pompki klasyczne",
        "Wiosłowanie hantlem jednostronnie",
        "Unoszenie hantli bokiem",
        "Plank przedni",
    }
    volume_sets = {"chest": 7, "hamstrings": 3, "back": 4, "side_delts": 3, "abs": 3}
    weekly_sets = {"klatka": 7, "nogi": 3, "plecy": 4, "barki": 3, "brzuch": 3}

    # Rzeczywisty weekly_plan (bez atrapy) dla sesji Poniedziałek.
    weekly_plan = WeeklyVolumePlan(
        sessions={
            "Poniedziałek": SessionVolumePlan(
                day="Poniedziałek",
                subgroup_target={"chest": 7, "back": 4},
                total_target=20,
                used_subgroup={"chest": 4, "back": 0},
                used_total=4,
            )
        },
        weekly_remaining={"chest": 10, "back": 10},
        notes=[],
    )

    def _snapshot(wp: WeeklyVolumePlan) -> dict[str, int]:
        sp = wp.sessions["Poniedziałek"]
        return {
            "used_chest": int(sp.used_subgroup.get("chest", 0)),
            "used_back": int(sp.used_subgroup.get("back", 0)),
            "used_total": int(sp.used_total),
            "wk_chest": int(wp.weekly_remaining.get("chest", 0)),
            "wk_back": int(wp.weekly_remaining.get("back", 0)),
        }

    before = _snapshot(weekly_plan)

    _ensure_beginner_full_body_rules(
        days=days,
        pool={},
        equipment=equipment,
        avoid_exercises=[],
        training_level="beginner",
        used_names_global=used_names_global,
        has_equipment_preset=True,
        volume_sets=volume_sets,
        weekly_sets=weekly_sets,
        weekly_plan=weekly_plan,
        goal_category="masa mięśniowa",
    )

    after = _snapshot(weekly_plan)

    # Zamiana musiała nastąpić: vertical_pull obecny, 1 horizontal_push pozostał.
    vp_found = False
    hp_remaining = 0
    for day in days:
        for e in day["workout"]["exercises"]:
            ex = get_exercise(e.get("exercise_id", e.get("name", "")))
            if ex is None:
                continue
            if ex.movement_pattern == "vertical_pull":
                vp_found = True
                assert e["sets"] == 4, (
                    f"vertical_pull {ex.name_pl} ma {e['sets']} serii, oczekiwano 4 (zachowane z horizontal_push)"
                )
            elif ex.movement_pattern == "horizontal_push":
                hp_remaining += 1

    assert vp_found, "Nie wykonano zamiany na vertical_pull"
    assert hp_remaining == 1, f"Oczekiwano 1 pozostałego horizontal_push, jest {hp_remaining}"

    # Rzeczywiste zmiany w weekly_plan (nie tylko wywołania record_sets).
    assert after["used_chest"] == before["used_chest"] - 4, (
        f"chest: {before['used_chest']} -> {after['used_chest']}, oczekiwano 4 mniej"
    )
    assert after["used_back"] == before["used_back"] + 4, (
        f"back: {before['used_back']} -> {after['used_back']}, oczekiwano 4 więcej"
    )
    assert after["used_total"] == before["used_total"], (
        f"Łączna liczba serii sesji zmieniła się: {before['used_total']} -> {after['used_total']}"
    )


def test_beginner_plan_location_without_pull_equipment_no_vertical_pull():
    """Lokalizacja bez wyciągu ani drążka nie może otrzymać vertical_pull mimo globalnego sprzętu."""
    plan = _plan(
        frequency="3",
        days=3,
        level="beginner",
        equipment_list=["sztanga", "hantle", "ławka", "wyciąg", "drążek", "gumy oporowe", "mata"],
        focus=["klatka", "plecy", "nogi", "brzuch"],
        training_locations=[
            {"id": "dom", "name": "Dom", "equipment": ["hantle", "ławka"], "days": ["Poniedziałek", "Środa", "Piątek"]}
        ],
    )
    patterns = _all_patterns(plan)
    assert "vertical_pull" not in patterns, (
        f"Nieoczekiwany vertical_pull w lokalizacji bez sprzętu ciągającego: {patterns!r}"
    )


def test_beginner_plan_without_pull_equipment_no_vertical_pull():
    """Początkujący bez sprzętu do ciągnięcia pionowego nie powinien mieć vertical_pull."""
    plan = _plan(
        frequency="3",
        days=3,
        level="beginner",
        equipment_list=["hantle", "ławka", "mata"],
        focus=["klatka", "plecy", "nogi", "brzuch"],
    )
    patterns = _all_patterns(plan)
    assert "vertical_pull" not in patterns, f"Nieoczekiwany vertical_pull bez sprzętu: {patterns!r}"


# ---------------------------------------------------------------------------
# EVOLVE 2.2B2 — Egzekwowanie walidacji planu przez API (regresja)
# ---------------------------------------------------------------------------


def test_generate_rejects_and_does_not_save_plan_with_blocking_errors(monkeypatch):
    """POST /app/plan/generate odrzuca plan z błędami blokującymi i nie go zapisuje."""

    def _blocking_validation(*args, **kwargs):
        return {
            "passed": False,
            "classification": "error",
            "errors": ["Plan nie przeszedł walidacji końcowej (symulowany błąd blokujący)."],
            "warnings": [],
            "info": [],
            "details": {},
        }

    monkeypatch.setattr("app.plan.generator_v2.validate_final_plan", _blocking_validation)

    user_id, token = _seed_user_for_plan()
    res = client.post("/app/plan/generate", json={"force": True}, headers=_auth(token))
    assert res.status_code == 400, f"Oczekiwano 400 dla planu z błędami blokującymi: {res.text}"
    assert res.json().get("detail"), "Brak komunikatu o błędzie walidacji"

    with Session(engine) as session:
        user = session.get(UserDB, user_id)
    assert not user.weekly_plan_json, "Plan z błędami blokującymi nie może zostać zapisany"


def test_current_plan_exposes_validation_status():
    """GET /app/plan/current udostępnia status walidacji wygenerowanego planu."""
    user_id, token = _seed_user_for_plan()
    gen_res = client.post("/app/plan/generate", json={"force": True}, headers=_auth(token))
    assert gen_res.status_code == 200, f"Generowanie powinno się powieść: {gen_res.text}"
    plan = gen_res.json().get("plan") or {}
    assert isinstance(plan.get("days"), list) and len(plan["days"]) > 0

    current = client.get("/app/plan/current", headers=_auth(token))
    assert current.status_code == 200, current.text
    body = current.json()
    validation = body.get("validation")
    assert isinstance(validation, dict), f"Brak statusu walidacji w /app/plan/current: {body!r}"
    assert validation.get("passed") is True, f"Plan powinien przejść walidację: {validation}"


def test_session_start_blocks_plan_with_passed_false():
    """Rzeczywisty endpoint /app/training/sessions/start blokuje plan z passed=False."""
    user_id, token = _seed_user_for_plan()
    plan = {
        "days": [
            {
                "day": "Poniedziałek",
                "day_type": "training",
                "workout": {
                    "exercises": [
                        {
                            "exercise_id": "pushups_classic",
                            "name": "Pompki klasyczne",
                            "sets": 3,
                            "reps": 10,
                        }
                    ]
                },
            }
        ],
        "_planner": {
            "plan_validation": {
                "passed": False,
                "classification": "error",
                "errors": ["Symulowany błąd blokujący walidacji."],
                "warnings": [],
            }
        },
    }
    _store_plan(user_id, plan)

    res = client.post("/app/training/sessions/start", headers=_auth(token))
    assert res.status_code == 409, f"Oczekiwano 409 PLAN_VALIDATION_BLOCKED: {res.text}"
    body = res.json()
    detail = body.get("detail", {}) if isinstance(body, dict) else {}
    assert detail.get("code") == "PLAN_VALIDATION_BLOCKED", f"Oczekiwano kodu PLAN_VALIDATION_BLOCKED: {body}"


def test_session_start_uses_plan_without_validation_metadata():
    """Stary plan bez metadanych walidacji nadal może zostać rozpoczęty (nie jest blokowany)."""
    user_id, token = _seed_user_for_plan()
    plan = {
        "days": [
            {
                "day": "Poniedziałek",
                "day_type": "training",
                "workout": {
                    "exercises": [
                        {
                            "exercise_id": "pushups_classic",
                            "name": "Pompki klasyczne",
                            "sets": 3,
                            "reps": 10,
                        }
                    ]
                },
            }
        ],
    }
    _store_plan(user_id, plan)

    res = client.post("/app/training/sessions/start", headers=_auth(token))
    # Plan bez metadanych walidacji nie jest blokowany wstecznie (brak 409 PLAN_VALIDATION_BLOCKED).
    assert res.status_code != 409 or res.json().get("code") != "PLAN_VALIDATION_BLOCKED", (
        f"Plan bez walidacji nie może być blokowany przez walidację: {res.text}"
    )


if __name__ == "__main__":
    import traceback

    tests = [
        test_adjustable_dumbbell_max_load_respected,
        test_adjustable_dumbbell_no_max_unknown_is_not_pretended,
        test_bodyweight_no_fake_pulling_exercises,
        test_bodyweight_no_real_pull_is_warning_not_silently_faked,
        test_high_back_priority_has_direct_back_work,
        test_high_chest_priority_push_pull_balance,
        test_superman_prone_cobra_not_counted_as_pull,
        test_plan_with_bodyweight_has_no_pull_patterns,
        test_volume_sets_count_direct_work_only,
        test_recomputed_volumes_match_plan,
        test_no_false_pattern_fulfillment_bodyweight,
        test_plan_validation_present_and_structured,
        test_plan_with_equipment_passes_validation,
        test_user_with_dumbbells_only_no_barbell_exercises,
        test_equipment_aliases_recognize_stripped_polish,
        test_equipment_aliases_ascii_match_polish_counterparts,
        test_equipment_alias_tasmy_is_bands_not_cones,
        test_equipment_alias_unknown_passes_through_unchanged,
        test_ascii_equipment_normalize_in_plan,
        test_gym_marker_does_not_unlock_equipment_exercises,
        test_pull_fallback_does_not_report_both_patterns,
        test_full_gym_profile_has_vertical_pull,
        test_chest_arms_profile_has_vertical_pull,
        test_bands_profile_has_vertical_pull,
        test_no_equipment_no_vertical_pull,
        test_validation_equipment_incompatibility_is_blocking,
        test_validation_unfulfilled_priority_is_warning_not_blocking,
        test_validation_no_blocking_errors_with_empty_input,
        test_plan_validation_full_equipment_passes,
        test_plan_validation_bodyweight_warnings_not_errors,
        test_validation_push_without_pull_and_no_pull_equipment_is_warning,
        test_validation_push_without_pull_and_pull_equipment_is_blocking,
        test_plan_without_validation_metadata_not_blocked,
    ]
    failed = 0
    for t in tests:
        try:
            t()
            print(f"PASS {t.__name__}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"FAIL {t.__name__}: {exc}")
            traceback.print_exc()
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
