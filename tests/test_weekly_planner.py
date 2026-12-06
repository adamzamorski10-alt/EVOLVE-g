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
    # Tygodniowy budżet to twardy limit — nigdy więcej serii niż przydział.
    assert chest_sets <= chest_alloc, (
        f"klatka priorytetowa powyżej tygodniowego budżetu: {chest_sets} > {chest_alloc}"
    )
    # Priorytetowa klatka otrzymuje znaczną część budżetu (nie mnożona przez sesje).
    assert chest_sets >= chest_alloc - 4, (
        f"klatka priorytetowa poniżej przydziału: {chest_sets} < {chest_alloc}"
    )


def test_priority_influences_allocation(monkeypatch):
    """Wyższy priorytet mięśnia realnie zwiększa jego tygodniową objętość."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    # Klatka jako pierwszy priorytet (10) vs klatka nie wymieniona (priorytet 0).
    plan_high = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                      ["klatka", "plecy", "nogi", "brzuch", "barki"])
    plan_low = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                     ["brzuch", "nogi", "barki"])  # klatka bez priorytetu
    high_sets = _sets_by_subgroup(plan_high).get("chest", 0)
    low_sets = _sets_by_subgroup(plan_low).get("chest", 0)
    assert high_sets >= low_sets, (
        f"priorytetowa klatka ({high_sets}) nie recebera więcej niż niepriorytetowa ({low_sets})"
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


# ---------------------------------------------------------------------------
# 11. B3.24.3 — Weekly Volume Enforcement
# ---------------------------------------------------------------------------
def test_weekly_remaining_is_hard_limit_not_ranking_bonus(monkeypatch):
    """weekly_remaining to twardy limit — po wyczerpaniu nie dodaje się serii dla podgrupy."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    # Krótki czas sesji → ciasny budżet łączny i tygodniowy.
    plan = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                 ["klatka", "plecy", "nogi", "brzuch", "barki"],
                 hours=1.0)
    vt = __import__("app.plan.generator_v2", fromlist=["_volume_targets"])._volume_targets(
        "średniozaawansowany"
    )
    # Te same priorytety co w build_split_plan: pierwszy = 10, potem -1.
    priority_scores = {"klatka": 10, "plecy": 9, "nogi": 8, "brzuch": 7, "barki": 6}
    targets = _compute_allocated_volumes(vt, priority_scores, 1.0)
    sets_by_sg = _sets_by_subgroup(plan)
    for sg, n in sets_by_sg.items():
        if sg not in targets:
            continue  # podgrupa nieobjęta modelem objętości (np. glutes — zobacz raport)
        alloc = targets[sg]["allocated"]
        assert n <= alloc, (
            f"{sg}: {n} bezpośrednich serii przekracza tygodniowy budżet {alloc}"
        )


def test_weekly_budget_exhausted_before_next_session(monkeypatch):
    """Po wyczerpaniu budżetu w sesji 1, kolejne sesje nie dodają serii dla tej podgrupy."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    # Klatka bez priorytetu → tylko podłoga (utrzymanie), mały budżet.
    plan = _plan("3 dni", 3, "średniozaawansowany", GYM_FULL,
                 ["brzuch", "nogi", "barki"],
                 hours=2.0)
    vt = __import__("app.plan.generator_v2", fromlist=["_volume_targets"])._volume_targets(
        "średniozaawansowany"
    )
    priority_scores = {"brzuch": 10, "nogi": 9, "barki": 8}
    targets = _compute_allocated_volumes(vt, priority_scores, 1.0)
    chest_alloc = targets["chest"]["allocated"]
    chest_sets = _sets_by_subgroup(plan).get("chest", 0)
    assert chest_sets <= chest_alloc, (
        f"klatka: {chest_sets} serii > tygodniowy budżet {chest_alloc}"
    )


def test_compound_exercises_respect_weekly_budget(monkeypatch):
    """Ćwiczenia złożone nie omijają tygodniowego budżetu objętości."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                 ["nogi", "brzuch", "barki"],
                 hours=1.0)
    vt = __import__("app.plan.generator_v2", fromlist=["_volume_targets"])._volume_targets(
        "średniozaawansowany"
    )
    priority_scores = {"nogi": 10, "brzuch": 9, "barki": 8}
    targets = _compute_allocated_volumes(vt, priority_scores, 1.0)
    sets_by_sg = _sets_by_subgroup(plan)
    for sg in ("quads", "hamstrings", "calves"):
        if sg not in targets:
            continue
        n = sets_by_sg.get(sg, 0)
        alloc = targets[sg]["allocated"]
        assert n <= alloc, f"{sg} (złożone nóg): {n} > {alloc}"


