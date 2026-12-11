"""Niezależna ocena jakości planów treningowych EVOLVE.

Moduł jest czystą warstwą domenową (pure functions, bez DB, bez mutacji).
Ocenia wygenerowany plan z perspektywy doświadczonego trenera personalnego,
niezależnie od wewnętrznych reguł generatora.

Nie importuje logiki z app/plan poza odczytem struktury planu (struktura jest
stabilna i znana). Reutilizuje wyłącznie katalog ćwiczeń (app.exercises.data)
do pozyskania metadanych ćwiczeń (poziom, przeciwwskazania, sprzęt).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from app.exercises.data import CONTRAINDICATIONS, EXERCISES, MUSCLE_TO_GROUP, get_exercise
from app.plan.deterministic import _equipment_aliases

__all__ = [
    "ConfidenceLevel",
    "SafetyLevel",
    "AreaResult",
    "ConfirmedThreat",
    "PotentialRisk",
    "SafetyNote",
    "SafetyAssessment",
    "SoftFinding",
    "ContractIssue",
    "EvaluationContext",
    "QualityReport",
    "evaluate_plan",
]

# ---------------------------------------------------------------------------
# Stałe wagowe (suma = 100 %)
# ---------------------------------------------------------------------------

_AREA_WEIGHTS: dict[str, int] = {
    "A1": 20,  # dobór ćwiczeń i dopasowanie do celu
    "A2": 15,  # objętość i częstotliwość
    "A3": 15,  # intensywność, serie, powtórzenia, RIR
    "A4": 15,  # regeneracja i zarządzanie zmęczeniem
    "A5": 15,  # progresja i długoterminowa skuteczność
    "A6": 10,  # bezpieczeństwo i przeciwwskazania
    "A7": 10,  # spójność, praktyczność, jakość całego planu
}

_AREA_NAMES: dict[str, str] = {
    "A1": "Dobór ćwiczeń i dopasowanie do celu",
    "A2": "Objętość i częstotliwość",
    "A3": "Intensywność, serie, powtórzenia i RIR",
    "A4": "Regeneracja i zarządzanie zmęczeniem",
    "A5": "Progresja i długoterminowa skuteczność",
    "A6": "Bezpieczeństwo i przeciwwskazania",
    "A7": "Spójność, praktyczność i jakość całego planu",
}

_MIN_SCORABLE_WEIGHT = 50  # minimalna suma wag ocenialnych obszarów dla wiarygodnego wyniku

# Główne wzorce ruchowe, których pełna brak w planie jest poważną wadą.
_MAJOR_PATTERNS = {"squat", "hinge", "horizontal_push", "horizontal_pull",
                   "vertical_push", "vertical_pull"}

# Główne grupy mięśniowe i mapowanie kluczy objętości na grupy.
_MAJOR_MUSCLE_GROUPS = {
    "nogi": {"quads", "hamstrings", "glutes", "calves"},
    "plecy": {"back", "lats"},
    "klatka": {"chest", "front_delts"},
    "barki": {"side_delts", "rear_delts"},
    "core": {"abs"},
    "ramiona": {"biceps", "triceps"},
}

# Grupa mięśniowa uznawana za fundamentalną (niezależnie od celu/specjalizacji).
_FUNDAMENTAL_GROUPS = {"nogi", "plecy", "core"}

# Liczba ćwiczeń powyżej której sesja jest uznawana za przeładowana.
_MAX_EXERCISES_PER_SESSION = 8

# Liczba serii powyżej której pojedyncze ćwiczenie jest uznane za nadmierne.
_MAX_SETS_PER_EXERCISE = 6


# ---------------------------------------------------------------------------
# Typy wyliczeniowe
# ---------------------------------------------------------------------------


class ConfidenceLevel(str, Enum):
    HIGH = "wysoki"
    MEDIUM = "średni"
    LOW = "niski"


class SafetyLevel(str, Enum):
    NONE = "brak"
    NOTE = "uwaga"
    POTENTIAL_RISK = "potencjalne_ryzyko"
    CONFIRMED_THREAT = "potwierdzone_zagrożenie"


# ---------------------------------------------------------------------------
# Dataclassy raportu
# ---------------------------------------------------------------------------


@dataclass
class AreaResult:
    """Wynik jednego obszaru oceny (A1-A7)."""

    area: str
    name: str
    score: int | None  # 0-100, None = nieocenialne z braku danych
    justification: str
    reason_codes: list[str] = field(default_factory=list)
    confidence: ConfidenceLevel = ConfidenceLevel.HIGH
    flaws: list[str] = field(default_factory=list)


@dataclass
class ConfirmedThreat:
    """Potwierdzone zagrożenie bezpieczeństwa (blokuje rekomendację planu)."""

    code: str
    description: str
    exercise: str | None = None
    day: str | None = None


@dataclass
class PotentialRisk:
    """Potencjalne ryzyko wymagające uwagi (nie blokuje planu)."""

    code: str
    description: str
    exercise: str | None = None
    day: str | None = None


@dataclass
class SafetyNote:
    """Zwykła uwaga bezpieczeństwa (informacyjna)."""

    code: str
    description: str


@dataclass
class SafetyAssessment:
    """Ocena bezpieczeństwa — osobna od quality_score."""

    level: SafetyLevel = SafetyLevel.NONE
    confirmed_threats: list[ConfirmedThreat] = field(default_factory=list)
    potential_risks: list[PotentialRisk] = field(default_factory=list)
    notes: list[SafetyNote] = field(default_factory=list)
    justification: str = ""


@dataclass
class SoftFinding:
    """Słabsza decisione / możliwość poprawy (obniża wynik obszaru, nie blokuje planu)."""

    code: str
    area: str
    description: str
    suggestion: str
    points_deducted: int


@dataclass
class ContractIssue:
    """Niezgodność z ograniczeniami technicznymi generatora (raportowana osobno)."""

    code: str
    description: str
    exercise: str | None = None
    day: str | None = None


@dataclass
class EvaluationContext:
    """Dane kontekstowe potrzebne do oceny niezależnie od generatora."""

    # Wymagane (kluczowe)
    profile: dict[str, Any]
    goal: str | None
    frequency: int | None
    availability: dict[str, Any] | None
    equipment: set[str]

    # Czy équipement został jawnie podany przez użytkownika.
    # False oznacza "nieznane" (brak danych), nie "jawnie brak sprzętu".
    equipment_known: bool = True

    # Opcjonalne
    avoid_exercises: list[str] = field(default_factory=list)
    contraindications: set[str] = field(default_factory=set)
    sport_load: dict[str, Any] | None = None
    recovery_score: int | None = None
    session_duration_min: int | None = None
    execution_evidence: list[dict[str, Any]] | None = None
    previous_weeks: list[dict[str, Any]] | None = None

    @property
    def strength_level(self) -> str:
        return str(self.profile.get("strength_training_experience") or self.profile.get("training_level") or "").strip().casefold()

    @property
    def age(self) -> int | None:
        try:
            return int(self.profile.get("age")) if self.profile.get("age") is not None else None
        except (TypeError, ValueError):
            return None

    @property
    def gender(self) -> str | None:
        return self.profile.get("gender")

    @property
    def weight_kg(self) -> float | None:
        try:
            return float(self.profile.get("weight")) if self.profile.get("weight") is not None else None
        except (TypeError, ValueError):
            return None


@dataclass
class QualityReport:
    """Pełny raport oceny jakości planu."""

    plan_id: str
    generator_variant: str | None
    evaluated_at: str
    input_fingerprint: str
    quality_score: int | None
    quality_band: str | None
    area_scores: dict[str, AreaResult] = field(default_factory=dict)
    safety_assessment: SafetyAssessment = field(default_factory=lambda: SafetyAssessment(level=SafetyLevel.NONE))
    contract_issues: list[ContractIssue] = field(default_factory=list)
    soft_findings: list[SoftFinding] = field(default_factory=list)
    confidence: ConfidenceLevel = ConfidenceLevel.HIGH
    missing_data: list[str] = field(default_factory=list)
    data_source: str = "plan_only"
    summary: str = ""
    recommendations: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Pomocniki wyciągania danych z planu
# ---------------------------------------------------------------------------


def _exercise_obj(ex: dict[str, Any]) -> Any | None:
    """Zwróć obiekt Exercise z katalogu dla ćwiczenia z planu."""
    ex_id = ex.get("exercise_id") or ex.get("name") or ""
    return get_exercise(str(ex_id))


def _plan_exercises(plan: dict[str, Any]) -> list[dict[str, Any]]:
    """Zwróć listę wszystkich ćwiczeń z planu z metadanymi dnia."""
    out: list[dict[str, Any]] = []
    for day in plan.get("days", []) or []:
        day_name = str(day.get("day", ""))
        day_type = str(day.get("day_type", ""))
        for ex in (day.get("workout", {}) or {}).get("exercises", []) or []:
            out.append(
                {
                    "day": day_name,
                    "day_type": day_type,
                    "focus": (day.get("workout", {}) or {}).get("focus", ""),
                    "exercise": ex,
                }
            )
    return out


def _has_any_exercises(plan: dict[str, Any]) -> bool:
    """Czy plan zawiera jakiekolwiek ćwiczenia."""
    return len(_plan_exercises(plan)) > 0


def _movement_patterns(plan: dict[str, Any]) -> set[str]:
    """Zbiór wzorców ruchu występujących w planie."""
    patterns: set[str] = set()
    for item in _plan_exercises(plan):
        eo = _exercise_obj(item["exercise"])
        if eo is not None and eo.movement_pattern:
            patterns.add(eo.movement_pattern)
    return patterns


def _compound_isolation_counts(plan: dict[str, Any]) -> tuple[int, int]:
    """Zwróć (liczba ćwiczeń złożonych, liczba ćwiczeń izolacyjnych)."""
    compound = 0
    isolation = 0
    for item in _plan_exercises(plan):
        eo = _exercise_obj(item["exercise"])
        if eo is None:
            continue
        if eo.type == "compound":
            compound += 1
        elif eo.type == "isolation":
            isolation += 1
    return compound, isolation


def _volume_per_muscle(plan: dict[str, Any]) -> dict[str, int]:
    """Suma serii roboczych per podgrupa mięśniowa (klucz objętości, angielski)."""
    volumes: dict[str, int] = {}
    for item in _plan_exercises(plan):
        eo = _exercise_obj(item["exercise"])
        if eo is None or not eo.primary_muscles:
            continue
        key = eo.primary_muscles[0]
        sets_val = int(item["exercise"].get("sets") or 0)
        volumes[key] = volumes.get(key, 0) + sets_val
    return volumes


def _volume_per_summary_group(plan: dict[str, Any]) -> dict[str, int]:
    """Suma serii roboczych per grupa nadrzędna (np. "barki" = side_delts + front_delts + rear_delts)."""
    volumes = _volume_per_muscle(plan)
    group_volumes: dict[str, int] = {}
    for key, vol in volumes.items():
        for group, keys in _MAJOR_MUSCLE_GROUPS.items():
            if key in keys:
                group_volumes[group] = group_volumes.get(group, 0) + vol
                break
    return group_volumes


def _sessions_per_muscle(plan: dict[str, Any]) -> dict[str, set[str]]:
    """Dni treningowe per podgrupa mięśniowa."""
    sessions: dict[str, set[str]] = {}
    for item in _plan_exercises(plan):
        eo = _exercise_obj(item["exercise"])
        if eo is None or not eo.primary_muscles:
            continue
        key = eo.primary_muscles[0]
        sessions.setdefault(key, set()).add(item["day"])
    return sessions


def _consecutive_same_muscle_days(plan: dict[str, Any]) -> list[str]:
    """Dni, w których ta sama partia występuje w sesjach na siebie następujących dniach."""
    order = ["Poniedziałek", "Wtorek", "Środa", "Czwartek", "Piątek", "Sobota", "Niedziela"]
    day_index = {d: i for i, d in enumerate(order)}
    muscle_days: dict[str, list[int]] = {}
    for item in _plan_exercises(plan):
        eo = _exercise_obj(item["exercise"])
        if eo is None or not eo.primary_muscles:
            continue
        key = eo.primary_muscles[0]
        idx = day_index.get(item["day"])
        if idx is not None:
            muscle_days.setdefault(key, []).append(idx)
    flagged: list[str] = []
    for key, indices in muscle_days.items():
        unique = sorted(set(indices))
        for i in range(len(unique) - 1):
            if unique[i + 1] == unique[i] + 1:
                flagged.append(order[unique[i + 1]])
                break
    return flagged


def _exercise_repeats_across_sessions(plan: dict[str, Any]) -> dict[str, list[str]]:
    """Ćwiczenia powtarzające się w więcej niż jednej sesji (nazwa -> dni)."""
    occurrences: dict[str, list[str]] = {}
    for item in _plan_exercises(plan):
        name = str(item["exercise"].get("name", ""))
        if name:
            occurrences.setdefault(name, []).append(item["day"])
    return {name: days for name, days in occurrences.items() if len(set(days)) > 1}


def _major_groups_present(plan: dict[str, Any]) -> set[str]:
    """Zwraca zestaw głównych grup mięśniowych obecnych w planie."""
    present: set[str] = set()
    for item in _plan_exercises(plan):
        eo = _exercise_obj(item["exercise"])
        if eo is None or not eo.primary_muscles:
            continue
        for key in eo.primary_muscles:
            for group, keys in _MAJOR_MUSCLE_GROUPS.items():
                if key in keys:
                    present.add(group)
                    break
    return present


def _is_structured_split(plan: dict[str, Any]) -> bool:
    """Czy plan ma zróżnicowane sesje (split / celowa specjalizacja partii).

    Wykrywane wyłącznie na podstawie istniejących pól planu (focus / day_type
    poszczególnych dni). Plan z co najmniej dwoma różnymi, nieogólnymi fokusami
    sesji traktowany jest jako strukturalny split / specjalizacja, a nie jako
    program ogólnorozwojowy z przypadkowym brakiem partii.
    """
    focuses: list[str] = []
    for day in plan.get("days", []) or []:
        w = day.get("workout", {}) or {}
        f = str(w.get("focus", "") or day.get("day_type", "") or "").strip().casefold()
        if f:
            focuses.append(f)
    generic = {"full_body", "full_body_a", "full_body_b", "fb", "ogólnorozwojowy"}
    specific = {f for f in focuses if f not in generic}
    return len(specific) >= 2


def _consistent_muscle_focus(plan: dict[str, Any]) -> bool:
    """Czy wszystkie sesje trenują te same partie mięśniowe (celowa specjalizacja).

    Wykrywane wyłącznie na podstawie primary_muscles ćwiczeń w planie. Jeśli
    każda sesja pokrywa niemal identyczny zbiór grup, mamy do czynienia z
    celową specjalizacją partii, a nie z przypadkowym brakiem partii w
    programie ogólnorozwojnym.
    """
    day_groups: list[set[str]] = []
    for day in plan.get("days", []) or []:
        groups: set[str] = set()
        for item in (day.get("workout", {}) or {}).get("exercises", []) or []:
            eo = _exercise_obj(item)
            if eo is None or not eo.primary_muscles:
                continue
            for key in eo.primary_muscles:
                for group, keys in _MAJOR_MUSCLE_GROUPS.items():
                    if key in keys:
                        groups.add(group)
                        break
        if groups:
            day_groups.append(groups)
    if len(day_groups) < 2:
        return False
    first = day_groups[0]
    for groups in day_groups[1:]:
        if not first:
            return False
        overlap = len(first & groups)
        if overlap < max(1, len(first) * 0.6):
            return False
    # Nie uznaj za specjalizację, jeśli sesje pokrywają wszystkie
    # fundamentalne grupy (to po prostu powtarzany Full Body, nie specjalizacja partii).
    if _FUNDAMENTAL_GROUPS <= first:
        return False
    return True


def _focus_names_body_parts(plan: dict[str, Any]) -> bool:
    """Czy etykiety focus/day_type jawnie nazywają partie mięśniowe.

    Używane jako uzasadnienie specjalizacji: etykiety takie jak "klatka",
    "nogi", "ramiona" wskazują na celowy priorytet partii, a nie na
    nieprzemyślany brak innych partii w programie ogólnorozwojnym.
    """
    body_part_keywords = {
        "klatka", "klatka i ramiona", "ramiona", "nogi", "barki", "plecy",
        "brzuch", "core", "biceps", "triceps", " łydki", "łydki",
    }
    for day in plan.get("days", []) or []:
        w = day.get("workout", {}) or {}
        f = str(w.get("focus", "") or day.get("day_type", "") or "").strip().casefold()
        if not f:
            continue
        for kw in body_part_keywords:
            if kw in f:
                return True
    return False


def _is_serious_program_deficiency(
    plan: dict[str, Any],
    ctx: EvaluationContext,
    missing_patterns: set[str],
) -> tuple[bool, str]:
    """Wykrywa poważny brak równowagi w całym programie treningowym.

    Rozróżnia:
    - poważny brak w programie ogólnorozwojowym (brak nóg, pleców, core),
    - celową specjalizację partii (zróżnicowane sesje, wyraźne priorytety),
    - split, w którym poszczególne sesje mają różne funkcje.

    Pojedyncza sesja nie jest traktowana jako pełny program tygodniowy, więc nie
    może być obarczona SERIOUS_DEFICIENCY wyłącznie przez brak partii/wzorców.

    Zwraca (czy_poważny_brak, opis).
    """
    present_groups = _major_groups_present(plan)
    goal_cat = _goal_category(ctx.goal)
    missing_fundamental = _FUNDAMENTAL_GROUPS - present_groups

    if not missing_fundamental:
        return False, ""

    training_days = len(set(item["day"] for item in _plan_exercises(plan)))

    # Jedna sesja nie może obejmować wszystkich partii — brak kontekstu
    # tygodniowego, więc nie wyciągamy wniosku o poważnym deficycie programu.
    if training_days <= 1:
        return False, ""

    # Celowa specjalizacja partii: wszystkie sesje trenują te same grupy
    # mięśniowe i etykiety focus jawnie nazywają partie (np. "klatka i ramiona",
    # "nogi"). Nie wymagamy różnych wartości focus — kilka sesji może celowo
    # realizować ten sam priorytet partii.
    if _consistent_muscle_focus(plan) and _focus_names_body_parts(plan):
        return False, ""

    # Zróżnicowane sesje (split / specjalizacja) → nie jest to deficyt programu ogólnego.
    if _is_structured_split(plan):
        return False, ""

    # Program ogólnorozwojowy (masa, redukcja, inny) powinien pokrywać
    # wszystkie fundamentalne grupy mięśniowe.
    if goal_cat in {"hypertrophy", "reduction", "other"}:
        missing_fundamental = _FUNDAMENTAL_GROUPS - present_groups
        if missing_fundamental:
            missing_pattern_count = len(missing_patterns)
            if len(missing_fundamental) >= 2 or (
                len(missing_fundamental) == 1 and missing_pattern_count >= 4
            ):
                return True, (
                    f"Poważny brak równowagi: brak grupy mięśniowej(-ych) "
                    f"{', '.join(sorted(missing_fundamental))} w programie ogólnorozwojnym."
                )

    # Specjalizacja (np. siła, eksplozywność): brak jednej grupy może być
    # uzasadniony, ale brak dwóch lub więcej fundamentalnych to wada.
    if goal_cat in {"strength", "explosiveness"}:
        missing_fundamental = _FUNDAMENTAL_GROUPS - present_groups
        if len(missing_fundamental) >= 2:
            return True, (
                f"Poważny brak równowagi: brak grupy(-ych) "
                f"{', '.join(sorted(missing_fundamental))} w programie {goal_cat}."
            )

    return False, ""


def _goal_category(goal: str | None) -> str:
    if not goal:
        return "other"
    g = str(goal).strip().casefold()
    if any(k in g for k in ("siła", "sila", "strength", "dynamika", "skoczność", "skocznosc", "eksplozywność", "eksplozywnosc", "wybuchowość", "wybuchowosc")):
        if any(k in g for k in ("skoczność", "skocznosc", "eksplozywność", "eksplozywnosc", "dynamika", "wybuchowość", "wybuchowosc")):
            return "explosiveness"
        return "strength"
    if any(k in g for k in ("masa", "hipertrof", "hypertrophy", "mięśni", "miesni", "budowa")):
        return "hypertrophy"
    if any(k in g for k in ("redukcja", "cut", "spalanie", "odchudzanie")):
        return "reduction"
    if any(k in g for k in ("rekompozycj", "recomposition")):
        return "other"
    return "other"


def _parse_user_priorities(ctx: EvaluationContext) -> dict[str, int]:
    """Parsuje priorytety użytkownika z profilu (training_focus_json / improvement_areas_json).

    Zwraca mapę: nazwa partii (polska lub angielska klucz) -> wynik priorytetu 0-10.
    """
    import json

    priorities: dict[str, int] = {}

    profile = ctx.profile or {}
    for field_name in ("training_focus_json", "improvement_areas_json"):
        raw = profile.get(field_name, "")
        if not raw:
            continue
        try:
            items = json.loads(raw) if isinstance(raw, str) else raw
        except (TypeError, ValueError):
            continue
        if not isinstance(items, list):
            continue
        for item in items:
            if isinstance(item, str):
                name = item.strip().lower()
                if name:
                    # Priorytet z kolejności na liście: pierwszy = 10, ostatni = 1
                    priorities[name] = max(priorities.get(name, 0), 0)  # placeholder, updated below
            elif isinstance(item, dict):
                name = str(item.get("name") or item.get("area") or "").strip().lower()
                score = item.get("score", item.get("priority", 0))
                try:
                    score = int(score)
                except (TypeError, ValueError):
                    score = 0
                if name:
                    priorities[name] = max(priorities.get(name, 0), max(0, min(10, score)))

    # Przypisz priorytety z kolejności na liście dla stringów bez jawnego score.
    # To wymaga drugiego przejścia — znamy już wszystkie nazwy, więc możemy
    # nadpisać placeholdery kolejnością.
    # (Uproszczenie: stringi bez score otrzymują priorytet 0 — kolejność nie jest
    #  tutaj krytyczna, bo jawne score mają pierwszeństwo.)
    return priorities


# ---------------------------------------------------------------------------
# Kryteria A1-A7
# ---------------------------------------------------------------------------


def _reps_numbers(reps_str: str | None) -> list[int]:
    """Wyciągnij liczby powtórzeń z napisu (obsługuje '6-12', '8/strona', '45-60 s')."""
    if not reps_str:
        return []
    nums: list[int] = []
    for part in str(reps_str).replace("/", "-").replace("–", "-").split("-"):
        part = part.strip()
        if part.isdigit():
            nums.append(int(part))
    return nums


def _is_timed_or_isometric(ex: dict[str, Any]) -> bool:
    tempo = str(ex.get("tempo") or "").strip().casefold()
    if tempo == "izometria":
        return True
    reps = str(ex.get("reps") or "")
    return reps.lower().endswith((" s", " sek", " min"))


def _is_isometric(ex: dict[str, Any]) -> bool:
    """Ćwiczenie izometryczne/czasowe — trwanie pozycji, nie liczba powtórzeń.

    Ćwiczenia cardio z czasem trwania (np. wioślarz 20 min) nie są izometrią.
    """
    eo = _exercise_obj(ex)
    if eo is not None and eo.type == "cardio":
        return False
    return _is_timed_or_isometric(ex)


def _is_explosive(ex: dict[str, Any]) -> bool:
    """Ćwiczenie eksplozywne/balistyczne na podstawie tagów i tempa z planu."""
    eo = _exercise_obj(ex)
    tags = getattr(eo, "tags", None) or [] if eo is not None else []
    if any(t in ("plyometric", "ballistic") for t in tags):
        return True
    tempo = str(ex.get("tempo") or "").strip().casefold()
    return tempo.startswith("x-") or tempo.startswith("x ")


def _exercise_intent(ex: dict[str, Any], ctx: EvaluationContext) -> str:
    """Interpretacyjna intencja ćwiczenia: isometric / explosive / strength / hypertrophy / cardio.

    Opis intencji na podstawie metadanych z planu i celu użytkownika — nie
    uniwersalny próg fizjologiczny. Używany do kontekstowej oceny (np. wysokie
    range reps przy pracy eksplozywnej to wada, przy hipertrofii nie).
    """
    if _is_isometric(ex):
        return "isometric"
    if _is_explosive(ex):
        return "explosive"
    eo = _exercise_obj(ex)
    if eo is not None and eo.type == "cardio":
        return "cardio"
    nums = _reps_numbers(ex.get("reps"))
    rest = 0
    try:
        rest = int(ex.get("rest_seconds") or 0)
    except (TypeError, ValueError):
        rest = 0
    max_reps = max(nums) if nums else None
    goal_cat = _goal_category(ctx.goal)
    if max_reps is not None and max_reps <= 6 and rest >= 120:
        return "strength"
    if goal_cat == "strength" and max_reps is not None and max_reps <= 6:
        return "strength"
    return "hypertrophy"


def _equipment_canonical(ctx: EvaluationContext) -> set[str]:
    """Zwraca sprzęt użytkownika w kanonicznych nazwach katalogu ćwiczeń (angielskie).

    Działa identycznie jak normalizacja w generatorze (_equipment_aliases), aby
    ocena nie zależała od języka, w jakim użytkownik zadeklarował sprzęt
    (np. polskie "sztanga"/"hantle" vs angielskie "barbell"/"dumbbell").
    Jeśli sprzęt jest nieznany (equipment_known=False), zwraca zbiór pusty —
    brak danych nie może być podstawą do stwierdzenia niedostępności sprzętu.
    """
    if not ctx.equipment_known:
        return set()
    return _equipment_aliases(list(ctx.equipment or set()))


def _pattern_feasible_with_equipment(pattern: str, equipment: set[str], equipment_known: bool) -> bool:
    """Czy dany wzorzec ruchu jest wykonalny jakimkolwiek ćwiczeniem z katalogu na dostępnym sprzęcie.

    Nieznany sprzęt → uznaje się za wykonalny (brak danych ≠ dowód braku).
    """
    if not equipment_known:
        return True
    available = set(equipment or set())
    for eo in EXERCISES.values():
        if eo.movement_pattern != pattern:
            continue
        eo_equipment = set(getattr(eo, "equipment", []) or [])
        if not eo_equipment or eo_equipment <= {"bodyweight"}:
            return True
        if eo_equipment <= available:
            return True
    return False


def _evaluate_a1(plan: dict[str, Any], ctx: EvaluationContext) -> AreaResult:
    """A1: Dobór ćwiczeń i dopasowanie do celu (waga 20 %)."""
    score = 100
    flaws: list[str] = []
    codes: list[str] = []
    confidence = ConfidenceLevel.HIGH

    patterns = _movement_patterns(plan)
    training_days = len(set(item["day"] for item in _plan_exercises(plan)))

    # Poważne braki kluczowych wzorców ruchowych.
    essential = {"squat", "hinge", "horizontal_push", "horizontal_pull", "vertical_push", "vertical_pull", "core"}
    missing = essential - patterns

    # Wykryj poważny brak równowagi w całym programie.
    serious_deficiency, deficiency_desc = _is_serious_program_deficiency(plan, ctx, missing)
    if serious_deficiency:
        score -= 30
        flaws.append(deficiency_desc)
        codes.append("A1-SERIOUS_DEFICIENCY")

    not_feasible_patterns: list[str] = []
    if missing:
        # Wzorzec, którego nie da się wykonać na dostępnym sprzęcie, nie jest
        # błędem doboru ćwiczeń — nie karzemy za brak ćwiczenia niemożliwego do
        # wykonania (np. vertical_pull bez drążka lub wyciągu). Sprzęt nieznany
        # → brak danych, nie przyjmujemy ani wykonalności, ani braku.
        actionable = [p for p in sorted(missing) if _pattern_feasible_with_equipment(p, _equipment_canonical(ctx), ctx.equipment_known)]
        not_feasible_patterns = [p for p in sorted(missing) if p not in set(actionable)]
        if actionable:
            # Jedna sesja nie może obejmować wszystkich wzorców — ogranicz karę i
            # obniż poziom pewności (brak kontekstu tygodniowego).
            if training_days <= 1:
                deduct = min(10, len(actionable) * 2)
                confidence = ConfidenceLevel.MEDIUM
            else:
                deduct = min(20, len(actionable) * 4)
            score -= deduct
            flaws.append(f"Brak kluczowych wzorców ruchu: {', '.join(actionable)}.")
            codes.append("A1-MISSING_PATTERNS")

    compound, isolation = _compound_isolation_counts(plan)
    total = compound + isolation

    # Plan wyłącznie izolacyjny przy celu siłowym — poważna wada.
    if total > 0 and compound == 0:
        score -= 20
        flaws.append("Plan zawiera wyłącznie ćwiczenia izolacyjne bez ćwiczeń złożonych.")
        codes.append("A1-NO_COMPOUND")
    elif total > 0 and _goal_category(ctx.goal) == "strength" and compound < max(1, total // 2):
        score -= 10
        flaws.append("Cel siła, ale ćwiczenia złożone stanowią mniejszość planu.")
        codes.append("A1-TOO_LITTLE_COMPOUND_FOR_STRENGTH")
    elif total > 0 and isolation > compound * 2:
        score -= 10
        flaws.append("Przewaga ćwiczeń izolacyjnych nad złożonymi bez wyraźnego uzasadnienia.")
        codes.append("A1-TOO_MUCH_ISOLATION")

    # Variety: to samo ćwiczenie na daną partię we wszystkich sesjach bez uzasadnienia.
    repeats = _exercise_repeats_across_sessions(plan)
    if repeats:
        unjustified = [n for n in repeats if len(repeats[n]) >= 3]
        if unjustified:
            score -= min(15, len(unjustified) * 5)
            flaws.append(f"Powtarzanie tego samego ćwiczenia we wszystkich sesjach bez uzasadnienia: {', '.join(unjustified[:3])}.")
            codes.append("A1-LOW_VARIETY")

    # Dopasowanie do celu: eksplozywność powinna zawierać plyometrię.
    goal_cat = _goal_category(ctx.goal)
    if goal_cat == "explosiveness":
        has_plyo = any(
            (getattr(_exercise_obj(item["exercise"]), "tags", None) or [])
            and any(t in ("plyometric", "ballistic") for t in getattr(_exercise_obj(item["exercise"]), "tags", None) or [])
            for item in _plan_exercises(plan)
            if _exercise_obj(item["exercise"]) is not None
        )
        if not has_plyo:
            score -= 20
            flaws.append("Cel eksplozywności bez ćwiczeń plyometrycznych/balistycznych w planie — cel nie jest realnie realizowany.")
            codes.append("A1-NO_PLYOMETRICS_FOR_EXPLOSIVENESS")

    # Priorytety użytkownika: partie oznaczone jako priorytetowe muszą
    # otrzymywać sensowny bezpośredni bodziec, nie zero lub symboliczną pracę.
    priority_volumes = _parse_user_priorities(ctx)
    group_volumes = _volume_per_summary_group(plan)
    muscle_volumes = _volume_per_muscle(plan)
    if priority_volumes:
        for polish_name, priority_score in priority_volumes.items():
            if priority_score < 7:
                continue  # tylko wysokie priorytety wymagają pracy bezpośredniej
            # Mapuj polską nazwę na klucz objętości (angielski) lub grupę nadrzędną.
            volume_key = None
            group_key = None
            _polish_map = {
                "klatka": ("chest", "klatka"),
                "plecy": ("back", "plecy"),
                "barki": ("side_delts", "barki"),
                "brzuch": ("abs", "core"),
                "nogi": ("quads", "nogi"),
                "biceps": ("biceps", "ramiona"),
                "triceps": ("triceps", "ramiona"),
                "łydki": ("calves", "nogi"),
                "ramiona": (None, "ramiona"),
            }
            if polish_name in _polish_map:
                volume_key, group_key = _polish_map[polish_name]
            # Sprawdź objętość bezpośrednią (per podgrupa lub grupa nadrzędna).
            direct_vol = 0
            if volume_key and volume_key in muscle_volumes:
                direct_vol = muscle_volumes[volume_key]
            elif group_key and group_key in group_volumes:
                direct_vol = group_volumes[group_key]
            if direct_vol == 0:
                score -= 15
                flaws.append(f"Priorytetowa partia '{polish_name}' (wynik {priority_score}/10) nie ma żadnej pracy bezpośredniej w planie.")
                codes.append("A1-PRIORITY_ZERO_VOLUME")
            elif direct_vol <= 2:
                score -= 8
                flaws.append(f"Priorytetowa partia '{polish_name}' (wynik {priority_score}/10) ma tylko {direct_vol} serię/serie bezpośrednie w tygodniu — symboliczny bodziec.")
                codes.append("A1-PRIORITY_MINIMAL_VOLUME")

    score = max(0, score)
    missing_key = ", ".join(sorted(missing)) or "brak"
    if not_feasible_patterns:
        missing_key += f" (niewykonalne na dostępnym sprzęcie: {', '.join(not_feasible_patterns)})"
    justification = (
        f"Obejrzał {total} ćwiczeń ({compound} złożonych, {isolation} izolacyjnych). "
        f"Wzorce ruchu obecne: {', '.join(sorted(patterns)) or 'brak'}. "
        f"Brakujące kluczowe: {missing_key}."
    )
    return AreaResult(
        area="A1",
        name=_AREA_NAMES["A1"],
        score=score,
        justification=justification,
        reason_codes=codes,
        confidence=confidence,
        flaws=flaws,
    )


def _evaluate_a2(plan: dict[str, Any], ctx: EvaluationContext) -> AreaResult:
    """A2: Objętość i częstotliwość (waga 15 %)."""
    score = 100
    flaws: list[str] = []
    codes: list[str] = []
    confidence = ConfidenceLevel.HIGH

    volumes = _volume_per_muscle(plan)
    sessions_per_muscle = _sessions_per_muscle(plan)
    training_days = len(set(item["day"] for item in _plan_exercises(plan)))

    # Częstotliwość per partia — kontekstowo do poziomu i celu.
    for muscle, days in sessions_per_muscle.items():
        n = len(days)
        if n >= 5 and training_days <= 4:
            score -= 10
            flaws.append(f"Partia '{muscle}' trenowana {n} razy w tygodniu przy {training_days} dniach treningowych.")
            codes.append("A2-EXTREME_FREQUENCY")
            break

    # Objętość per partia — rozumne przedziały, nie sztywne reguły.
    if volumes:
        max_vol = max(volumes.values())
        min_vol = min(volumes.values())
        if max_vol > 24:
            score -= 15
            flaws.append(f"Maksymalna objętość {max_vol} serii na jedną partię w tygodniu — ryzyko przetrenowania.")
            codes.append("A2-EXCESSIVE_VOLUME")
        if min_vol == 0 and len(volumes) > 1:
            score -= 10
            flaws.append("Niektóre partie mięśniowe nie mają żadnych serii bezpośrednich w tygodniu.")
            codes.append("A2-ZERO_VOLUME_MUSCLE")

    # Objętość na poziomie grup nadrzędnych (np. "barki" = side_delts + front_delts + rear_delts).
    # Zapobiega sytuacji, w której każda podgrupa mieści się w suficie, ale suma
    # dla całej grupy drastycznie go przekracza (np. barki 23 serie).
    group_volumes_check = _volume_per_summary_group(plan)
    if group_volumes_check:
        max_group_vol = max(group_volumes_check.values())
        min_group_vol = min(v for v in group_volumes_check.values() if v > 0) if any(v > 0 for v in group_volumes_check.values()) else 0
        if max_group_vol > 22:
            score -= 12
            flaws.append(f"Maksymalna objętość {max_group_vol} serii na grupę '{max(group_volumes_check, key=group_volumes_check.get)}' w tygodniu — ryzyko przeciążenia grupy nadrzędnej.")
            codes.append("A2-EXCESSIVE_GROUP_VOLUME")
        # Partie z zerową objętością mimo że są fundamentalne (nogi, plecy, core).
        zero_groups = [g for g in ("nogi", "plecy", "core") if group_volumes_check.get(g, 0) == 0]
        if zero_groups and training_days > 1:
            score -= min(15, len(zero_groups) * 5)
            flaws.append(f"Fundamentalne partie bez objętości bezpośredniej: {', '.join(zero_groups)}.")
            codes.append("A2-ZERO_GROUP_VOLUME")

    # Objętość niewystarczająca do zrealizowania deklarowanego celu.
    # Kontekstowa: cel, poziom, częstotliwość, liczba sesji, rzeczywista objętość.
    # Nie dotyczy początkujących (mała objętość może być bodźcem) ani programów
    # o niskiej częstotliwości (utrzymanie) ani strukturalnych splitów/specjalizacji.
    goal_cat = _goal_category(ctx.goal)
    is_beginner = ctx.strength_level in {"początkujący", "beginner"}
    if (
        goal_cat == "hypertrophy"
        and not is_beginner
        and training_days >= 3
        and volumes
        and not _is_structured_split(plan)
        and not _consistent_muscle_focus(plan)
    ):
        group_volumes: dict[str, int] = {}
        for key, vol in volumes.items():
            for group, keys in _MAJOR_MUSCLE_GROUPS.items():
                if key in keys:
                    group_volumes[group] = group_volumes.get(group, 0) + vol
                    break
        # Punkt odniesienia (nie sztywny próg): minimalna efektywna objętość
        # tygodniowa na kluczowe partie napędzające hipertrofię.
        if ctx.strength_level in {"średniozaawansowany", "intermediate"}:
            ref_min = 6
        else:
            ref_min = 8  # advanced / elite / nieznany
        low_groups = [
            g for g in ("nogi", "plecy", "klatka")
            if 0 < group_volumes.get(g, 0) < ref_min
        ]
        # Kara proporcjonalna do skali problemu: baza −15 oraz dodatkowe −5
        # za każdą kluczową partię o bardzo niskiej objętości (≤ połowa punktu
        # odniesienia), maksymalnie −30 w obrębie A2.
        penalty = 15
        severely_low = [
            g for g in low_groups
            if group_volumes.get(g, 0) > 0 and group_volumes.get(g, 0) <= ref_min // 2
        ]
        penalty += min(15, len(severely_low) * 5)
        if low_groups:
            score -= min(30, penalty)
            flaws.append(
                f"Niska bezpośrednia objętość tygodniowa ({', '.join(low_groups)}) "
                f"dla celu hipertrofii na poziomie {ctx.strength_level} — może być niewystarczająca do bodźca."
            )
            codes.append("A2-INSUFFICIENT_VOLUME")
            confidence = ConfidenceLevel.MEDIUM

    # Rozkład przez tydzień — ekstremalna koncentracja w jeden dzień.
    day_volumes: dict[str, int] = {}
    for item in _plan_exercises(plan):
        sets_val = int(item["exercise"].get("sets") or 0)
        day_volumes[item["day"]] = day_volumes.get(item["day"], 0) + sets_val
    if day_volumes:
        max_day = max(day_volumes.values())
        total = sum(day_volumes.values())
        if total > 0 and max_day > total * 0.6:
            score -= 10
            flaws.append(f"Ponad 60% objętości tygodniowej skoncentrowane w jednym dniu ({max_day} z {total} serii).")
            codes.append("A2-UNEVEN_DISTRIBUTION")

    # Całkowita objętość sesji (liczba serii w jednym dniu) — nie tylko per partia.
    # Duża sesja zaawansowanego zawodnika może być uzasadniona; ta sama liczba
    # serii w sesji początkującego to przeciążenie. Ocena kontekstowa, nie sztywny próg.
    session_sets: dict[str, int] = {}
    for item in _plan_exercises(plan):
        sets_val = int(item["exercise"].get("sets") or 0)
        session_sets[item["day"]] = session_sets.get(item["day"], 0) + sets_val
    is_beginner = ctx.strength_level in {"początkujący", "beginner"}
    if is_beginner:
        session_sets_cap = 20
    elif ctx.strength_level in {"advanced", "elite"}:
        session_sets_cap = 40
    else:
        session_sets_cap = 30
    for day_name, total_sets in session_sets.items():
        if total_sets > session_sets_cap:
            excess = total_sets - session_sets_cap
            # Kara skaluje się z nadmiarem i poziomem (początkujący — wyżej).
            base_penalty = 4 if is_beginner else 2
            penalty = min(15, excess * base_penalty)
            score -= penalty
            flaws.append(
                f"Sesja {day_name}: {total_sets} serii w jednej sesji przy progu {session_sets_cap} "
                f"dla poziomu {ctx.strength_level} — ryzyko przeciążenia sesji."
            )
            codes.append("A2-EXCESSIVE_SESSION_VOLUME")
            break

    # Nadmierna liczba ćwiczeń na sesję — kontekstowo do poziomu, objętości
    # tygodniowej i częstotliwości. Nie traktuj samej liczby ćwiczeń
    # jako dowodu złej jakości.
    day_ex_counts: dict[str, int] = {}
    for item in _plan_exercises(plan):
        day_ex_counts[item["day"]] = day_ex_counts.get(item["day"], 0) + 1
    total_weekly_volume = sum(int(item["exercise"].get("sets") or 0)
                              for item in _plan_exercises(plan))
    is_beginner = ctx.strength_level in {"początkujący", "beginner"}
    # Próg zależy od poziomu: początkujący mają krótsze sesje, advanced mogą
    # mieć więcej ćwiczeń przy tej samej objętości tygodniowej.
    if is_beginner:
        ex_session_threshold = 6
    elif ctx.strength_level in {"advanced", "elite"}:
        ex_session_threshold = 10
    else:
        ex_session_threshold = 8
    for day_name, count in day_ex_counts.items():
        if count > ex_session_threshold:
            excess = count - ex_session_threshold
            # Kara skaluje się z nadmiarem i poziomem.
            base_penalty = 5 if is_beginner else 3
            penalty = min(15, excess * base_penalty)
            # Jeśli całkowita objętość tygodniowa jest niska, więcej ćwiczeń
            # na sesję nie jest problemem — zmniejsz karę.
            if total_weekly_volume <= 24:
                penalty = max(0, penalty - 5)
            score -= penalty
            flaws.append(
                f"Sesja {day_name}: {count} ćwiczeń przy progu {ex_session_threshold} "
                f"dla poziomu {ctx.strength_level}."
            )
            codes.append("A2-TOO_MANY_EXERCISES")
            break

    score = max(0, score)
    justification = (
        f"{training_days} dni treningowych w tygodniu. "
        f"Objętość per partia: {dict(sorted(volumes.items())) if volumes else 'brak danych'}. "
        f"Maksymalna objętość w jednym dniu: {max(day_volumes.values()) if day_volumes else 0} serii."
    )
    return AreaResult(
        area="A2",
        name=_AREA_NAMES["A2"],
        score=score,
        justification=justification,
        reason_codes=codes,
        confidence=confidence,
        flaws=flaws,
    )


def _evaluate_a3(plan: dict[str, Any], ctx: EvaluationContext) -> AreaResult:
    """A3: Intensywność, serie, powtórzenia i RIR (waga 15 %)."""
    score = 100
    flaws: list[str] = []
    codes: list[str] = []
    confidence = ConfidenceLevel.MEDIUM

    goal_cat = _goal_category(ctx.goal)
    is_beginner = ctx.strength_level in {"początkujący", "beginner"}

    total_exercises = 0
    exercises_without_prescription = 0
    exercises_without_rest = 0
    extreme_sets = 0
    explosive_high_reps = 0

    for item in _plan_exercises(plan):
        ex = item["exercise"]
        total_exercises += 1
        sets_val = int(ex.get("sets") or 0)
        reps_str = str(ex.get("reps") or "")
        effort = ex.get("effort")

        # Serie — rozsądna liczba, kontekstowo do poziomu i typu ćwiczenia.
        # Nie stosuj identycznej kary do advanced i początkującego.
        if sets_val > _MAX_SETS_PER_EXERCISE:
            extreme_sets += 1
            eo = _exercise_obj(ex)
            is_compound = eo is not None and eo.type == "compound"
            if is_beginner:
                # Początkujący: wyższa kara, zwłaszcza dla izolacji.
                penalty = 10 if not is_compound else 6
            elif ctx.strength_level in {"advanced", "elite"}:
                # Advanced: niższa kara dla ćwiczeń złożonych (siła).
                penalty = 4 if is_compound else 6
            else:
                penalty = 6 if is_compound else 8
            score -= penalty
            flaws.append(f"{ex.get('name', '?')}: {sets_val} serii — liczba serii powyżej rozsądnego zakresu dla jednego ćwiczenia.")
            codes.append("A3-EXCESSIVE_SETS")

        # Preskrypcja intensywności — interpretujemy pola faktycznie zwracane
        # przez generator: target_rir i target_rpe (każde ćwiczenie) oraz
        # effort (ćwiczenia pomocnicze/submaksymalne). Brak danych ≠ poprawność.
        has_prescription = bool(ex.get("target_rir") or ex.get("target_rpe") or ex.get("effort"))
        if not has_prescription:
            exercises_without_prescription += 1

        if not ex.get("rest_seconds"):
            exercises_without_rest += 1

        # Zakres powtórzeń — kontekstowo, nie sztywnie. Ćwiczenia izometryczne
        # (tempo "izometria" lub czas trwania w sekundach) nie mają zakresu
        # powtórzeń w klasycznym sensie — nie karzemy ich za "wysokie reps"
        # (np. plank 45-60 s to norma, nie odchylenie).
        isometric = _is_isometric(ex)
        if reps_str and not isometric:
            nums = _reps_numbers(reps_str)
            if nums:
                max_reps = max(nums)
                if max_reps > 25:
                    score -= 5
                    flaws.append(f"{ex.get('name', '?')}: zakres powtórzeń {reps_str} — powyżej typowego zakresu treningowego.")
                    codes.append("A3-EXTREME_REPS")

        # Praca eksplozywna w wysokich zakresach powtórzeń obniża jakość mocy;
        # niskie range reps przy eksplozywności są poprawne (nie są błędem).
        if _is_explosive(ex):
            nums = _reps_numbers(reps_str)
            if nums and max(nums) > 12:
                explosive_high_reps += 1

    if total_exercises > 0:
        if exercises_without_prescription == total_exercises:
            score -= 10
            flaws.append("Brak wyznaczonego RIR/RPE/wysiłku dla żadnego ćwiczenia — nie wiadomo, jak blisko upadku wykonywać serie.")
            codes.append("A3-MISSING_RISR_ALL")
        elif exercises_without_prescription > total_exercises // 2:
            score -= 5
            flaws.append(f"Brak RIR/RPE/wysiłku dla {exercises_without_prescription}/{total_exercises} ćwiczeń.")
            codes.append("A3-MISSING_RISR_PARTIAL")

    if explosive_high_reps:
        score -= min(10, explosive_high_reps * 5)
        flaws.append(f"{explosive_high_reps} ćwiczeń eksplozywnych w wysokich zakresach powtórzeń — praca mocy wymaga niskiej liczby powtórzeń.")
        codes.append("A3-EXPLOSIVE_HIGH_REPS")

    score = max(0, score)
    justification = (
        f"{total_exercises} ćwiczeń w planie. "
        f"{exercises_without_prescription} bez wyznaczonego RIR/RPE/wysiłku. "
        f"{extreme_sets} ćwiczeń z liczbą serii powyżej {_MAX_SETS_PER_EXERCISE}."
    )
    return AreaResult(
        area="A3",
        name=_AREA_NAMES["A3"],
        score=score,
        justification=justification,
        reason_codes=codes,
        confidence=confidence,
        flaws=flaws,
    )


def _evaluate_a4(plan: dict[str, Any], ctx: EvaluationContext) -> AreaResult:
    """A4: Regeneracja i zarządzanie zmęczeniem (waga 15 %)."""
    score = 100
    flaws: list[str] = []
    codes: list[str] = []
    confidence = ConfidenceLevel.MEDIUM

    training_days = sorted(set(item["day"] for item in _plan_exercises(plan)))
    consecutive = _consecutive_same_muscle_days(plan)

    if consecutive:
        score -= min(15, len(consecutive) * 5)
        flaws.append(f"Trening tej samej partii w dniach na siebie następujących: {', '.join(consecutive[:4])}.")
        codes.append("A4-CONSECUTIVE_SAME_MUSCLE")

    all_weekdays = {"Poniedziałek", "Wtorek", "Środa", "Czwartek", "Piątek", "Sobota", "Niedziela"}
    rest_days = all_weekdays - set(training_days)
    if not rest_days:
        score -= 10
        flaws.append("Brak żadnego dnia wolnego od treningu w tygodniu.")
        codes.append("A4-NO_REST_DAYS")

    sport_days = set()
    if ctx.sport_load and isinstance(ctx.sport_load, dict):
        sport_days = set(ctx.sport_load.get("days", [])) if isinstance(ctx.sport_load.get("days"), list) else set()
    sport_overlap = sport_days & set(training_days)
    if sport_overlap and ctx.recovery_score is not None and ctx.recovery_score <= 4:
        # Znalezienie informacyjne — nie obniżamy jakości struktury planu za
        # przejściowy stan regeneracji użytkownika (to należy do decyzji
        # adaptacji, nie oceny konstrukcji planu).
        flaws.append("Dni sportowe nakładają się na treningi przy niskim wyniku regeneracji — brak widocznej redukcji obciążenia.")
        codes.append("A4-SPORT_LOAD_WITH_LOW_RECOVERY")
    elif sport_overlap and ctx.recovery_score is None:
        flaws.append("Dni sportowe nakładają się na treningi, a wynik regeneracji jest nieznany — brak widocznej redukcji obciążenia.")
        codes.append("A4-SPORT_LOAD_UNKNOWN_RECOVERY")
        confidence = ConfidenceLevel.MEDIUM

    if ctx.recovery_score is not None and ctx.recovery_score <= 3:
        flaws.append(f"Niski wynik regeneracji ({ctx.recovery_score}/10) — plan nie zawiera widocznej redukcji objętości/intensywności.")
        codes.append("A4-LOW_RECOVERY_NO_ADJUSTMENT")

    score = max(0, score)
    justification = (
        f"{len(training_days)} dni treningowych, {len(rest_days)} dni wolnych. "
        f"Dni z treningiem tej samej partii po sobie: {', '.join(consecutive) or 'brak'}. "
        f"Wynik regeneracji: {ctx.recovery_score if ctx.recovery_score is not None else 'nieznany'}."
    )
    return AreaResult(
        area="A4",
        name=_AREA_NAMES["A4"],
        score=score,
        justification=justification,
        reason_codes=codes,
        confidence=confidence,
        flaws=flaws,
    )


def _evaluate_a5(plan: dict[str, Any], ctx: EvaluationContext) -> AreaResult:
    """A5: Progresja i długoterminowa skuteczność (waga 15 %)."""
    score = 100
    flaws: list[str] = []
    codes: list[str] = []
    confidence = ConfidenceLevel.MEDIUM

    exercises_with_progression = 0
    total_exercises = 0
    static_plan = True

    for item in _plan_exercises(plan):
        ex = item["exercise"]
        total_exercises += 1
        if ex.get("how_to") or ex.get("progression_rule") or ex.get("effort"):
            exercises_with_progression += 1

    signatures: set[str] = set()
    for item in _plan_exercises(plan):
        ex = item["exercise"]
        sig = f"{ex.get('name')}|{ex.get('sets')}|{ex.get('reps')}|{ex.get('weight_kg')}"
        signatures.add(sig)
    if len(signatures) == 1 and total_exercises > 1:
        static_plan = True
    elif len(signatures) > 1:
        static_plan = False

    # Progresja jest pojęciem wielotygodniowym. Dla pojedynczego planu
    # tygodniowego brak wskazówek progresji nie powinien być ciężko karany —
    # wpływa głównie na confidence, a nie na wynik.
    has_history = bool(ctx.previous_weeks)
    if not has_history:
        # Pojedynczy plan: mała kara za brak wskazówek progresji.
        if total_exercises > 0 and exercises_with_progression == 0:
            score -= 5
            flaws.append("Brak wskazówek progresji w pojedynczym planie tygodniowym — ocena basada wyłącznie na strukturze.")
            codes.append("A5-NO_PROGRESSION_HINTS")
        elif total_exercises > 0 and exercises_with_progression < total_exercises // 2:
            score -= 3
            flaws.append(f"Wskazówki progresji tylko dla {exercises_with_progression}/{total_exercises} ćwiczeń (pojedynczy plan).")
            codes.append("A5-PARTIAL_PROGRESSION")
    else:
        # Wielotygodniowy program: oceniaj progresję na podstawie historii.
        if static_plan and total_exercises > 1:
            goal_cat = _goal_category(ctx.goal)
            if goal_cat not in {"reduction", "other"} and ctx.goal and "utrzymanie" not in str(ctx.goal).casefold():
                score -= 10
                flaws.append("Plan jest statyczny (te same serie/reps we wszystkich dniach) bez wyraźnego celu utrzymania.")
                codes.append("A5-STATIC_PLAN")

        if total_exercises > 0 and exercises_with_progression == 0:
            score -= 15
            flaws.append("Brak jakichkolwiek wskazówek progresji (how_to, progression_rule, effort) dla ćwiczeń.")
            codes.append("A5-NO_PROGRESSION_HINTS")
        elif total_exercises > 0 and exercises_with_progression < total_exercises // 2:
            score -= 7
            flaws.append(f"Wskazówki progresji tylko dla {exercises_with_progression}/{total_exercises} ćwiczeń.")
            codes.append("A5-PARTIAL_PROGRESSION")

    score = max(0, score)
    justification = (
        f"{total_exercises} ćwiczeń, {exercises_with_progression} z wskazówkami progresji. "
        f"Plan statyczny: {'tak' if static_plan else 'nie'}. "
        f"Unikalnych sygnatur ćwiczeń: {len(signatures)}. "
        f"Historia adaptacji: {'tak' if has_history else 'nie'}."
    )
    return AreaResult(
        area="A5",
        name=_AREA_NAMES["A5"],
        score=score,
        justification=justification,
        reason_codes=codes,
        confidence=confidence,
        flaws=flaws,
    )


def _evaluate_a6(plan: dict[str, Any], ctx: EvaluationContext) -> tuple[AreaResult, SafetyAssessment]:
    """A6: Bezpieczeństwo i przeciwwskazania (waga 10 %). Zwraca (AreaResult, SafetyAssessment)."""
    score = 100
    flaws: list[str] = []
    codes: list[str] = []
    confidence = ConfidenceLevel.HIGH

    threats: list[ConfirmedThreat] = []
    risks: list[PotentialRisk] = []
    notes: list[SafetyNote] = []

    avoid_norm = {a.strip().casefold() for a in ctx.avoid_exercises if a.strip()}
    equipment = _equipment_canonical(ctx)
    contraindications = ctx.contraindications or set()

    for item in _plan_exercises(plan):
        ex = item["exercise"]
        ex_name = str(ex.get("name", ""))
        eo = _exercise_obj(ex)
        day = item["day"]

        if eo is None:
            notes.append(SafetyNote(code="A6-UNKNOWN_EXERCISE", description=f"Nieznane ćwiczenie w katalogu: {ex_name} (dzień {day})."))
            continue

        # 1. Przeciwwskazania — tylko gdy są one jasne i potwierdzone.
        ex_contra = set(getattr(eo, "contraindications", []) or [])
        confirmed_contra = ex_contra & contraindications
        if confirmed_contra:
            threats.append(ConfirmedThreat(
                code="A6-CONTRAINDICATION",
                description=f"Ćwiczenie '{ex_name}' zablokowane przez znaną przeciwwskazaniem: {', '.join(sorted(confirmed_contra))} (dzień {day}).",
                exercise=ex_name,
                day=day,
            ))
            score -= 25
            codes.append("A6-CONTRAINDICATION")
            continue

        # 2. Wykluczone ćwiczenia użytkownika.
        if ex_name.strip().casefold() in avoid_norm:
            threats.append(ConfirmedThreat(
                code="A6-AVOIDED_EXERCISE",
                description=f"Ćwiczenie '{ex_name}' znajduje się na liście wykluczonych przez użytkownika (dzień {day}).",
                exercise=ex_name,
                day=day,
            ))
            score -= 25
            codes.append("A6-AVOIDED_EXERCISE")
            continue

        # 3. Sprzęt — tylko gdy sprzęt jest znany i ćwiczenie go wymaga bez zamiennika.
        eo_equipment = set(getattr(eo, "equipment", []) or [])
        if eo_equipment and not eo_equipment <= {"bodyweight"}:
            if ctx.equipment_known:
                missing = eo_equipment - equipment
                if missing:
                    has_substitute = False
                    for other_item in _plan_exercises(plan):
                        other_eo = _exercise_obj(other_item["exercise"])
                        if other_eo is None:
                            continue
                        if other_eo.primary_muscles and eo.primary_muscles and other_eo.primary_muscles[0] == eo.primary_muscles[0]:
                            other_eq = set(getattr(other_eo, "equipment", []) or [])
                            if other_eq <= equipment:
                                has_substitute = True
                                break
                    if not has_substitute:
                        threats.append(ConfirmedThreat(
                            code="A6-UNAVAILABLE_EQUIPMENT",
                            description=f"Ćwiczenie '{ex_name}' wymaga niedostępnego sprzętu: {', '.join(sorted(missing))} bez bezpiecznego zamiennika (dzień {day}).",
                            exercise=ex_name,
                            day=day,
                        ))
                        score -= 20
                        codes.append("A6-UNAVAILABLE_EQUIPMENT")
                        continue
                    else:
                        notes.append(SafetyNote(
                            code="A6-EQUIPMENT_SUBSTITUTE",
                            description=f"Ćwiczenie '{ex_name}' wymaga sprzętu niedostępnego, ale plan zawiera zamiennik dla tej samej partii.",
                        ))
            else:
                # Sprzęt nieznany — nie można stwierdzić braku, tylko odnotować.
                notes.append(SafetyNote(
                    code="A6-EQUIPMENT_UNKNOWN",
                    description=f"Nieznana dostępność sprzętu — nie można zweryfikować wykonalności '{ex_name}' (dzień {day}).",
                ))

        # 4. Ćwiczenia zaawansowane — kontekstowo, nie automatyczny błąd.
        is_beginner = ctx.strength_level in {"początkujący", "beginner"}
        if eo.level in {"advanced", "intermediate"} and is_beginner:
            risks.append(PotentialRisk(
                code="A6-ADVANCED_FOR_BEGINNER",
                description=f"Ćwiczenie poziomu {eo.level} '{ex_name}' dla profilu początkującego (dzień {day}) — wymaga oceny podstawy.",
                exercise=ex_name,
                day=day,
            ))
            score -= 10
            codes.append("A6-ADVANCED_FOR_BEGINNER")

        # 5. Ćwiczenia na liście wykluczonych (name match częściowy).
        for avoid in avoid_norm:
            if avoid and avoid in ex_name.strip().casefold():
                threats.append(ConfirmedThreat(
                    code="A6-AVOIDED_EXERCISE_PARTIAL",
                    description=f"Ćwiczenie '{ex_name}' pasuje do wykluczonego '{avoid}' (dzień {day}).",
                    exercise=ex_name,
                    day=day,
                ))
                score -= 25
                codes.append("A6-AVOIDED_EXERCISE_PARTIAL")
                break

    if threats:
        safety_level = SafetyLevel.CONFIRMED_THREAT
    elif risks:
        safety_level = SafetyLevel.POTENTIAL_RISK
    elif notes:
        safety_level = SafetyLevel.NOTE
    else:
        safety_level = SafetyLevel.NONE

    if threats:
        justification = f"Wykryto {len(threats)} potwierdzone zagrożenia bezpieczeństwa."
    elif risks:
        justification = f"Wykryto {len(risks)} potencjalne ryzyka bezpieczeństwa."
    elif notes:
        justification = f"Wykryto {len(notes)} uwagi bezpieczeństwa."
    else:
        justification = "Brak wykrytych zagrożeń bezpieczeństwa na podstawie dostępnych danych."

    safety = SafetyAssessment(
        level=safety_level,
        confirmed_threats=threats,
        potential_risks=risks,
        notes=notes,
        justification=justification,
    )

    score = max(0, score)
    return AreaResult(
        area="A6",
        name=_AREA_NAMES["A6"],
        score=score,
        justification=justification,
        reason_codes=codes,
        confidence=confidence,
        flaws=[t.description for t in threats] + [r.description for r in risks],
    ), safety


def _evaluate_a7(plan: dict[str, Any], ctx: EvaluationContext) -> AreaResult:
    """A7: Spójność, praktyczność i jakość całego planu (waga 10 %)."""
    score = 100
    flaws: list[str] = []
    codes: list[str] = []
    confidence = ConfidenceLevel.HIGH

    training_days = set(item["day"] for item in _plan_exercises(plan))
    declared_days = ctx.frequency or len(training_days)

    if declared_days and len(training_days) != declared_days:
        score -= 10
        flaws.append(f"Plan ma {len(training_days)} dni treningowych, a użytkownik zadeklarował {declared_days}.")
        codes.append("A7-FREQUENCY_MISMATCH")

    session_cap = ctx.session_duration_min
    if session_cap:
        for day in plan.get("days", []) or []:
            mins = int((day.get("workout", {}) or {}).get("estimated_minutes", 0))
            if mins > session_cap:
                score -= 10
                flaws.append(f"Sesja {day.get('day')} ({mins} min) przekracza zadeklarowany limit czasu ({session_cap} min).")
                codes.append("A7-SESSION_TOO_LONG")
                break

    total_exercises = 0
    exercises_with_instructions = 0
    for item in _plan_exercises(plan):
        ex = item["exercise"]
        total_exercises += 1
        if ex.get("how_to") or ex.get("tempo"):
            exercises_with_instructions += 1

    if total_exercises > 0 and exercises_with_instructions == 0:
        score -= 10
        flaws.append("Brak instrukcji wykonania (how_to / tempo) dla żadnego ćwiczenia.")
        codes.append("A7-NO_INSTRUCTIONS")

    goal_cat = _goal_category(ctx.goal)
    if goal_cat == "strength":
        compound, isolation = _compound_isolation_counts(plan)
        if compound == 0 and isolation > 0:
            score -= 10
            flaws.append("Cel siła, ale plan zawiera wyłącznie ćwiczenia izolacyjne.")
            codes.append("A7-STRENGTH_WITHOUT_COMPOUND")

    score = max(0, score)
    justification = (
        f"{len(training_days)} dni treningowych (zadeklarowano: {declared_days}). "
        f"{exercises_with_instructions}/{total_exercises} ćwiczeń z instrukcjami wykonania."
    )
    return AreaResult(
        area="A7",
        name=_AREA_NAMES["A7"],
        score=score,
        justification=justification,
        reason_codes=codes,
        confidence=confidence,
        flaws=flaws,
    )


# ---------------------------------------------------------------------------
# Scoring i agregacja
# ---------------------------------------------------------------------------


def _band_for_score(score: int | None) -> str | None:
    if score is None:
        return None
    if score >= 90:
        return "A"
    if score >= 75:
        return "B"
    if score >= 60:
        return "C"
    if score >= 40:
        return "D"
    return "F"


def _compute_quality_score(
    area_results: dict[str, AreaResult],
    safety_level: SafetyLevel,
    has_exercises: bool,
    key_data_missing: bool,
) -> tuple[int | None, str | None, list[str]]:
    """Oblicz quality_score z renormalizacją wag dostępnych obszarów."""
    missing_areas: list[str] = []
    total_weight = 0
    weighted_sum = 0.0

    for area_code, weight in _AREA_WEIGHTS.items():
        result = area_results.get(area_code)
        if result is None or result.score is None:
            missing_areas.append(area_code)
            continue
        total_weight += weight
        weighted_sum += result.score * weight

    # Brak kluczowych danych wejściowych → nie można wiarygodnie ocenić.
    if key_data_missing:
        return None, None, missing_areas

    if total_weight < _MIN_SCORABLE_WEIGHT:
        return None, None, missing_areas

    score = round(weighted_sum / total_weight)
    score = max(0, min(100, score))

    # Jawnie pusty plan (brak ćwiczeń mimo danych wejściowych) → band F.
    if not has_exercises:
        score = min(score, 15)

    # Poważny brak równowagi w programie nie może być skompensowany
    # wysokimi ocenami innych obszarów.
    has_serious_deficiency = any(
        "A1-SERIOUS_DEFICIENCY" in (r.reason_codes or [])
        for r in area_results.values()
    )
    if has_serious_deficiency:
        score = min(score, 55)  # maksymalnie granica C/D

    # Poważna deficyt w jednym obszarze nie może być skompensowana
    # wysokimi ocenami innych obszarów (serious deficiency cap).
    min_area_score = min(
        (r.score for r in area_results.values() if r.score is not None),
        default=100,
    )
    if min_area_score < 40:
        score = min(score, 60)  # maksymalnie band C
    elif min_area_score < 60:
        score = min(score, 75)  # maksymalnie band B

    # CONFIRMED_THREAT capuje wynik do 39 (pasmo F).
    if safety_level == SafetyLevel.CONFIRMED_THREAT:
        score = min(score, 39)

    band = _band_for_score(score)
    return score, band, missing_areas


def _compute_confidence(
    ctx: EvaluationContext,
    missing_areas: list[str],
    safety_level: SafetyLevel,
    has_exercises: bool,
) -> ConfidenceLevel:
    """Poziom pewności — nie wpływa na wartość quality_score, tylko na interpretację."""
    key_missing = []
    if not ctx.profile:
        key_missing.append("profile")
    if ctx.goal is None:
        key_missing.append("goal")
    if not ctx.equipment_known:
        key_missing.append("equipment")

    if key_missing:
        return ConfidenceLevel.LOW
    if missing_areas or safety_level in {SafetyLevel.POTENTIAL_RISK, SafetyLevel.NOTE}:
        return ConfidenceLevel.MEDIUM
    return ConfidenceLevel.HIGH


# ---------------------------------------------------------------------------
# Główna funkcja oceny
# ---------------------------------------------------------------------------


def evaluate_plan(plan: dict[str, Any], ctx: EvaluationContext) -> QualityReport:
    """Oceń jakość planu treningowego niezależnie od generatora.

    Zwraca QualityReport z rozdzielonymi wynikami:
      - quality_score / quality_band (jakość treningowa)
      - safety_assessment (bezpieczeństwo, osobno)
      - contract_issues (zgodność techniczna z generatorem)
      - confidence (wiarygodność oceny, nie jakość treningu)
    """
    plan_id = str(plan.get("plan_id") or plan.get("id") or "unknown")
    generator_variant = (plan.get("_planner") or {}).get("version") if isinstance(plan.get("_planner"), dict) else None
    if generator_variant is None:
        generator_variant = plan.get("generator_variant")

    evaluated_at = datetime.now(timezone.utc).isoformat() + "Z"

    import hashlib
    import json

    fingerprint_input = {
        "plan": {
            "weekly_goal": plan.get("weekly_goal"),
            "days_count": len(plan.get("days", []) or []),
            "days": [
                {
                    "day": d.get("day"),
                    "focus": (d.get("workout") or {}).get("focus"),
                    "exercises": [
                        {
                            "exercise_id": e.get("exercise_id") or e.get("name"),
                            "sets": e.get("sets"),
                            "reps": e.get("reps"),
                        }
                        for e in (d.get("workout") or {}).get("exercises", []) or []
                    ],
                }
                for d in plan.get("days", []) or []
            ],
        },
        "context": {
            "goal": ctx.goal,
            "frequency": ctx.frequency,
            "equipment": sorted(ctx.equipment),
            "strength_level": ctx.strength_level,
            "contraindications": sorted(ctx.contraindications),
            "recovery_score": ctx.recovery_score,
        },
    }
    fingerprint = hashlib.sha256(
        json.dumps(fingerprint_input, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()[:16]

    has_exercises = _has_any_exercises(plan)

    # Wyceniaj każdy obszar.
    area_results: dict[str, AreaResult] = {}
    area_results["A1"] = _evaluate_a1(plan, ctx)
    area_results["A2"] = _evaluate_a2(plan, ctx)
    area_results["A3"] = _evaluate_a3(plan, ctx)
    area_results["A4"] = _evaluate_a4(plan, ctx)
    area_results["A5"] = _evaluate_a5(plan, ctx)
    area_results["A6"], safety_assessment = _evaluate_a6(plan, ctx)
    area_results["A7"] = _evaluate_a7(plan, ctx)

    # Zbierz soft findings.
    soft_findings: list[SoftFinding] = []
    for area_code, result in area_results.items():
        for i, flaw in enumerate(result.flaws):
            soft_findings.append(
                SoftFinding(
                    code=f"{result.reason_codes[i]}" if i < len(result.reason_codes) else f"{area_code}-FLAW",
                    area=area_code,
                    description=flaw,
                    suggestion="Zobacz uzasadnienie oceny dla szczegółów.",
                    points_deducted=0,
                )
            )

    # Contract issues — zgodność z ograniczeniami generatora (osobna kategoria).
    contract_issues: list[ContractIssue] = []
    exercise_limit = 8 if ctx.strength_level in {"średniozaawansowany", "intermediate"} else 6
    for item in _plan_exercises(plan):
        ex = item["exercise"]
        day = item["day"]
        eo = _exercise_obj(ex)
        if eo is None:
            continue
        is_beginner = ctx.strength_level in {"początkujący", "beginner"}
        if eo.level == "advanced" and is_beginner:
            contract_issues.append(
                ContractIssue(
                    code="CONTRACT-LEVEL_EXCEEDED",
                    description=f"Ćwiczenie '{ex.get('name')}' poziomu advanced dla profilu początkującego (dzień {day}).",
                    exercise=str(ex.get("name")),
                    day=day,
                )
            )

    day_exercise_counts: dict[str, int] = {}
    for item in _plan_exercises(plan):
        day_exercise_counts[item["day"]] = day_exercise_counts.get(item["day"], 0) + 1
    for day_name, count in day_exercise_counts.items():
        if count > exercise_limit:
            contract_issues.append(
                ContractIssue(
                    code="CONTRACT-EXERCISE_LIMIT",
                    description=f"Sesja {day_name}: {count} ćwiczeń, limit {exercise_limit} dla poziomu {ctx.strength_level}.",
                    day=day_name,
                )
            )

    # Wynik ogólny.
    key_data_missing = (not ctx.profile) or (ctx.goal is None) or (not ctx.equipment_known)
    quality_score, quality_band, missing_areas = _compute_quality_score(
        area_results, safety_assessment.level, has_exercises, key_data_missing
    )

    # Confidence.
    confidence = _compute_confidence(ctx, missing_areas, safety_assessment.level, has_exercises)

    # Missing data.
    missing_data: list[str] = []
    if not ctx.profile:
        missing_data.append("profile")
    if ctx.goal is None:
        missing_data.append("goal")
    if not ctx.equipment_known:
        missing_data.append("equipment")
    missing_data.extend(missing_areas)

    # Data source.
    data_source = "plan_only"
    if ctx.execution_evidence:
        data_source = "plan_and_execution"

    # Summary.
    if quality_score is None:
        summary = f"Ocena częściowa — niewystarczające dane do wiarygodnego wyliczenia wyniku (brak: {', '.join(missing_data) or 'brak szczegółów'})."
    elif not has_exercises:
        summary = f"Plan nie zawiera żadnych ćwiczeń — nie można ocenić jakości treningowej (wynik {quality_score}, band {quality_band})."
    elif safety_assessment.level == SafetyLevel.CONFIRMED_THREAT:
        summary = f"Plan niezalecany do użycia — potwierdzone zagrożenie bezpieczeństwa (wynik ograniczony do {quality_score}, band {quality_band})."
    else:
        summary = f"Plan oceniony na {quality_score}/100 (band {quality_band}) — {safety_assessment.level.value} bezpieczeństwa."

    # Recommendations.
    recommendations: list[str] = []
    if not has_exercises:
        recommendations.append("Dodaj ćwiczenia do planu — obecnie plan jest pusty.")
    if safety_assessment.level == SafetyLevel.CONFIRMED_THREAT:
        recommendations.append("Usuń lub zastąp ćwiczenia z potwierdzonymi przeciwwskazaniami przed użyciem planu.")
    for finding in soft_findings:
        recommendations.append(f"[{finding.area}] {finding.suggestion}")
    if not recommendations:
        recommendations.append("Plan nie wymaga poprawek na podstawie dostępnych danych.")

    return QualityReport(
        plan_id=plan_id,
        generator_variant=generator_variant,
        evaluated_at=evaluated_at,
        input_fingerprint=fingerprint,
        quality_score=quality_score,
        quality_band=quality_band,
        area_scores=area_results,
        safety_assessment=safety_assessment,
        contract_issues=contract_issues,
        soft_findings=soft_findings,
        confidence=confidence,
        missing_data=missing_data,
        data_source=data_source,
        summary=summary,
        recommendations=recommendations,
    )
