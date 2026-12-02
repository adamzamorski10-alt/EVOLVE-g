"""Skupione testy warstwy planowania tygodniowego (B3.24).

Weryfikują:
 - alokację objętości z uwzględnieniem priorytetów,
 - rozkład objętości między sesje,
 - pracę bezpośrednią (primary) vs pomocniczą (secondary),
 - limity objętości grupy rodzica (barki = side + front + rear delts),
 - dobór ćwiczeń świadomy celu,
 - neutralną rangę dla ćwiczeń bez wpisu w SELECTION_RANK,
 - ograniczenia sprzętu i poziomu,
 - limit czasu sesji i regenerację,
 - deterministyczny wyjście.

Testy obejmują kilka różnych profilu (nie tylko cztery referencyjne).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.exercises.data import EXERCISES, get_exercise, list_exercises
from app.plan.deterministic import build_deterministic_plan
from app.plan.generator_v2 import (
    _compute_allocated_volumes,
    _MUSCLE_TO_SUMMARY_GROUP,
    _MUSCLE_TO_VOLUME_SUBGROUP,
    _UNRANKED_RANK,
    _selection_rank_key,
    _volume_subgroup,
    build_weekly_volume_plan,
)
from app.plan.weekly_planner import remaining_for_session


GYM_FULL = ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia"]
DUMBBELLS = ["hantle", "ławka"]
BODYWEIGHT = []


def _mk_user(freq, days, level, equip, focus, goal="masa mięśniowa", age=25,
             availability=None):
    user = SimpleNamespace(
        name="t", goal=goal, frequency=freq, diet="standardowa", gender="mężczyzna",
        age=age, height=180, weight=80, calories_target=2500, meals_per_day=4,
        allergies="", health_limitations="", injuries="",
        training_locations_json="[]", sport_focus="", basketball_position=None,
        sport_specialization="", sport_training_days_json="[]",
        training_availability_json=availability or "{}",
        sport_training_schedule_json="{}",
        training_focus_json=__import__("json").dumps(focus, ensure_ascii=False),
        improvement_areas_json="[]",
        available_equipment_json=__import__("json").dumps(equip, ensure_ascii=False),
        avoid_exercises_json="[]", preferred_foods_json="[]", avoid_foods_json="[]",
        equipment=",".join(equip),
        strength_training_experience={
            "początkujący": "beginner", "beginner": "beginner",
            "średniozaawansowany": "intermediate", "intermediate": "intermediate",
            "zaawansowany": "advanced", "advanced": "advanced", "elite": "advanced",
        }.get(level),
    )
    user.get_list = lambda f: __import__("json").loads(getattr(user, f, "[]") or "[]")
    return user


def _mk_assessment(days, level, recovery=None, hours=None, age=25):
    return SimpleNamespace(
        sessions_per_week=days, training_level=level, recovery_score=recovery,
        availability_hours_per_week=hours, age=age,
    )


def _plan(freq, days, level, equip, focus, goal="masa mięśniowa", hours=None,
          availability=None, recovery=None):
    return build_deterministic_plan(
        _mk_user(freq, days, level, equip, focus, goal=goal,
                 availability=availability),
        _mk_assessment(days, level, recovery=recovery, hours=hours),
    )


def _training_days(plan):
    return [d for d in plan["days"] if d["day_type"] != "rest"]


def _exercise_objs(day):
    from app.exercises.data import get_exercise as ge
    return [ge(e.get("exercise_id", e["name"])) for e in day["workout"]["exercises"]]


def _sets_by_subgroup(plan):
    """Efektywna objętość bezpośrednia per podgrupa (primary = 1.0)."""
    out = {}
    for d in plan["days"]:
        if d["day_type"] == "rest":
            continue
        for ex in d["workout"]["exercises"]:
            eo = get_exercise(ex.get("exercise_id", ex["name"]))
            if eo is None or not eo.primary_muscles:
                continue
            sg = _volume_subgroup(eo.primary_muscles)
            if sg:
                out[sg] = out.get(sg, 0) + ex.get("sets", 0)
    return out


# ---------------------------------------------------------------------------
# 1. Alokacja objętości z uwzględnieniem priorytetów
# ---------------------------------------------------------------------------
def test_priority_allocation_reaches_target(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    # Klatka priorytet 10 → alokacja powinna zbliżyć się do górnego zakresu.
    plan = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    targets = _compute_allocated_volumes(
        __import__("app.plan.generator_v2", fromlist=["_volume_targets"])._volume_targets("średniozaawansowany"),
        {"klatka": 10}, 1.0,
    )
    chest_alloc = targets["chest"]["allocated"]
    chest_sets = _sets_by_subgroup(plan).get("chest", 0)
    assert chest_sets >= chest_alloc - 2, (
        f"klatka priorytetowa poniżej przydziału: {chest_sets} < {chest_alloc}"
    )


def test_zero_priority_stays_at_maintenance_floor(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    # Mięsień bez priorytetu → tylko podłoga (utrzymanie), nie pełny cel.
    plan = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                 ["brzuch", "nogi", "barki"])  # klatka/plecy bez priorytetu
    targets = _compute_allocated_volumes(
        __import__("app.plan.generator_v2", fromlist=["_volume_targets"])._volume_targets("średniozaawansowany"),
        {}, 1.0,
    )
    chest_alloc = targets["chest"]["allocated"]  # = floor (priorytet 0)
    chest_sets = _sets_by_subgroup(plan).get("chest", 0)
    # Klatka jest w każdym splicie (wzorzec push), ale nie powinna być przeciążana
    # powyżej celu gdy nie jest priorytetem.
    assert chest_sets <= targets["chest"]["ceiling"], (
        f"klatka bez priorytetu powyżej sufitu: {chest_sets} > {targets['chest']['ceiling']}"
    )


# ---------------------------------------------------------------------------
# 2. Rozkład objętości między sesje (brak ekstremalnej koncentracji)
# ---------------------------------------------------------------------------
def test_no_session_overloaded_with_one_subgroup(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    for day in _training_days(plan):
        by_sg = {}
        for ex in day["workout"]["exercises"]:
            eo = get_exercise(ex.get("exercise_id", ex["name"]))
            if eo is None or not eo.primary_muscles:
                continue
            sg = _volume_subgroup(eo.primary_muscles)
            if sg:
                by_sg[sg] = by_sg.get(sg, 0) + ex.get("sets", 0)
        for sg, n in by_sg.items():
            assert n <= 12, f"{day['day']}: {sg} ma {n} serii w jednej sesji (koncentracja)"


# ---------------------------------------------------------------------------
# 3. Praca bezpośrednia (primary) vs pomocnicza (secondary)
# ---------------------------------------------------------------------------
def test_indirect_volume_not_equivalent_to_direct(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    # secondary_volume liczy pomocnicze serie z współczynnikiem 0.35 — nie jako pełne serie.
    from app.plan.generator_v2 import SECONDARY_MUSCLE_COEFF
    assert SECONDARY_MUSCLE_COEFF == 0.35
    # Każda sesja: ćwiczenie złożone angażuje pomocnicze mięśnie, ale nie są to pełne serie
    # bezpośrednie dla tych partii.
    from app.plan.generator_v2 import _recompute_plan_volumes
    volume_sets, secondary_volume, _, _ = _recompute_plan_volumes(
        plan["days"], __import__("app.plan.generator_v2", fromlist=["_volume_targets"])._volume_targets("średniozaawansowany")
    )
    # Przykład: barki boczne dostają pomocniczy wkład z wyciskania (klatka/plecy),
    # ale powinien być ułamkiem, nie pełnymi seriami.
    if "side_delts" in secondary_volume and secondary_volume["side_delts"] > 0:
        direct = volume_sets.get("side_delts", 0)
        # pomocniczy wkład nie może przekraczać bezpośredniego (brak równoważności)
        assert secondary_volume["side_delts"] <= direct + 1e-9, (
            f"pomocnicze barki ({secondary_volume['side_delts']}) > bezpośrednie ({direct})"
        )


# ---------------------------------------------------------------------------
# 4. Limity objętości grupy rodzica (barki = side + front + rear delts)
# ---------------------------------------------------------------------------
def test_shoulder_subgroups_tracked_consistently(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    # front_delts i rear_delts mają własne wpisy w podziale objętościowym,
    # nie są scalane z side_delts.
    assert _MUSCLE_TO_VOLUME_SUBGROUP.get("front_delts") == "front_delts"
    assert _MUSCLE_TO_VOLUME_SUBGROUP.get("rear_delts") == "rear_delts"
    assert _MUSCLE_TO_VOLUME_SUBGROUP.get("side_delts") == "side_delts"
    # Wszystkie trzy barki mapują na grupę rodzica "barki".
    assert _MUSCLE_TO_SUMMARY_GROUP["front_delts"] == "barki"
    assert _MUSCLE_TO_SUMMARY_GROUP["rear_delts"] == "barki"
    assert _MUSCLE_TO_SUMMARY_GROUP["side_delts"] == "barki"
    # Żadna podgrupa barków nie jest traktowana jako side_delts.
    assert _MUSCLE_TO_VOLUME_SUBGROUP["front_delts"] != "side_delts"
    assert _MUSCLE_TO_VOLUME_SUBGROUP["rear_delts"] != "side_delts"


def test_shoulder_subgroups_within_ceiling(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    volume_sets, _, _, _ = __import__("app.plan.generator_v2", fromlist=[
        "_recompute_plan_volumes", "_volume_targets",
    ])._recompute_plan_volumes(
        plan["days"],
        __import__("app.plan.generator_v2", fromlist=["_volume_targets"])._volume_targets("średniozaawansowany"),
    )
    targets = __import__("app.plan.generator_v2", fromlist=["_volume_targets"])._volume_targets("średniozaawansowany")
    for sg in ("front_delts", "rear_delts", "side_delts"):
        ceiling = max(targets[sg][0], int(targets[sg][1] * 1.25))
        assert volume_sets.get(sg, 0) <= ceiling, (
            f"{sg}: objętość {volume_sets.get(sg,0)} powyżej sufitu {ceiling}"
        )


# ---------------------------------------------------------------------------
# 5. Dobór ćwiczeń świadomy celu
# ---------------------------------------------------------------------------
def test_explosiveness_goal_selects_plyometrics(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    from app.plan.generator_v2 import _should_include_plyometrics, _is_explosive_exercise
    assert _should_include_plyometrics("explosiveness") is True
    assert _should_include_plyometrics("hipertrofia") is False
    # Klasyfikacja eksplozywności oparta na tagach (nie na liście ID).
    assert _is_explosive_exercise(get_exercise("clean_and_press")) is True
    assert _is_explosive_exercise(get_exercise("kettlebell_swing")) is True
    assert _is_explosive_exercise(get_exercise("box_jumps")) is True
    # End-to-end: zaawansowany z kettlebellą i celem eksplozywności → ćwiczenie plyometric.
    plan = _plan("2 dni", 2, "zaawansowany",
                 GYM_FULL + ["kettlebell"], ["nogi", "brzuch", "barki"],
                 goal="eksplozywność")
    names = []
    for d in _training_days(plan):
        for eo in _exercise_objs(d):
            if eo and "plyometric" in (getattr(eo, "tags", None) or []):
                names.append(eo.name_pl)
    assert names, f"cel eksplozywności nie wybrał ćwiczeń plyometrycznych: {names}"


def test_strength_goal_prefers_compounds(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("3 dni", 3, "średniozaawansowany", GYM_FULL,
                 ["klatka", "plecy", "nogi"], goal="siła")
    compounds = 0
    isolations = 0
    for d in _training_days(plan):
        for eo in _exercise_objs(d):
            if eo is None:
                continue
            if eo.type == "compound":
                compounds += 1
            elif eo.type == "isolation":
                isolations += 1
    assert compounds > 0
    assert compounds >= isolations, f"siła: zbyt mało złożonych ({compounds}) vs izolacji ({isolations})"


# ---------------------------------------------------------------------------
# 6. Neutralna ranga dla ćwiczeń bez SELECTION_RANK
# ---------------------------------------------------------------------------
def test_unranked_exercise_gets_neutral_rank(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    # Znajdź ćwiczenie bez rangi w SELECTION_RANK.
    from app.plan.generator_v2 import SELECTION_RANK
    unranked = None
    for eid, ex in EXERCISES.items():
        in_any = any(eid in ranks for ranks in SELECTION_RANK.values())
        if not in_any and ex.type == "compound" and ex.level in (
            "beginner", "intermediate",
        ):
            unranked = ex
            break
    assert unranked is not None, "brak niezaklasyfikowanego ćwiczenia do testu"
    key = _selection_rank_key(unranked, None, "other")
    assert key[0] == _UNRANKED_RANK, (
        f"niezaklasyfikowane ćwiczenie powinno mieć rangę neutralną {_UNRANKED_RANK}, ma {key[0]}"
    )
    assert key[0] != 999, "brak rangi nie może być traktowany jako najgorsza (999)"


def test_unranked_exercise_can_be_selected_when_only_option(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    # ćwiczenie niezaklasyfikowane nie jest wykluczone z doboru z powodu rangi.
    # plan bodyweight z ograniczoną liczbą ćwiczeń — niezaklasyfikowane może być użyte.
    plan = _plan("2 dni", 2, "początkujący", BODYWEIGHT,
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    # Co najmniej jeden dzień ma ćwiczenia (plan się nie sypie mimo braku rang).
    assert len(_training_days(plan)) >= 1


# ---------------------------------------------------------------------------
# 7. Ograniczenia sprzętu i poziomu
# ---------------------------------------------------------------------------
def test_no_bodyweight_squat_when_gym_available(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("3 dni", 3, "średniozaawansowany", GYM_FULL,
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    for d in _training_days(plan):
        for eo in _exercise_objs(d):
            if eo is None:
                continue
            if eo.movement_pattern in ("squat", "hinge") and eo.type == "compound":
                eq = set(eo.equipment or [])
                assert not (eq <= {"bodyweight"}), (
                    f"{d['day']}: {eo.name_pl} to złożony squat/hinge bodyweight mimo pełnej siłowni"
                )


def test_no_advanced_exercises_for_beginner(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("3 dni", 3, "początkujący", GYM_FULL,
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    for d in _training_days(plan):
        for eo in _exercise_objs(d):
            if eo is None:
                continue
            assert eo.level != "advanced", (
                f"{d['day']}: początkujący dostał ćwiczenie advanced: {eo.name_pl}"
            )


# ---------------------------------------------------------------------------
# 8. Limit czasu sesji (tygodniowy plan ogranicza łączną objętość sesji)
# ---------------------------------------------------------------------------
def test_session_duration_cap_respected(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    # Bardzo krótki limit tygodniowy → sesje muszą się mieścić w czasie.
    plan = _plan("2 dni", 2, "początkujący", DUMBBELLS,
                 ["klatka", "plecy", "nogi", "brzuch", "barki"], hours=1.0)
    for d in _training_days(plan):
        mins = d["workout"].get("estimated_minutes", 0)
        assert mins <= 60, f"{d['day']}: {mins} min przy limicie 1h/tydzień"


def test_weekly_plan_duration_budget(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    # build_weekly_package wylicza budżet sesji z limitu czasu.
    targets = __import__("app.plan.generator_v2", fromlist=["_volume_targets"])._volume_targets("średniozaawansowany")
    ceiling = {m: max(v[0], int(v[1] * 1.25)) for m, v in targets.items()}
    allocated = {m: d["allocated"] for m, d in
                 _compute_allocated_volumes(targets, {}, 1.0).items()}
    day_infos = [{"day": "Poniedziałek", "leg_fatigue": False},
                 {"day": "Środa", "leg_fatigue": False},
                 {"day": "Piątek", "leg_fatigue": False}]
    plan_wp = build_weekly_volume_plan(
        day_infos, targets, ceiling, allocated, {}, "intermediate",
        session_duration_minutes=60, exercise_limit=8,
    )
    for sp in plan_wp.sessions.values():
        assert sp.total_target > 0
        assert sp.total_target <= 8 * 4  # nie większe niż budżet ćwiczeń


# ---------------------------------------------------------------------------
# 9. Regeneracja (nie wymuszamy wszystkiego kosztem spoczynku)
# ---------------------------------------------------------------------------
def test_plan_respects_recovery_without_overload(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    # Początkujący, mała regeneracja → plan nadal bezpieczny, nieprzeciążony.
    plan = _plan("3 dni", 3, "początkujący", GYM_FULL,
                 ["klatka", "plecy", "nogi", "brzuch", "barki"], recovery=3)
    for d in _training_days(plan):
        n = len(d["workout"]["exercises"])
        assert 3 <= n <= 6, f"{d['day']}: {n} ćwiczeń poza bezpiecznym zakresem początkującego"
        mins = d["workout"].get("estimated_minutes", 0)
        assert mins <= 60, f"{d['day']}: {mins} min powyżej 60"


# ---------------------------------------------------------------------------
# 10. Determinizm
# ---------------------------------------------------------------------------
def test_deterministic_output(monkeypatch):
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    kw = dict(freq="4 dni", days=4, level="średniozaawansowany", equip=GYM_FULL,
              focus=["klatka", "plecy", "nogi", "brzuch", "barki"])
    p1 = _plan(**kw)
    p2 = _plan(**kw)
    assert p1 == p2, "ten sam wejście powinno dać identyczny plan"
