"""Weekly volume-planning layer.

Planuje cały tydzień treningowy ZAKOŃCZONY przed doborem poszczególnych
ćwiczeń w sesjach. Wyznacza:

* celową liczbę serii bezpośrednich (primary) per podgrupa mięśniowa w
  każdej sesji (subgroup_budget),
* maksymalną łączną liczbę serii w sesji wynikającą z limitu czasu
  (total_budget),
* pozostałą tygodniową objętość bezpośrednią do rozdzielenia (weekly_remaining).

Jest to warstwa decyzyjna wywoływana raz na tydzień, zanim pętla slotów
zacznie wypełniać poszczególne sesje. Dysponuje wyłącznie górnymi limitami
(budżetami) — nie wymusza ćwiczeń, których dobór nadal należy do istniejącej
logiki wyboru. Gdy budżet sesji lub tygodnia jest wyczerpany, dalsza praca
dla danej partii w tej sesji / tygodniu jest ograniczana (świadome rozwiązywanie
konfliktów objętości zamiast bezmyślnego dokładania serii).

Wszystkie limity są wyliczone tak, by nie zmieniać dotychczasowych rezultatów
dla nieograniczonych profili — wiążą dopiero gdy użytkownik narzuca ograniczenia
(krótki czas sesji, mała regeneracja, zmęczenie sportowe).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# Klucz objętości (angielski) -> etykieta priorytetu (polski).
# Duplikowane z generator_v2 celowo, by weekly_planner był samodzielny
# (brak cyklicznego importu).
_VOLUME_KEY_TO_POLISH: dict[str, str] = {
    "chest": "klatka",
    "back": "plecy",
    "side_delts": "barki",
    "front_delts": "barki",
    "rear_delts": "barki",
    "biceps": "biceps",
    "triceps": "triceps",
    "abs": "brzuch",
    "quads": "nogi",
    "hamstrings": "nogi",
    "glutes": "pośladki",
    "calves": "nogi",
}

# Szacunkowy czas jednej serii roboczej wraz z przerwą i przejściem (minuty).
_SET_EXECUTION_MIN = 1.25
_REST_INTERVAL_MIN = 1.0
_TRANSITION_MIN = 0.75
_SET_BLOCK_MIN = _SET_EXECUTION_MIN + _REST_INTERVAL_MIN + _TRANSITION_MIN

# Podgrupy nóg — na dniach ze zmęczeniem krzyżowym po sportowym treningu nóg
# ograniczamy nowe serie bezpośrednie dolnej części ciała (złożone zachowuje
# istniejąca logika slotów).
LEG_SUBGROUPS = frozenset({"quads", "hamstrings", "glutes", "calves"})

# Maksymalna liczba serii bezpośrednich jednej podgrupy w jednej sesji.
# Ustawiona na poziomie zapobiegającym ekstremalnej koncentracji jednej
# partii w jednej sesji, ale nie wiążącym typowych planów (3-5 serii na
# partię i sesję). Realny budżet sesji wynika z rozkładu tygodniowego celu
# (wyliczony poniżej) oraz limitu czasu sesji (total_target).
DEFAULT_DIRECT_PER_SESSION = 8
BEGINNER_DIRECT_PER_SESSION = 8

# Szacunkowy czas jednej serii roboczej wraz z przerwą i przejściem (minuty).
_SET_BLOCK_MIN = _SET_EXECUTION_MIN + _REST_INTERVAL_MIN + _TRANSITION_MIN


@dataclass
class SessionVolumePlan:
    day: str
    # volume subgroup -> celowa liczba serii bezpośrednich w tej sesji (limit górny).
    subgroup_target: dict[str, int] = field(default_factory=dict)
    # Maksymalna łączna liczba serii w tej sesji (wynika z limitu czasu / ćwiczeń).
    total_target: int = 0
    # Zużycie uzupełniane podczas wypełniania slotów.
    used_subgroup: dict[str, int] = field(default_factory=dict)
    used_total: int = 0


@dataclass
class WeeklyVolumePlan:
    sessions: dict[str, SessionVolumePlan]
    # volume subgroup -> serie bezpośrednie仍需要 rozdzielić w tym tygodniu
    # (wyliczone z allocated; maleją w miarę wypełniania sesji).
    weekly_remaining: dict[str, int] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


def _session_total_target(
    session_duration_minutes: int | None,
    exercise_limit: int,
) -> int:
    """Maksymalna liczba serii w sesji wynikająca z limitu czasu i ćwiczeń."""
    by_time = 10 ** 9
    if session_duration_minutes is not None:
        by_time = max(3, int(session_duration_minutes / _SET_BLOCK_MIN))
    by_exercises = exercise_limit * 4  # ok. 4 serie na ćwiczenie w górnym zakresie
    return max(3, min(by_time, by_exercises))


def build_weekly_volume_plan(
    day_infos: list[dict[str, Any]],
    volume_targets: dict[str, tuple[int, int]],
    ceiling_by_muscle: dict[str, int],
    allocated_by_muscle: dict[str, int],
    priority_scores: dict[str, int],
    training_level: str | None,
    session_duration_minutes: int | None,
    exercise_limit: int,
    session_subgroups: dict[str, set[str]] | None = None,
) -> WeeklyVolumePlan:
    """Wyczyść tygodniowy plan objętości bezpośredniej przed doborem ćwiczeń.

    `day_infos` — lista słowników z kluczami:
      - "day": nazwa dnia (str)
      - "leg_fatigue": bool, czy dzień obciążony sportowo (nogi)
    `session_subgroups` — opcjonalny map dzień -> zbiór podgrup trenowanych w tej
      sesji. Jeśli podany, budżet per sesję ustawiany jest tylko dla sesji, które
      faktycznie trenują daną podgrupę (nie trafia w sesje dolne dla klatki itp.).
    """
    tl = (training_level or "").strip().casefold()
    beginner = tl in {"początkujący", "beginner"}
    per_sg_cap = BEGINNER_DIRECT_PER_SESSION if beginner else DEFAULT_DIRECT_PER_SESSION

    notes: list[str] = []

    # Tygodniowy cel bezpośredni per podgrupa. Używamy allocated (podłoga +
    # waga priorytetu) jako celu; sufity (ceiling) twardo ograniczają.
    weekly_remaining: dict[str, int] = {
        sg: max(0, int(allocated_by_muscle.get(sg, 0))) for sg in volume_targets
    }

    sessions: dict[str, SessionVolumePlan] = {}
    for info in day_infos:
        day = info["day"]
        leg_fatigue = bool(info.get("leg_fatigue"))
        total_target = _session_total_target(session_duration_minutes, exercise_limit)

        subgroup_target: dict[str, int] = {}
        for sg in volume_targets:
            # Początkowo zero — rzeczywisty budżet sesji zostanie wyliczone
            # w rozkładzie poniżej. Dni ze zmęczeniem nóg nie otrzymują
            # nowej bezpośredniej pracy nóg (pozostaje na 0).
            subgroup_target[sg] = 0

        sessions[day] = SessionVolumePlan(
            day=day,
            subgroup_target=subgroup_target,
            total_target=total_target,
        )

    # Rozdziel cel tygodniowy (weekly_goal) między sesje. Każda kwalifikująca
    # sesja otrzymuje budżet do per_sg_cap; suma może przekraczać weekly_goal,
    # ale rzeczywista dostarczona objętość jest ograniczana przez
    # weekly_remaining (twardy limit tygodniowy egzekwowany na poziomie slotów).
    subgroups_sorted = sorted(
        volume_targets.keys(),
        key=lambda sg: -priority_scores.get(_VOLUME_KEY_TO_POLISH.get(sg, ""), 0),
    )
    for sg in subgroups_sorted:
        allocated = int(allocated_by_muscle.get(sg, 0))
        if allocated <= 0:
            weekly_remaining[sg] = 0
            continue
        ceiling = ceiling_by_muscle.get(sg, allocated)
        # Tygodniowy cel nie może przekraczać twardego sufitu.
        weekly_goal = min(allocated, ceiling)
        if weekly_goal <= 0:
            weekly_remaining[sg] = 0
            continue

        for info in day_infos:
            day = info["day"]
            sp = sessions[day]
            # Jeśli znane są podgrupy per sesja, pomiń sesje bez danej partii.
            if session_subgroups is not None and sg not in session_subgroups.get(day, set()):
                sp.subgroup_target[sg] = 0
                continue
            # Dni ze zmęczeniem nóg nie otrzymują nowej bezpośredniej pracy nóg.
            if bool(info.get("leg_fatigue")) and sg in LEG_SUBGROUPS:
                sp.subgroup_target[sg] = 0
                continue
            # Budżet per sesję: nie więcej niż per_sg_cap (przeciwko koncentracji).
            sp.subgroup_target[sg] = min(weekly_goal, per_sg_cap)

        # weekly_remaining to prawdziwy pozostały budżet tygodniowy. Zaczyna od
        # weekly_goal (rowne allocated, bo weekly_goal = min(allocated, ceiling)
        # a allocated <= ceiling). record_sets zmniejsza go w miarę dodawania
        # serii; gdy osiągnie 0, dalsza praca bezpośredniej tej partii jest
        # blokowana na poziomie slotu (twardy limit, nie tylko kara w rankingu).
        weekly_remaining[sg] = weekly_goal

    return WeeklyVolumePlan(
        sessions=sessions,
        weekly_remaining=weekly_remaining,
        notes=notes,
    )


def remaining_for_session(
    plan: WeeklyVolumePlan,
    day: str,
    subgroup: str,
) -> int:
    """Pozostałe serie bezpośrednie dla podgrupy w tej sesji (do wykorzystania)."""
    sp = plan.sessions.get(day)
    if sp is None:
        return 0
    return max(0, sp.subgroup_target.get(subgroup, 0) - sp.used_subgroup.get(subgroup, 0))


def remaining_weekly(plan: WeeklyVolumePlan, subgroup: str) -> int:
    return max(0, int(plan.weekly_remaining.get(subgroup, 0)))


def total_remaining_for_session(plan: WeeklyVolumePlan, day: str) -> int:
    sp = plan.sessions.get(day)
    if sp is None:
        return 0
    return max(0, sp.total_target - sp.used_total)


def record_sets(plan: WeeklyVolumePlan, day: str, subgroup: str, sets_val: int) -> None:
    """Zapisz zużyte serie bezpośrednie (wywoływane po dobraniu ćwiczenia)."""
    sp = plan.sessions.get(day)
    if sp is None:
        return
    sp.used_subgroup[subgroup] = sp.used_subgroup.get(subgroup, 0) + sets_val
    sp.used_total = sp.used_total + sets_val
    if subgroup in plan.weekly_remaining:
        plan.weekly_remaining[subgroup] = max(0, plan.weekly_remaining[subgroup] - sets_val)