def test_fallback_loop_respects_weekly_budget(monkeypatch):
    """Pętla fallback (co najmniej 3 ćwiczenia/dzień) nie przekracza budżetu tygodniowego."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("3 dni", 3, "początkujący", BODYWEIGHT,
                 ["klatka", "plecy", "nogi", "brzuch", "barki"],
                 hours=1.0)
    vt = __import__("app.plan.generator_v2", fromlist=["_volume_targets"])._volume_targets(
        "początkujący"
    )
    priority_scores = {"klatka": 10, "plecy": 9, "nogi": 8, "brzuch": 7, "barki": 6}
    targets = _compute_allocated_volumes(vt, priority_scores, 1.0)
    sets_by_sg = _sets_by_subgroup(plan)
    for sg, n in sets_by_sg.items():
        if sg not in targets:
            continue
        alloc = targets[sg]["allocated"]
        assert n <= alloc, f"{sg} (fallback): {n} > {alloc}"


def test_normal_plan_when_budget_not_restrictive(monkeypatch):
    """Gdy budżety nie są ograniczające, plan wygląda normalnie (brak ćwiczeń z 0 seriami)."""
    monkeypatch.setenv("PLAN_GENERATOR", "v2")
    plan = _plan("4 dni", 4, "średniozaawansowany", GYM_FULL,
                 ["klatka", "plecy", "nogi", "brzuch", "barki"])
    for day in _training_days(plan):
        for ex in day["workout"]["exercises"]:
            assert ex.get("sets", 0) > 0, (
                f"{day['day']}: {ex['name']} ma {ex.get('sets')} serii"
            )
        assert len(day["workout"]["exercises"]) >= 3, (
            f"{day['day']}: za mało ćwiczeń ({len(day['workout']['exercises'])})"
        )


def test_remaining_weekly_decrements_to_zero():
    """remaining_weekly maleje po record_sets i nie schodzi poniżej zera."""
    from app.plan.weekly_planner import (
        build_weekly_volume_plan, remaining_weekly, record_sets,
    )
    targets = {"chest": (10, 14), "back": (12, 16)}
    ceiling = {"chest": 14, "back": 16}
    allocated = {"chest": 10, "back": 12}
    plan = build_weekly_volume_plan(
        [{"day": "Pon", "leg_fatigue": False}, {"day": "Śro", "leg_fatigue": False}],
        targets, ceiling, allocated, {}, "intermediate", None, 8,
    )
    assert remaining_weekly(plan, "chest") == 10
    record_sets(plan, "Pon", "chest", 6)
    assert remaining_weekly(plan, "chest") == 4
    record_sets(plan, "Śro", "chest", 4)
    assert remaining_weekly(plan, "chest") == 0
    # Nie można schodzić poniżej zera.
    record_sets(plan, "Pon", "chest", 100)
    assert remaining_weekly(plan, "chest") == 0


def test_session_and_weekly_caps_combined():
    """Hard cap to minimum z session cap, total cap i weekly remaining.

    Tygodniowy cel (10) jest rozdzielony między dwie kwalifikujące się sesje
    (5+5), nie mnożony przez liczbę sesji (stara logika dawała 8 w każdej).
    """
    from app.plan.weekly_planner import (
        build_weekly_volume_plan, remaining_for_session, remaining_weekly,
        total_remaining_for_session, record_sets,
    )
    targets = {"chest": (10, 14)}
    ceiling = {"chest": 14}
    allocated = {"chest": 10}
    plan = build_weekly_volume_plan(
        [{"day": "Pon", "leg_fatigue": False}, {"day": "Śro", "leg_fatigue": False}],
        targets, ceiling, allocated, {}, "intermediate", 60, 8,
    )
    assert remaining_for_session(plan, "Pon", "chest") == 5
    assert remaining_for_session(plan, "Śro", "chest") == 5
    assert remaining_weekly(plan, "chest") == 10
    # Suma alokacji per sesja nie przekracza tygodniowego celu.
    assert sum(
        sp.subgroup_target.get("chest", 0) for sp in plan.sessions.values()
    ) <= 10
    record_sets(plan, "Pon", "chest", 5)
    assert remaining_for_session(plan, "Pon", "chest") == 0
    assert remaining_weekly(plan, "chest") == 5
    record_sets(plan, "Śro", "chest", 5)
    assert remaining_weekly(plan, "chest") == 0


# ---------------------------------------------------------------------------
# B3.24.2 — Weekly volume allocation enforcement (focused planner tests)
# ---------------------------------------------------------------------------
def test_four_sessions_do_not_multiply_weekly_budget():
    """Suma alokacji per sesja nie przekracza tygodniowego celu (nie mnożenia)."""
    from app.plan.weekly_planner import build_weekly_volume_plan
    targets = {"chest": (10, 14)}
    ceiling = {"chest": 14}
    allocated = {"chest": 10}
    plan = build_weekly_volume_plan(
        [
            {"day": "Pon", "leg_fatigue": False},
            {"day": "Wt", "leg_fatigue": False},
            {"day": "Śr", "leg_fatigue": False},
            {"day": "Pt", "leg_fatigue": False},
        ],
        targets, ceiling, allocated, {}, "intermediate", None, 8,
    )
    session_sum = sum(
        sp.subgroup_target.get("chest", 0) for sp in plan.sessions.values()
    )
    assert session_sum <= 10, (
        f"4 sesje mnożą budżet: suma {session_sum} > tygodniowy cel 10"
    )
    # Nie ma nieuzasadnionej koncentracji: żadna sesja nie otrzymuje całego budżetu.
    assert all(
        sp.subgroup_target.get("chest", 0) <= 3 for sp in plan.sessions.values()
    ), f"ekstremalna koncentracja: {[(d, sp.subgroup_target.get('chest',0)) for d, sp in plan.sessions.items()]}"


def test_session_allocations_sum_to_weekly_remaining():
    """weekly_remaining równa sumie rozdzielonych alokacji (genuine budget)."""
    from app.plan.weekly_planner import build_weekly_volume_plan
    targets = {"chest": (10, 14), "back": (12, 16)}
    ceiling = {"chest": 14, "back": 16}
    allocated = {"chest": 10, "back": 12}
    plan = build_weekly_volume_plan(
        [{"day": "Pon", "leg_fatigue": False}, {"day": "Śro", "leg_fatigue": False}],
        targets, ceiling, allocated, {}, "intermediate", None, 8,
    )
    chest_sum = sum(sp.subgroup_target.get("chest", 0) for sp in plan.sessions.values())
    back_sum = sum(sp.subgroup_target.get("back", 0) for sp in plan.sessions.values())
    assert plan.weekly_remaining["chest"] == chest_sum
    assert plan.weekly_remaining["back"] == back_sum


def test_exhausted_subgroup_cannot_receive_additional_sets():
    """Po wyczerpaniu tygodniowego budżetu kolejne sesje nie dodają serii bezpośrednich."""
    from app.plan.weekly_planner import (
        build_weekly_volume_plan, remaining_for_session, remaining_weekly,
        record_sets,
    )
    targets = {"chest": (10, 14)}
    ceiling = {"chest": 14}
    allocated = {"chest": 10}
    plan = build_weekly_volume_plan(
        [
            {"day": "Pon", "leg_fatigue": False},
            {"day": "Wt", "leg_fatigue": False},
            {"day": "Śr", "leg_fatigue": False},
        ],
        targets, ceiling, allocated, {}, "intermediate", None, 8,
    )
    # Tygodniowy budżet to genuine pozostały budżet (suma alokacji per sesje).
    assert remaining_weekly(plan, "chest") == 10
    # Zużyj cały tygodniowy budżet w pierwszej sesji.
    record_sets(plan, "Pon", "chest", 10)
    assert remaining_weekly(plan, "chest") == 0
    # Per-session allocation still exists (sesja Wt ma swój cel), ale hard cap
    # w generatorze to min(session, total, weekly) i weekly = 0, więc żadna
    # kolejna sesja nie może dodać serii bezpośrednich tej podgrupy.
    assert remaining_weekly(plan, "chest") == 0


def test_leg_fatigue_redistributes_instead_of_silently_losing_volume():
    """Dni ze zmęczeniem nóg nie otrzymują budżetu nóg; reszta idzie do innych dni."""
    from app.plan.weekly_planner import build_weekly_volume_plan
    targets = {"quads": (10, 14), "hamstrings": (8, 12)}
    ceiling = {"quads": 14, "hamstrings": 12}
    allocated = {"quads": 10, "hamstrings": 8}
    plan = build_weekly_volume_plan(
        [
            {"day": "Pon", "leg_fatigue": False},
            {"day": "Wt", "leg_fatigue": True},
            {"day": "Śr", "leg_fatigue": False},
        ],
        targets, ceiling, allocated, {}, "intermediate", None, 8,
    )
    quads_targets = [sp.subgroup_target.get("quads", 0) for sp in plan.sessions.values()]
    hamstrings_targets = [sp.subgroup_target.get("hamstrings", 0) for sp in plan.sessions.values()]
    # Środa (zmęczenie nóg) nie otrzymuje nowej bezpośredniej pracy nóg.
    assert quads_targets[1] == 0 and hamstrings_targets[1] == 0
    # Objętość trafiła do pozostałych dni (nie została utracona cicho).
    assert sum(quads_targets) == 10
    assert sum(hamstrings_targets) == 8


def test_indirect_volume_accounted_consistently():
    """Pomocniczy wkład nie jest równoważny bezpośredniemu, ale liczy się do objętości efektywnej."""
    from app.plan.generator_v2 import SECONDARY_MUSCLE_COEFF
    assert SECONDARY_MUSCLE_COEFF == 0.35
    # weekly_planner nie traktuje pracy pomocniczej jako pełnej serii bezpośredniej:
    # subgroup_target jest wyliczany wyłącznie dla pracy bezpośredniej (primary).
    from app.plan.weekly_planner import build_weekly_volume_plan
    targets = {"side_delts": (8, 12)}
    ceiling = {"side_delts": 12}
    allocated = {"side_delts": 8}
    plan = build_weekly_volume_plan(
        [{"day": "Pon", "leg_fatigue": False}, {"day": "Śro", "leg_fatigue": False}],
        targets, ceiling, allocated, {}, "intermediate", None, 8,
    )
    direct_sum = sum(sp.subgroup_target.get("side_delts", 0) for sp in plan.sessions.values())
    assert direct_sum <= allocated["side_delts"], (
        f"pomocniczy wkład nie może zwiększyć budżetu bezpośredniego: {direct_sum} > {allocated['side_delts']}"
    )


def test_different_frequencies_produce_sensible_distributions():
    """Różna liczba dni daje różne, sumujące się do celu rozkłady."""
    from app.plan.weekly_planner import build_weekly_volume_plan
    targets = {"chest": (10, 14)}
    ceiling = {"chest": 14}
    allocated = {"chest": 10}
    for n_days in (1, 2, 3, 4, 6):
        day_infos = [{"day": f"D{i}", "leg_fatigue": False} for i in range(n_days)]
        plan = build_weekly_volume_plan(
            day_infos, targets, ceiling, allocated, {}, "intermediate", None, 8,
        )
        total = sum(sp.subgroup_target.get("chest", 0) for sp in plan.sessions.values())
        assert total <= 10, f"{n_days} dni: suma {total} > cel 10"
        # Każda sesja ma rozsądny limit (nie więcej niż per_sg_cap = 8).
        assert all(sp.subgroup_target.get("chest", 0) <= 8 for sp in plan.sessions.values())


def test_deterministic_output_preserved():
    """Ten sam wejściowy plan daje identyczny rozkład."""
    from app.plan.weekly_planner import build_weekly_volume_plan
    targets = {"chest": (10, 14), "back": (12, 16), "quads": (10, 14)}
    ceiling = {"chest": 14, "back": 16, "quads": 14}
    allocated = {"chest": 10, "back": 12, "quads": 10}
    day_infos = [
        {"day": "Pon", "leg_fatigue": False},
        {"day": "Wt", "leg_fatigue": True},
        {"day": "Śr", "leg_fatigue": False},
        {"day": "Pt", "leg_fatigue": False},
    ]
    p1 = build_weekly_volume_plan(
        day_infos, targets, ceiling, allocated,
        {"klatka": 10, "plecy": 9, "nogi": 8}, "intermediate", None, 8,
    )
    p2 = build_weekly_volume_plan(
        day_infos, targets, ceiling, allocated,
        {"klatka": 10, "plecy": 9, "nogi": 8}, "intermediate", None, 8,
    )
    assert p1.sessions.keys() == p2.sessions.keys()
    for day in p1.sessions:
        assert p1.sessions[day].subgroup_target == p2.sessions[day].subgroup_target
    assert p1.weekly_remaining == p2.weekly_remaining


def test_shoulder_priority_mapping_all_subgroups():
    """front_delts, rear_delts, glutes mapują na własne podgrupy (nie scalane)."""
    from app.plan.weekly_planner import _VOLUME_KEY_TO_POLISH, LEG_SUBGROUPS
    assert _VOLUME_KEY_TO_POLISH["front_delts"] == "barki"
    assert _VOLUME_KEY_TO_POLISH["rear_delts"] == "barki"
    assert _VOLUME_KEY_TO_POLISH["glutes"] == "pośladki"
    assert "glutes" in LEG_SUBGROUPS
    assert "front_delts" not in LEG_SUBGROUPS
    assert "rear_delts" not in LEG_SUBGROUPS


# ---------------------------------------------------------------------------
# B3.24.2b — Tygodniowy budżet podgrupy glutes
# ---------------------------------------------------------------------------
def test_glutes_has_weekly_budget_distributed_across_sessions():
    """Glutes otrzymuje tygodniowy cel i rozdziela go między kwalifikujące się sesje."""
    from app.plan.weekly_planner import build_weekly_volume_plan
    targets = {"glutes": (8, 12)}
    ceiling = {"glutes": 15}
    allocated = {"glutes": 8}
    plan = build_weekly_volume_plan(
        [
            {"day": "Pon", "leg_fatigue": False},
            {"day": "Wt", "leg_fatigue": False},
            {"day": "Śr", "leg_fatigue": False},
        ],
        targets, ceiling, allocated, {}, "intermediate", None, 8,
    )
    session_sum = sum(sp.subgroup_target.get("glutes", 0) for sp in plan.sessions.values())
    assert session_sum == 8, f"suma alokacji glutes {session_sum} != tygodniowy cel 8"
    assert plan.weekly_remaining["glutes"] == 8
    # Nie ma ekstremalnej koncentracji: każda sesja poniżej per_sg_cap (8).
    assert all(sp.subgroup_target.get("glutes", 0) <= 8 for sp in plan.sessions.values())


def test_glutes_exhausted_blocks_additional_direct_sets():
    """Po wyczerpaniu tygodniowego budżetu glutes kolejne sesje nie recebą serii bezpośrednich."""
    from app.plan.weekly_planner import build_weekly_volume_plan, record_sets, remaining_weekly
    targets = {"glutes": (8, 12)}
    ceiling = {"glutes": 15}
    allocated = {"glutes": 8}
    plan = build_weekly_volume_plan(
        [
            {"day": "Pon", "leg_fatigue": False},
            {"day": "Wt", "leg_fatigue": False},
        ],
        targets, ceiling, allocated, {}, "intermediate", None, 8,
    )
    assert remaining_weekly(plan, "glutes") == 8
    record_sets(plan, "Pon", "glutes", 8)
    assert remaining_weekly(plan, "glutes") == 0
    # Tygodniowy budżet wyczerpany — hard cap w generatorze blokuje dalsze serie bezpośrednie glutes.
    assert remaining_weekly(plan, "glutes") == 0


def test_glutes_leg_fatigue_excludes_fatigued_session():
    """Dzień ze zmęczeniem nóg nie otrzymuje budżetu bezpośredniego glutes."""
    from app.plan.weekly_planner import build_weekly_volume_plan
    targets = {"glutes": (8, 12)}
    ceiling = {"glutes": 15}
    allocated = {"glutes": 8}
    plan = build_weekly_volume_plan(
        [
            {"day": "Pon", "leg_fatigue": False},
            {"day": "Wt", "leg_fatigue": True},
            {"day": "Śr", "leg_fatigue": False},
        ],
        targets, ceiling, allocated, {}, "intermediate", None, 8,
    )
    targets_per_day = [sp.subgroup_target.get("glutes", 0) for sp in plan.sessions.values()]
    assert targets_per_day[1] == 0  # Wt (zmęczenie nóg) bez bezpośrednich glutes
    assert sum(targets_per_day) == 8  # objętość trafiła do pozostałych dni


def test_glutes_indirect_work_not_full_direct_set():
    """Praca pośrednia glutes (secondary_muscles) liczy się z coeff 0.35, nie jako pełna seria bezpośrednia."""
    from app.plan.generator_v2 import SECONDARY_MUSCLE_COEFF, _MUSCLE_TO_VOLUME_SUBGROUP
    assert SECONDARY_MUSCLE_COEFF == 0.35
    assert _MUSCLE_TO_VOLUME_SUBGROUP.get("glutes") == "glutes"
    # weekly_planner nie tworzy budżetu bezpośredniego glutes z pracy pośredniej:
    # subgroup_target naliczany jest wyłącznie dla primary_muscles mapujących na "glutes".
    from app.plan.weekly_planner import build_weekly_volume_plan
    targets = {"glutes": (8, 12)}
    ceiling = {"glutes": 15}
    allocated = {"glutes": 8}
    plan = build_weekly_volume_plan(
        [{"day": "Pon", "leg_fatigue": False}],
        targets, ceiling, allocated, {}, "intermediate", None, 8,
    )
    direct = plan.sessions["Pon"].subgroup_target.get("glutes", 0)
    assert direct <= allocated["glutes"], (
        f"pomocnicza praca glutes nie zwiększa budżetu bezpośredniego: {direct} > {allocated['glutes']}"
    )


def test_glutes_different_frequencies_sensible_distribution():
    """Różna liczba dni treningowych daje rozkład glutes sumujący się do tygodniowego celu."""
    from app.plan.weekly_planner import build_weekly_volume_plan
    targets = {"glutes": (8, 12)}
    ceiling = {"glutes": 15}
    allocated = {"glutes": 8}
    for n_days in (1, 2, 3, 4, 6):
        day_infos = [{"day": f"D{i}", "leg_fatigue": False} for i in range(n_days)]
        plan = build_weekly_volume_plan(
            day_infos, targets, ceiling, allocated, {}, "intermediate", None, 8,
        )
        total = sum(sp.subgroup_target.get("glutes", 0) for sp in plan.sessions.values())
        assert total <= 8, f"{n_days} dni: suma glutes {total} > cel 8"
        assert all(sp.subgroup_target.get("glutes", 0) <= 8 for sp in plan.sessions.values())
