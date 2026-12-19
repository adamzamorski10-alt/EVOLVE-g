"""Generator v2: szablony sesji oparte na wzorcach ruchu (splity).

Zastępuje model "jedna partia na dzień" szablonami opartymi na wzorcach ruchu,
tak aby główne grupy mięśniowe były trenowane około 2 razy w tygodniu.
Format wyjścia jest kompatybilny z build_deterministic_plan (struktura dni,
ćwiczeń, serie, powtórzenia) aby adaptacja, historia treningów i interfejs
działały bez zmian.
"""

from __future__ import annotations

import os
import re
import math
import time
from typing import Any

from app.exercises.data import (
    get_exercise,
    list_exercises,
    MUSCLE_TO_GROUP,
    SELECTION_RANK,
)
from app.exercises.loader import build_exercise_pool, KNOWN_GROUPS
from app.plan.progression_engine import get_rep_range_for_goal, EXPLOSIVE_EXERCISE_IDS, estimate_starting_weight, get_weight_step
from app.plan.weekly_planner import (
    build_weekly_volume_plan,
    remaining_for_session,
    remaining_weekly,
    total_remaining_for_session,
    record_sets,
)
from app.legacy_routes import (
    _MUSCLE_MAP,
    _day_type,
    _default_meal_catalog,
    calc_daily_macros,
)

# --- EVOLVE Training Intelligence Lab  -  pasywna instrumentacja generowania ---
# Hooki wywołują _event(), który jest no-op gdy kontekst diagnostyczny nie jest
# aktywny. Nie modyfikują logiki produkcyjnej ani nie rzucają wyjątków.
from app.diagnostics.capture import _event, timed_capture, record_slot_selection, record_day_skip, record_contraindication_block, record_constraint  # noqa: E402

PLAN_GENERATOR = os.environ.get("PLAN_GENERATOR", "v2").strip().lower()

# ---------------------------------------------------------------------------
# Dni treningowe z przerwami (rozkład w tygodniu; Niedziela może być dniem
# treningowym jeśli użytkownik ją d-clara w dostępności).
# ---------------------------------------------------------------------------
_SPLIT_DAYS: dict[int, list[str]] = {
    1: ["Poniedziałek"],
    2: ["Poniedziałek", "Czwartek"],
    3: ["Poniedziałek", "Środa", "Piątek"],
    4: ["Poniedziałek", "Wtorek", "Czwartek", "Piątek"],
    5: ["Poniedziałek", "Wtorek", "Środa", "Piątek", "Sobota"],
    6: ["Poniedziałek", "Wtorek", "Środa", "Czwartek", "Piątek", "Sobota"],
}

_WEEKDAY_ORDER = ["Poniedziałek", "Wtorek", "Środa", "Czwartek", "Piątek", "Sobota", "Niedziela"]

# ---------------------------------------------------------------------------
# Obciążenie partii ciała przez sport (jakościowe, bez mnożników objętości).
# Klucz: sport_focus (znormalizowany, lowercase). Wartość: mapowanie
# partii ciała -> poziom obciążenia ("low" | "moderate" | "high").
# Intensywność sesji sportowej modyfikuje poziom: demanding podnosi o jeden
# stopień (capped at high), light obniża o jeden stopień (floored at low).
# Brak mapowania dla danego sportu = brak obciążenia (neutralnie).
# ---------------------------------------------------------------------------
_SPORT_BODY_REGION_LOAD: dict[str, dict[str, str]] = {
    "koszykówka": {
        "nogi": "high",
        "barki": "moderate",
        "klatka": "low",
        "plecy": "low",
        "biceps": "low",
        "triceps": "low",
        "brzuch": "low",
    },
}


def _sport_region_load(
    sport_focus: str,
    intensity: str | None,
    region: str,
) -> str:
    """Zwraca jakościowy poziom obciążenia danej partii ciała przez sport.

    intensity: "light" | "moderate" | "demanding" | None (unknown).
    Zwraca "low" | "moderate" | "high". Nieznany sport/partia = "low".
    """
    base = _SPORT_BODY_REGION_LOAD.get(sport_focus, {}).get(region, "low")
    if intensity is None:
        return base
    order = {"low": 0, "moderate": 1, "high": 2}
    idx = order.get(base, 0)
    if intensity == "demanding":
        idx = min(idx + 1, 2)
    elif intensity == "light":
        idx = max(idx - 1, 0)
    # moderate nie zmienia bazowego poziomu
    return ["low", "moderate", "high"][idx]


def _day_has_high_lower_body_sport_load(
    day_name: str,
    sport_focus: str,
    sport_days: set[str],
    sport_intensities: dict[str, str],
) -> bool:
    """True gdy dzień ma sport z wysokim obciążeniem nóg."""
    if day_name not in sport_days:
        return False
    intensity = sport_intensities.get(day_name)
    return _sport_region_load(sport_focus, intensity, "nogi") == "high"


def _previous_weekday(day_name: str) -> str | None:
    """Zwraca poprzedni dzień tygodnia w kalendarzu (z owinięciem: poniedziałek - niedziela)."""
    try:
        idx = _WEEKDAY_ORDER.index(day_name)
    except ValueError:
        return None
    return _WEEKDAY_ORDER[idx - 1] if idx > 0 else _WEEKDAY_ORDER[-1]


def _cross_day_sport_fatigue_region(
    day_name: str,
    sport_focus: str,
    sport_days: set[str],
    sport_intensities: dict[str, str],
    sport_windows: dict[str, dict[str, str]] | None = None,
) -> str | None:
    """Zwraca część ciała zmęczoną przez sport z poprzedniego dnia kalendarzowego.

    Zwraca "nogi" gdy poprzedni dzień był dniem sportowym o intensywności "demanding"
    z wysokim obciążeniem nóg. W przeciwnym razie None (brak zmęczenia lub brak danych).
    Nieznana intensywność traktowana jako niezmęczająca (konserwatywnie).

    Świadomość przerwy czasowej: gdy dostępne są potwierdzone okna sportowe
    (sport_windows z godziną końcową), oblicza minimalną przerwę do następnego
    dnia (koniec sportu - północ, gdyż trening siłowy jest następnego dnia).
    Jeśli nawet minimalna przerwa jest wystarczająca (>= 8h, nocny odpoczynek),
    nie stosuje zmęczenia krzyżowego. Gdy nie można ustalić rzeczywistej przerwy,
    zachowuje konserwatywną regułę sąsiednich dni (zmęczenie stosowane).
    """
    prev = _previous_weekday(day_name)
    if prev is None or prev not in sport_days:
        return None
    intensity = sport_intensities.get(prev)
    if intensity != "demanding":
        return None
    if _sport_region_load(sport_focus, intensity, "nogi") == "high":
        # Time-gap awareness: jeśli znany jest potwierdzony koniec treningu sportowego,
        # sprawdź, czy nawet najkrótsza możliwa przerwa do treningu siłowego
        # następnego dnia jest wystarczająca.
        if sport_windows and prev in sport_windows:
            sport_win = sport_windows[prev]
            if isinstance(sport_win, dict):
                sport_end = sport_win.get("end")
                end_min = _parse_hhmm(sport_end)
                if end_min is not None:
                    min_gap_hours = (24 * 60 - end_min) / 60.0
                    if min_gap_hours >= _MIN_GAP_HOURS:
                        # Nawet najwcześniejszy możliwy trening siłowy następnego
                        # dnia daje wystarczający nocny odpoczynek  -  bez zmęczenia.
                        return None
        # Przerwa nieuznana lub zbyt krótka  -  reguła konserwatywna sąsiednich dni.
        return "nogi"
    return None


def _parse_hhmm(value: str | None) -> int | None:
    """Parsuje 'HH:MM' na minuty od północy, lub None gdy nieprawidłowe."""
    if not isinstance(value, str):
        return None
    try:
        parts = value.strip().split(":")
        if len(parts) != 2:
            return None
        h = int(parts[0])
        m = int(parts[1])
        if 0 <= h <= 23 and 0 <= m <= 59:
            return h * 60 + m
        return None
    except (ValueError, TypeError):
        return None


_MIN_GAP_HOURS = 8.0  # minimalna przerwa (nocny odpoczynek) unikająca zmęczenia krzyżowego

# Ćwiczenia eksplozywne z ISTNIEJĄCEJ puli, nadające się do programowania mocy
# i eksplozywności (charakter szybki/balistyczny). Nie dodajemy nowych ćwiczeń
#  -  korzystamy wyłącznie z tego, co już jest w bazie (respektuje sprzęt i poziom).
# box_jumps (plyometric, przysiad), kettlebell_swing (wycisk biodrowy),
# clean_and_press (podrzut+wycisk, tylko poziom advanced).
EXPLOSIVE_EXERCISE_IDS: frozenset[str] = frozenset(
    {"box_jumps", "kettlebell_swing", "clean_and_press"}
)

# ---------------------------------------------------------------------------
# Cele objętości (serie robocze w tygodniu) dla celu "masa", poziom intermediate.
# Klucz: primary_muscle (angielski klucz mięśnia). Wartość: (min, max).
# Początkujący: około 30 procent niższe (zaokrąglone w dół).
# ---------------------------------------------------------------------------
VOLUME_TARGETS_INTERMEDIATE: dict[str, tuple[int, int]] = {
    "chest": (10, 14),
    "back": (12, 16),
    "side_delts": (8, 12),
    "front_delts": (4, 12),
    "rear_delts": (4, 10),
    "biceps": (6, 10),
    "triceps": (6, 10),
    "abs": (4, 8),
    "quads": (10, 14),
    "hamstrings": (8, 12),
    "glutes": (8, 12),
    "calves": (6, 10),
}

# Ranga przypisana ćwiczeniom nieobecnym w SELECTION_RANK. Neutralna (środkowa),
# nie najgorsza  -  brak rangi nie może wykluczyć ćwiczenia z doboru, gdy jest
# jedynym pasującym do wzorca, sprzętu i poziomu.
_UNRANKED_RANK = 50

# Model objętości: każda śledzona partia ma podłogę (utrzymanie), cel (priorytet)
# i sufit (twardy limit tygodniowy, którego priorytet nie może przekroczyć).
CEILING_FACTOR = 1.25  # sufit = target_high * 1.25 (spójne z testem R11)
SECONDARY_MUSCLE_COEFF = 0.35  # wkład serie pomocniczych do objętości efektywnej
GOAL_VOLUME_FACTORS: dict[str, float] = {
    "masa mięśniowa": 1.00,
    "masa": 1.00,
    "hipertrofia": 1.00,
    "siła": 0.80,
    "strength": 0.80,
    "redukcja": 0.90,
    "cut": 0.90,
    "rekompozycja": 1.00,
    "recomposition": 1.00,
}

# Mapowanie kluczy objętości (angielskie) na polskie etykiety priorytetów.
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

_MUSCLE_TO_VOLUME_SUBGROUP: dict[str, str] = {
    "chest": "chest",
    "back": "back",
    "lats": "back",
    "upper_back": "back",
    "mid_back": "back",
    "traps": "back",
    "side_delts": "side_delts",
    "front_delts": "front_delts",
    "rear_delts": "rear_delts",
    "biceps": "biceps",
    "triceps": "triceps",
    "quads": "quads",
    "hamstrings": "hamstrings",
    "glutes": "glutes",
    "calves": "calves",
    "abs": "abs",
    "obliques": "abs",
}

_MUSCLE_TO_SUMMARY_GROUP: dict[str, str] = {
    "chest": "klatka",
    "back": "plecy",
    "lats": "plecy",
    "upper_back": "plecy",
    "mid_back": "plecy",
    "traps": "plecy",
    "front_delts": "barki",
    "side_delts": "barki",
    "rear_delts": "barki",
    "biceps": "biceps",
    "triceps": "triceps",
    "quads": "nogi",
    "hamstrings": "nogi",
    "glutes": "nogi",
    "calves": "nogi",
    "abs": "brzuch",
    "obliques": "brzuch",
}

_SUMMARY_GROUPS = ["klatka", "plecy", "barki", "biceps", "triceps", "nogi", "brzuch"]

_DESCRIBED_EXERCISES: set[str] | None = None


def _described_exercise_ids() -> set[str]:
    global _DESCRIBED_EXERCISES
    if _DESCRIBED_EXERCISES is None:
        _DESCRIBED_EXERCISES = set()
        for ex in list_exercises():
            desc = ex.description
            if desc is None:
                continue
            d = desc.model_dump() if hasattr(desc, "model_dump") else dict(desc)
            summary = str(d.get("summary") or "").strip()
            execution = d.get("execution") or []
            cues = d.get("cues") or []
            mistakes = d.get("common_mistakes") or []
            if summary and execution and cues and mistakes:
                _DESCRIBED_EXERCISES.add(ex.id)
    return _DESCRIBED_EXERCISES


def _normalize_weekday(value: Any) -> str | None:
    """Normalize supported Polish weekday labels to the planner's canonical names."""
    normalized = str(value or "").strip().casefold().rstrip(".")
    aliases = {
        "pon": "Poniedziałek", "poniedzialek": "Poniedziałek", "poniedziałek": "Poniedziałek",
        "wt": "Wtorek", "wto": "Wtorek", "wtorek": "Wtorek",
        "sr": "Środa", "śr": "Środa", "sroda": "Środa", "środa": "Środa",
        "czw": "Czwartek", "czwartek": "Czwartek",
        "pt": "Piątek", "piatek": "Piątek", "piątek": "Piątek",
        "sob": "Sobota", "sobota": "Sobota",
        "nd": "Niedziela", "ndz": "Niedziela", "niedz": "Niedziela", "niedziela": "Niedziela",
    }
    return aliases.get(normalized)


def _assessment_value(assessment: Any, field: str, default: Any = None) -> Any:
    return getattr(assessment, field, default) if assessment is not None else default


def _frequency_days(value: str | None) -> int:
    numbers = [int(x) for x in re.findall(r"\d+", str(value or ""))]
    if not numbers:
        return 3
    return max(1, min(6, max(numbers)))


def _normalized_constraints(items: list[str]) -> list[str]:
    return [
        item.strip().lower()
        for item in items
        if isinstance(item, str) and item.strip()
    ]


def _meal_slots(meals_per_day: int) -> list[str]:
    slots = ["Śniadanie", "Obiad", "Kolacja"]
    if meals_per_day >= 4:
        slots.insert(1, "Przekąska 1")
    if meals_per_day >= 5:
        slots.insert(3, "Przekąska 2")
    return slots


def _parse_sets(sets_range: str | None, is_first_compound: bool) -> int:
    """Zamienia zakres serii (np. '4-6') na jedną liczbę całkowitą.

    Pierwsze ćwiczenie złożone sesji dostaje górną wartość zakresu,
    pozostałe dolną. Pojedyncza liczba jest używana bez zmian.
    Zwraca zawsze int.
    """
    if not sets_range:
        return 3
    match = re.fullmatch(r"\s*(\d+)\s*-\s*(\d+)\s*", str(sets_range))
    if match:
        low = int(match.group(1))
        high = int(match.group(2))
        return high if is_first_compound else low
    single = re.search(r"\d+", str(sets_range))
    return int(single.group()) if single else 3


def _resolve_strength_level(user: Any, assessment: Any = None) -> str:
    """Rozwiązuje skuteczny poziom doświadczenia treningowego siłowego.

    Autorytatywne źródło: wyłącznie user.strength_training_experience.
    assessment.training_level jest ignorowane i nie wpływa na poziom siłowy.
    Brak lub pustą wartość traktuje jako "beginner" (programowanie bezpieczne
    dla początkujących). Nie używa legacy training_experience jako źródła.
    Doświadczenie sportowe / koszykarskie nie wpływa na ten poziom.
    """
    strength_exp = getattr(user, "strength_training_experience", None)
    if strength_exp and str(strength_exp).strip():
        tl = str(strength_exp).strip().casefold()
        if tl in {"beginner", "początkujący", "poczatkujacy"}:
            return "beginner"
        if tl in {"intermediate", "średniozaawansowany"}:
            return "intermediate"
        if tl in {"advanced", "zaawansowany", "elite"}:
            return "advanced"
    # Brak zweryfikowanego doświadczenia siłowego - bezpieczne dla początkujących
    return "beginner"


def _level_allowed(level: str, training_level: str | None) -> bool:
    if not training_level:
        # Brak zweryfikowanego poziomu - tylko ćwiczenia dla początkujących
        return level == "beginner"
    tl = str(training_level).strip().casefold()
    if tl in {"początkujący", "beginner"}:
        return level == "beginner"
    if tl in {"średniozaawansowany", "intermediate"}:
        return level != "advanced"
    if tl in {"zaawansowany", "advanced", "elite"}:
        return True
    return True


def _exercise_equipment_en(name: str) -> set[str] | None:
    ex = get_exercise(name)
    if ex is None:
        key = name.strip().lower()
        for candidate in list_exercises():
            if candidate.name_pl.strip().lower() == key:
                ex = candidate
                break
            if any(a.strip().lower() == key for a in candidate.aliases):
                ex = candidate
                break
    if ex is None:
        return None
    return set(ex.equipment)


def _extract_contraindications(health_text: str) -> set[str]:
    """Wyodrębnij znormalizowane tagi przeciwwskazań z opisów kontuzji i ograniczeń."""
    text = str(health_text or "").strip().lower()
    if not text:
        return set()
    tags: set[str] = set()
    mapping = {
        "knee": ("kolan", "knee", "acl", "mcl", "łąkotk", "lakotk", "rzepk"),
        "shoulder": ("bark", "shoulder", "stożk", "stozk", "rotator", "obojczyk"),
        "low_back": ("lędźw", "ledzw", "plec", "kręgosłup", "kregoslup", "low_back", "dyskopat", "rwa"),
        "wrist": ("nadgarst", "wrist"),
        "elbow": ("łokie", "lokie", "łokc", "lokc", "elbow", "tenisist", "golfist"),
        "neck": ("szyj", "kark", "neck"),
    }
    for tag, keywords in mapping.items():
        if any(k in text for k in keywords):
            tags.add(tag)
    return tags


def _exercise_allowed(
    name: str,
    equipment: set[str],
    avoid_exercises: list[str],
    blocked_contraindications: set[str] | None = None,
) -> bool:
    lowered = name.lower()
    if any(term.lower() in lowered for term in avoid_exercises if term):
        return False
    if blocked_contraindications:
        ex_obj = get_exercise(name)
        if ex_obj and (set(getattr(ex_obj, "contraindications", []) or []) & blocked_contraindications):
            return False
    req = _exercise_equipment_en(name)
    if req is not None and "bands" in req and "bands" not in equipment:
        return False
    # "gym" / "siłownia" to oznaczenie lokalizacji/dostępu, nie konkretnego sprzętu.
    # Nie odblokowuje automatycznie wszystkich maszyn, wyciągów i urządzeń.
    if not equipment:
        req = _exercise_equipment_en(name)
        if req is not None:
            return req <= {"bodyweight"}
        return False
    req = _exercise_equipment_en(name)
    if req is not None:
        if req <= {"bodyweight"}:
            return True
        return req.issubset(equipment)
    required: set[str] = set()
    n = lowered
    if "sztang" in n:
        required.add("barbell")
    if "hantl" in n:
        required.add("dumbbell")
    if "kettlebell" in n:
        required.add("kettlebell")
    if any(token in n for token in ("maszyn", "leg press", "pec deck", "hammer")):
        required.add("machine")
    if any(token in n for token in ("kabel", "brama")):
        required.add("cable")
    if "poręcz" in n or "dip" in n:
        required.add("dip_station")
    if "drążek" in n or "pullup" in n or "podciąg" in n:
        required.add("pullup_bar")
    if "ławce" in n or "ławka" in n:
        required.add("bench")
    return required.issubset(equipment)


def _equipment_aliases(items: list[str]) -> set[str]:
    out: set[str] = set()
    _EQUIPMENT_PL_TO_EN: dict[str, str] = {
        "sztanga": "barbell", "sztanga olimpijska": "barbell",
        "hantle": "dumbbell", "hantle regulowane": "dumbbell", "dumbbells": "dumbbell",
        "kettlebell": "kettlebell", "maszyny": "machine", "maszyna": "machine",
        "wyciąg": "cable", "wyciag": "cable", "kabel": "cable",
        "ławka": "bench", "lawka": "bench", "ławce": "bench", "lawce": "bench", "bench": "bench",
        "barbell": "barbell", "cable": "cable", "mat": "mat", "mata": "mat",
        "cones": "cones", "pachołki": "cones", "pacholki": "cones", "basketball": "basketball",
        "piłka": "basketball", "pilka": "basketball",
        "basketball-hoop": "basketball_hoop", "kosz": "basketball_hoop",
        "drążek": "pullup_bar", "drazek": "pullup_bar", "drążek do podciągania": "pullup_bar",
        "poręcz": "dip_station", "porecz": "dip_station", "porecze": "dip_station", "poręcze": "dip_station",
        "dip_station": "dip_station", "pullup_bar": "pullup_bar", "pull-up-bar": "pullup_bar",
        "bands": "bands", "taśmy": "bands", "tasmy": "bands", "guma": "bands", "gumy": "bands",
        "guma oporowa": "bands", "gumy oporowe": "bands", "resistance-band": "bands",
        "bodyweight": "bodyweight", "masa własna": "bodyweight",
        "talerz": "weight_plate", "talerze": "weight_plate",
        "koło brzuszkowe": "ab_wheel", "kolo brzuszkowe": "ab_wheel",
        "koło": "ab_wheel", "kolo": "ab_wheel", "kółko brzuszkowe": "ab_wheel",
        "stół": "table_or_low_bar", "stol": "table_or_low_bar",
        "niski drążek": "table_or_low_bar", "niski drazek": "table_or_low_bar",
        "stół lub niska poręcz": "table_or_low_bar",
        "stół lub niski drążek": "table_or_low_bar",
        "table_or_low_bar": "table_or_low_bar",
        "siłownia": "gym", "silownia": "gym", "gym": "gym", "full": "gym",
    }
    for item in items:
        if not item or not item.strip():
            continue
        key = item.strip().lower()
        out.add(_EQUIPMENT_PL_TO_EN.get(key, key))
    return out


def _goal_suitability(ex_obj: Any, goal_category: str) -> int:
    """Zwraca bonus za przydatność ćwiczenia dla danego celu (0-10).

    Większa wartość = lepiej dopasowane do celu. Wpływa na ranking slotu
    zaraz po selection_rank  -  może przesunąć dobrze dopasowane ćwiczenie
    nad ligeramente gorzej rangowane, ale nie może wyprzedzić wyraźnie
    lepszego ćwiczenia (selection_rank nadal dominuje).
    """
    if goal_category == "strength":
        # Siła: ćwiczenia złożone są fundamentalne, izolacje tylko uzupełniająco.
        if ex_obj.type == "compound":
            return 6
        return 1
    if goal_category == "explosiveness":
        # Eksplozywność: plyometria/balistyka to sedno celu, złożone są neutralne.
        if _is_explosive_exercise(ex_obj):
            return 9
        if ex_obj.type == "compound":
            return 2
        return 0
    if goal_category == "hypertrophy":
        # Hipertrofia: złożone są fundamentem (wyższy bonus), izolacje są
        # cennym uzupełnieniem (średni bonus), żeby nie faworyzować jednego
        # typu kosztem drugiego, ale rozróżnić je w remisie.
        if ex_obj.type == "compound":
            return 4
        return 3
    if goal_category == "reduction":
        # Redukcja: izolacje finiszujące i złożone o wyższym zakresie reps.
        if ex_obj.type == "isolation":
            return 3
        return 2
    # other / nieznany: neutralny dobór.
    return 2


def _priority_bonus_for_rank(priority_score: int) -> float:
    """Zwraca wagę priorytetu mięśnia dla doboru ćwiczeń (0.0 - 1.0).

    0.0 = brak priorytetu, 1.0 = maksymalny priorytet (10/10).
    Waga może obniżać effective rank w _selection_rank_key, umożliwiając
    wyższopriorytetowym partiom konkurencję z nieco słabiej sklasyfikowanymi
    ćwiczeniami (maksymalnie o 5 pozycji rangi przy priorytecie 10/10).
    """
    return min(1.0, max(0.0, priority_score) / 10.0)


def _selection_rank_key(
    ex: Any,
    priority_scores: dict[str, int] | None = None,
    goal_category: str = "other",
    continuity_keys: set[str] | None = None,
) -> tuple[int, int, int, int, int, str]:
    """Klucz sortowania slotu: selection_rank, ocena priorytetu (wyższa = lepiej),
    bonus za kompletny opis, dopasowanie do celu, potem stabilnie po id.

    Priorytet jest drugim kluczem sortowania  -  zwiększa szansę wyboru
    ćwiczenia na mięśnie o wyższym priorytecie, ale nie przewyższa
    wyraźnie lepiej rangowanego ćwiczenia (selection_rank jest pierwszym
    kluczem), więc jeden priorytet nie dominuje całego planu.

    goal_category: cel treningowy (strength / explosiveness / hypertrophy /
    reduction / recomposition / other). Wpływa tylko jako remisitant między
    ćwiczeniami o tej samej jakości (selection_rank) i priorytecie mięśnia.

    priority_scores: mapa grupa mięśniowa (etykieta po polsku) -> wynik 0-10.
    Mięśnie niewymienione przez użytkownika mają wynik 0.
    """
    ex_id = ex.id
    rank = _UNRANKED_RANK
    pattern_ranks = SELECTION_RANK.get(ex.movement_pattern, {})
    if ex_id in pattern_ranks:
        rank = pattern_ranks[ex_id]
    desc_bonus = 0 if ex_id in _described_exercise_ids() else 1
    goal_suitability = _goal_suitability(ex, goal_category)

    priority_score = 0
    if priority_scores:
        primary_group = _MUSCLE_TO_SUMMARY_GROUP.get(
            ex.primary_muscles[0] if ex.primary_muscles else "", ""
        )
        priority_score = priority_scores.get(primary_group, 0)
        if priority_score == 0:
            # Mięsień pomocniczy z priorytetem daje połowę punktów.
            for sm in (ex.secondary_muscles or []):
                sg = _MUSCLE_TO_SUMMARY_GROUP.get(sm, "")
                sm_score = priority_scores.get(sg, 0)
                if sm_score > priority_score:
                    priority_score = sm_score // 2

    continuity_bonus = 0
    if continuity_keys:
        if ex_id.lower() in continuity_keys or ex.name_pl.lower() in continuity_keys:
            continuity_bonus = -1

    # Kolejność kluczy: effective_rank (selection_rank zoffsetowany przez priorytet),
    # potem priorytet użytkownika, potem dopasowanie do celu (silniejszy remisitant),
    # potem opis, ciągłość, id.
    priority_weight = _priority_bonus_for_rank(priority_score)
    # Priorytet może obniżyć effective rank o maksymalnie 5 pozycji (priorytet 10/10).
    effective_rank = rank - int(priority_weight * 5)
    return (effective_rank, -priority_score, -goal_suitability * 2, desc_bonus, continuity_bonus, ex_id)


def _cross_session_repeat_penalty(
    ex: Any,
    used_names_global: set[str] | None,
    weekly_pattern_muscle_usage: dict[tuple[str, str], int] | None,
    current_pattern: str,
    current_primary_muscle: str,
) -> int:
    """Kara za powtórzenie ćwiczenia lub tego samego wzorca+mięśnia między sesjami.

    Zwraca 0 dla nowych ćwiczeń, 1 dla powtórzeń ćwiczeń (allow_repeat
    może być 1), oraz dodatkową karę za powtórzenie tego samego
    (wzorzec, primary_muscle) w innym dniu tygodnia.
    """
    penalty = 0
    if used_names_global:
        if ex.name_pl in used_names_global:
            if getattr(ex, "allow_repeat_across_sessions", False):
                penalty += 1
            else:
                penalty += 3  # mocniejsza kara za powtórzenie ćwiczenia bez allow_repeat
    if weekly_pattern_muscle_usage:
        key = (current_pattern, current_primary_muscle)
        count = weekly_pattern_muscle_usage.get(key, 0)
        if count > 0:
            penalty += 2 * count  # wzrastająca kara za każde kolejne powtórzenie wzorca+mięśnia
    return penalty


def _volume_need_penalty(
    ex: Any,
    volume_sets: dict[str, int] | None,
    secondary_volume: dict[str, float] | None,
    allocated_by_muscle: dict[str, int] | None,
    ceiling_by_muscle: dict[str, int] | None,
    weekly_remaining: dict[str, int] | None = None,
) -> int:
    """Kara/bonus zależny od pozostałej objętości do przydziału dla primary mięśnia.

    Ujemna wartość = mięsień potrzebuje więcej objętości (preferuj ćwiczenie).
    Dodatnia wartość = mięsień przy lub powyżej sufitu (unikaj ćwiczenia).

    Uwzględnia również pozostały tygodniowy budżet podgrupy (weekly_remaining):
    partie, którym jeszcze brakuje większości zaplanowanej objętości, są
    preferowane; partie wyczerpane są unikane. Dzięki temu wybór ćwiczenia
    bierze pod uwagę cały tydzień, nie tylko bieżący slot.
    """
    if not volume_sets or not allocated_by_muscle or not ceiling_by_muscle:
        return 0
    pm = ex.primary_muscles[0] if ex.primary_muscles else ""
    sg = _volume_subgroup(ex.primary_muscles)
    if not sg or sg not in allocated_by_muscle:
        return 0
    primary = volume_sets.get(sg, 0)
    secondary = secondary_volume.get(sg, 0.0) if secondary_volume else 0.0
    effective = primary + secondary
    allocated = allocated_by_muscle[sg]
    ceiling = ceiling_by_muscle.get(sg, allocated)
    if effective >= ceiling:
        return 5  # przy sufitu  -  unikaj
    if effective < allocated:
        base = -2  # poniżej przydziału  -  preferuj
    else:
        base = 0  # w zakresie  -  neutralnie
    # Korekta ze względu na pozostały tygodniowy budżet podgrupy.
    if weekly_remaining:
        wr = int(weekly_remaining.get(sg, 0))
        if allocated > 0:
            frac = wr / allocated
            if wr <= 0:
                weekly_bonus = 3  # tygodniowy budżet wyczerpany  -  unikaj
            elif frac > 0.6:
                weekly_bonus = -3  # nadal potrzebuje większości objętości  -  silnie preferuj
            elif frac > 0.2:
                weekly_bonus = -1  # umiarkowane pozostałe zapotrzebowanie  -  delikatnie preferuj
            else:
                weekly_bonus = 0
        else:
            weekly_bonus = 0
    else:
        weekly_bonus = 0
    return base + weekly_bonus


def _slot_rank_key(
    ex: Any,
    priority_scores: dict[str, int] | None,
    used_names_global: set[str] | None,
    weekly_pattern_muscle_usage: dict[tuple[str, str], int] | None = None,
    current_pattern: str | None = None,
    current_primary_muscle: str | None = None,
    volume_sets: dict[str, int] | None = None,
    secondary_volume: dict[str, float] | None = None,
    allocated_by_muscle: dict[str, int] | None = None,
    ceiling_by_muscle: dict[str, int] | None = None,
    weekly_remaining: dict[str, int] | None = None,
    goal_category: str = "other",
    continuity_keys: set[str] | None = None,
) -> tuple[int, int, int, int, int, int, int, int, str]:
    """Klucz sortowania kandydatów w slocie:
    selection_rank, ocena priorytetu, bonus opisu, dopasowanie do celu,
    potrzeba objętości, kara powtórzenia ćwiczenia, kara powtórzenia wzorca+mięśnia, id.

    selection_rank jest pierwszym kluczem (jakość ćwiczenia dominuje).
    Potem priorytet mięśnia, potem bonus opisu, potem dopasowanie do celu
    (tylko remisitant), potem potrzeba objętości (mięśnie poniżej celu
    są preferowane, przy suficie unikane), potem kary za powtórzenia
    między sesjami.
    """
    base = _selection_rank_key(ex, priority_scores, goal_category, continuity_keys=continuity_keys)
    vol_penalty = _volume_need_penalty(
        ex, volume_sets, secondary_volume, allocated_by_muscle, ceiling_by_muscle,
        weekly_remaining,
    )
    repeat_pen = _cross_session_repeat_penalty(
        ex, used_names_global, weekly_pattern_muscle_usage,
        current_pattern or "", current_primary_muscle or "",
    )
    return (
        base[0], base[1], base[2], base[3], base[4], vol_penalty, repeat_pen, base[5]
    )


def _available_weekdays(configured_availability: list[str] | None) -> list[str]:
    if configured_availability:
        available = {
            _normalize_weekday(d)
            for d in configured_availability
            if _normalize_weekday(d) in _WEEKDAY_ORDER
        }
        return [d for d in _WEEKDAY_ORDER if d in available]
    return list(_WEEKDAY_ORDER)


def _select_training_days(
    num_days: int,
    configured_availability: list[str] | None,
) -> tuple[list[str], list[str]]:
    """Wybiera dni treningowe z przerwami. Zwraca (dni, diagnostyki)."""
    diagnostics: list[str] = []
    if configured_availability:
        available = _available_weekdays(configured_availability)
        if not available:
            available = list(_WEEKDAY_ORDER)
        selected = available[:num_days]
        if len(selected) < num_days:
            diagnostics.append(
                f"Zadeklarowana dostępność umożliwia tylko {len(selected)} z {num_days} "
                f"żądanych dni treningowych."
            )
        return selected, diagnostics
    selected = list(_SPLIT_DAYS.get(num_days, _SPLIT_DAYS[3]))
    return selected, diagnostics


def _split_key(num_days: int, training_level: str | None) -> str:
    tl = (training_level or "").strip().casefold()
    if num_days == 1:
        return "full_body_1"
    if num_days == 2:
        return "full_body_2"
    if num_days == 3:
        if tl in {"zaawansowany", "advanced", "elite"}:
            return "upper_lower_full_3"
        return "full_body_3"
    if num_days == 4:
        return "upper_lower_4"
    if num_days == 5:
        return "upper_lower_push_pull_legs_5"
    if num_days == 6:
        return "push_pull_legs_x2_6"
    return "full_body_1"


# ---------------------------------------------------------------------------
# Szablony sesji jako sloty (wzorzec ruchu, grupa mięśniowa, typ ćwiczenia).
# typ: "compound" lub "isolation".
# ---------------------------------------------------------------------------
SLOT_TEMPLATES: dict[str, list[dict[str, Any]]] = {
    "full_body_a": [
        {"pattern": "squat", "group": "nogi", "kind": "compound", "fallback_pattern": "lunge"},
        {"pattern": "hinge", "group": "nogi", "kind": "compound"},
        {"pattern": "horizontal_push", "group": "klatka", "kind": "compound", "sets": 4},
        {"pattern": "horizontal_pull", "group": "plecy", "kind": "compound", "fallback_pattern": "vertical_pull", "sets": 4},
        {"pattern": "isolation", "group": "barki", "kind": "isolation", "prefer_ids": ["lateral_raise"], "sets": 3},
        {"pattern": "core", "group": "brzuch", "kind": "isolation", "sets": 3},
        {"pattern": "isolation", "group": "nogi", "kind": "isolation", "prefer_ids": ["standing_calf_raise"], "sets": 3, "calf_slot": True},
    ],
    "full_body_b": [
        {"pattern": "hinge", "group": "nogi", "kind": "compound"},
        {"pattern": "vertical_push", "group": "barki", "kind": "compound", "fallback_pattern": "horizontal_push"},
        {"pattern": "vertical_pull", "group": "plecy", "kind": "compound", "fallback_pattern": "horizontal_pull"},
        {"pattern": "isolation", "group": "klatka", "kind": "isolation", "prefer_ids": ["cable_crossover", "pec_deck", "floor_fly"], "sets": 3},
        {"pattern": "isolation", "group": "biceps", "kind": "isolation", "prefer_ids": ["cable_curl", "hammer_curl", "barbell_curl", "band_curl"], "sets": 3},
        {"pattern": "isolation", "group": "nogi", "kind": "isolation", "prefer_ids": ["leg_curl", "leg_extension"], "sets": 3},
    ],
    "upper_a": [
        {"pattern": "horizontal_push", "group": "klatka", "kind": "compound"},
        {"pattern": "horizontal_pull", "group": "plecy", "kind": "compound", "fallback_pattern": "vertical_pull"},
        {"pattern": "vertical_push", "group": "barki", "kind": "compound"},
        {"pattern": "vertical_pull", "group": "plecy", "kind": "compound", "fallback_pattern": "horizontal_pull"},
        {"pattern": "isolation", "group": "barki", "kind": "isolation", "prefer_ids": ["lateral_raise"], "sets": 4},
        {"pattern": "isolation", "group": "barki", "kind": "isolation", "prefer_ids": ["face_pull"], "sets": 3},
        {"pattern": "isolation", "group": "biceps", "kind": "isolation", "prefer_ids": ["cable_curl", "barbell_curl"], "sets": 3},
        {"pattern": "isolation", "group": "triceps", "kind": "isolation", "prefer_ids": ["triceps_pushdown", "band_pushdown"], "sets": 3},
    ],
    "upper_b": [
        {"pattern": "horizontal_push", "group": "klatka", "kind": "compound"},
        {"pattern": "vertical_pull", "group": "plecy", "kind": "compound", "fallback_pattern": "horizontal_pull"},
        {"pattern": "horizontal_pull", "group": "plecy", "kind": "compound", "fallback_pattern": "vertical_pull"},
        {"pattern": "isolation", "group": "klatka", "kind": "isolation", "prefer_ids": ["cable_crossover", "pec_deck"], "sets": 3},
        {"pattern": "isolation", "group": "barki", "kind": "isolation", "prefer_ids": ["lateral_raise"], "sets": 4},
        {"pattern": "isolation", "group": "barki", "kind": "isolation", "prefer_ids": ["rear_delt_fly"], "sets": 3},
        {"pattern": "isolation", "group": "biceps", "kind": "isolation", "prefer_ids": ["hammer_curl", "alternating_dumbbell_curl"], "sets": 3},
        {"pattern": "isolation", "group": "triceps", "kind": "isolation", "prefer_ids": ["french_press", "french_press_db_two_hand", "triceps_kickback"], "sets": 3},
    ],
    "lower_a": [
        {"pattern": "squat", "group": "nogi", "kind": "compound"},
        {"pattern": "hinge", "group": "nogi", "kind": "compound"},
        {"pattern": "lunge", "group": "nogi", "kind": "compound", "prefer_ids": ["bulgarian_split_squat", "walking_lunge"]},
        {"pattern": "isolation", "group": "nogi", "kind": "isolation", "prefer_ids": ["leg_curl", "hammer_curl", "band_curl"], "sets": 3},
        {"pattern": "isolation", "group": "nogi", "kind": "isolation", "prefer_ids": ["standing_calf_raise"], "sets": 3},
        {"pattern": "core", "group": "brzuch", "kind": "isolation", "sets": 3},
    ],
    "lower_b": [
        {"pattern": "hinge", "group": "nogi", "kind": "compound"},
        {"pattern": "squat", "group": "nogi", "kind": "compound", "prefer_ids": ["leg_press", "front_squat"]},
        {"pattern": "lunge", "group": "nogi", "kind": "compound", "prefer_ids": ["step_up", "reverse_lunge"]},
        {"pattern": "isolation", "group": "nogi", "kind": "isolation", "prefer_ids": ["leg_curl", "leg_extension"], "sets": 3},
        {"pattern": "isolation", "group": "nogi", "kind": "isolation", "prefer_ids": ["standing_calf_raise"], "sets": 3},
        {"pattern": "core", "group": "brzuch", "kind": "isolation", "sets": 3},
    ],
    "push": [
        {"pattern": "horizontal_push", "group": "klatka", "kind": "compound"},
        {"pattern": "vertical_push", "group": "barki", "kind": "compound"},
        {"pattern": "isolation", "group": "klatka", "kind": "isolation", "prefer_ids": ["cable_crossover", "pec_deck"], "sets": 3},
        {"pattern": "isolation", "group": "barki", "kind": "isolation", "prefer_ids": ["lateral_raise"], "sets": 4},
        {"pattern": "isolation", "group": "triceps", "kind": "isolation", "sets": 3},
    ],
    "pull": [
        {"pattern": "horizontal_pull", "group": "plecy", "kind": "compound"},
        {"pattern": "vertical_pull", "group": "plecy", "kind": "compound"},
        {"pattern": "isolation", "group": "barki", "kind": "isolation", "prefer_ids": ["face_pull", "rear_delt_fly"], "sets": 3},
        {"pattern": "isolation", "group": "biceps", "kind": "isolation", "prefer_ids": ["cable_curl", "barbell_curl"], "sets": 3},
        {"pattern": "isolation", "group": "biceps", "kind": "isolation", "prefer_ids": ["hammer_curl", "alternating_dumbbell_curl"], "sets": 3},
    ],
    "legs": [
        {"pattern": "squat", "group": "nogi", "kind": "compound", "prefer_ids": ["leg_press", "front_squat"]},
        {"pattern": "hinge", "group": "nogi", "kind": "compound"},
        {"pattern": "lunge", "group": "nogi", "kind": "compound"},
        {"pattern": "isolation", "group": "nogi", "kind": "isolation", "prefer_ids": ["leg_curl", "leg_extension"], "sets": 3},
        {"pattern": "isolation", "group": "nogi", "kind": "isolation", "prefer_ids": ["standing_calf_raise"], "sets": 3},
        {"pattern": "core", "group": "brzuch", "kind": "isolation", "sets": 3},
    ],
    "full_body_1_ext": [
        {"pattern": "squat", "group": "nogi", "kind": "compound"},
        {"pattern": "hinge", "group": "nogi", "kind": "compound"},
        {"pattern": "horizontal_push", "group": "klatka", "kind": "compound"},
        {"pattern": "vertical_push", "group": "barki", "kind": "compound"},
        {"pattern": "horizontal_pull", "group": "plecy", "kind": "compound", "sets": 4},
        {"pattern": "vertical_pull", "group": "plecy", "kind": "compound", "fallback_pattern": "horizontal_pull", "sets": 4},
        {"pattern": "core", "group": "brzuch", "kind": "isolation", "sets": 3},
    ],
    "upper_a_beginner": [
        {"pattern": "horizontal_push", "group": "klatka", "kind": "compound"},
        {"pattern": "horizontal_pull", "group": "plecy", "kind": "compound", "fallback_pattern": "vertical_pull"},
        {"pattern": "vertical_pull", "group": "plecy", "kind": "compound", "fallback_pattern": "horizontal_pull"},
        {"pattern": "isolation", "group": "barki", "kind": "isolation", "prefer_ids": ["lateral_raise"], "sets": 3},
        {"pattern": "isolation", "group": "biceps", "kind": "isolation", "prefer_ids": ["cable_curl", "barbell_curl"], "sets": 3},
        {"pattern": "isolation", "group": "triceps", "kind": "isolation", "prefer_ids": ["triceps_pushdown", "band_pushdown"], "sets": 3},
    ],
    "upper_b_beginner": [
        {"pattern": "horizontal_push", "group": "klatka", "kind": "compound"},
        {"pattern": "vertical_push", "group": "barki", "kind": "compound"},
        {"pattern": "vertical_pull", "group": "plecy", "kind": "compound", "fallback_pattern": "horizontal_pull"},
        {"pattern": "isolation", "group": "barki", "kind": "isolation", "prefer_ids": ["face_pull", "rear_delt_fly", "lateral_raise"], "sets": 3},
        {"pattern": "isolation", "group": "biceps", "kind": "isolation", "prefer_ids": ["hammer_curl", "alternating_dumbbell_curl"], "sets": 3},
        {"pattern": "isolation", "group": "triceps", "kind": "isolation", "prefer_ids": ["french_press", "french_press_db_two_hand", "triceps_kickback"], "sets": 3},
    ],
}

SPLIT_TEMPLATES: dict[str, list[str]] = {
    "full_body_1": ["full_body_1_ext"],
    "full_body_2": ["full_body_a", "full_body_b"],
    "full_body_3": ["full_body_a", "full_body_b", "full_body_a"],
    "upper_lower_full_3": ["upper_a", "lower_a", "full_body_a"],
    "upper_lower_4": ["upper_a", "lower_a", "upper_b", "lower_b"],
    "upper_lower_push_pull_legs_5": ["upper_a", "lower_a", "push", "pull", "legs"],
    "push_pull_legs_x2_6": ["push", "pull", "legs", "push", "pull", "legs"],
}


def _exercise_limit(training_level: str | None, recovery: Any = None, hours: Any = None,
                    target_days: int = 0) -> int:
    tl = (training_level or "").strip().casefold()
    limit = 8 if tl in {"średniozaawansowany", "intermediate"} else 6
    if recovery is not None:
        try:
            r = int(recovery)
            if r <= 4:
                limit = min(limit, 3)
            elif r <= 6:
                limit = min(limit, 4)
        except (TypeError, ValueError):
            pass
    if hours is not None and target_days:
        try:
            if float(hours) / target_days < 0.75:
                limit = min(limit, 4)
        except (TypeError, ValueError):
            pass
    return limit


def _volume_targets(training_level: str | None) -> dict[str, tuple[int, int]]:
    tl = (training_level or "").strip().casefold()
    beginner = tl in {"początkujący", "beginner"}
    targets: dict[str, tuple[int, int]] = {}
    for muscle, (low, high) in VOLUME_TARGETS_INTERMEDIATE.items():
        if beginner:
            low = max(1, int(round(low * 0.7)))
            high = max(low, int(round(high * 0.7)))
        targets[muscle] = (low, high)
    return targets


def _summary_group(primary_muscles: list[str]) -> str:
    if not primary_muscles:
        return ""
    return _MUSCLE_TO_SUMMARY_GROUP.get(primary_muscles[0], "")


def _volume_subgroup(primary_muscles: list[str]) -> str | None:
    if not primary_muscles:
        return None
    return _MUSCLE_TO_VOLUME_SUBGROUP.get(primary_muscles[0])


def _goal_volume_factor(goal: str | None) -> float:
    """Zwróć mnożnik objętości dla celu treningowego (1.00 = domyślnie/hiperetrofia)."""
    if not goal:
        return 1.0
    g = str(goal).strip().casefold()
    if any(k in g for k in ("siła", "sila", "strength", "dynamika", "skoczność", "skocznosc", "eksplozywność", "eksplozywnosc")):
        return 0.80
    if any(k in g for k in ("redukcja", "cut", "spalanie", "odchudzanie")):
        return 0.90
    if any(k in g for k in ("rekompozycj", "recomposition")):
        return 1.00
    if any(k in g for k in ("masa", "hipertrof", "hypertrophy", "mięśni", "miesni", "budowa")):
        return 1.00
    return 1.0

def _goal_category(goal: str | None) -> str:
    """Klasyfikuj cel treningowy: 'strength', 'explosiveness', 'hypertrophy', 'reduction', 'other'.

    Używa tych samych słów kluczowych co progression_engine.get_rep_range_for_goal,
    aby zachować spójność kontraktu wejściowego. Nie wprowadza nowych pól profilu.
    """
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


def _should_include_plyometrics(goal_category: str) -> bool:
    """Czy uwzględniać ćwiczenia plyometryczne (tags: plyometric) w doborze.

    Tylko dla celu eksplozywności  -  dla pozostałych celów są pomijane,
    aby nie wprowadzać nieodpowiednich ćwiczeń balistycznych.
    """
    return goal_category == "explosiveness"


def _goal_reps_string(goal_category: str, ex_obj: Any) -> str:
    """Zwróć zakres powtórzeń dla celu i typu ćwiczenia jako napis (np. '3-6').

    Zachowuje oryginalny format dla ćwiczeń czasowych/izometrycznych (np. '45-60 s').
    Używa istniejącego kontraktu z progression_engine.get_rep_range_for_goal.
    """
    if getattr(ex_obj, "id", "") == "negative_pullup":
        return "3-5"
    raw_reps = str(getattr(ex_obj, "reps_range", "") or "").strip()
    lowered_reps = raw_reps.lower()
    if (
        lowered_reps.endswith(" s")
        or lowered_reps.endswith(" sek")
        or lowered_reps.endswith(" min")
        or getattr(ex_obj, "id", "") in {"plank", "side_plank", "wall_sit", "hollow_body_hold", "dead_hang"}
    ) and raw_reps:
        return raw_reps
    if goal_category in ("strength", "explosiveness"):
        rmin, rmax = get_rep_range_for_goal("siła", ex_obj.type)
    elif goal_category == "hypertrophy":
        rmin, rmax = get_rep_range_for_goal("masa mięśniowa", ex_obj.type)
    elif goal_category == "reduction":
        rmin, rmax = get_rep_range_for_goal("redukcja", ex_obj.type)
    else:
        return raw_reps
    return f"{rmin}-{rmax}"


def _build_coaching_prescription(
    goal_category: str,
    ex_obj: Any,
    strength_level: str,
    is_minor: bool,
    is_first_compound: bool,
    reps_str: str,
    recovery_score: int | None = None,
    equipment: list[str] | None = None,
) -> dict[str, Any]:
    """Zbuduj profesjonalne zalecenia trenerskie (RIR, RPE, przerwa, tempo, zasada progresji).

    recovery_score (0-10) modyfikuje docelowy RIR/RPE:
    - <=3 (bardzo niska): RIR 3 dla złożonych, submaksymalny wysiłek.
    - 4-5 (niska): RIR 2-3 dla złożonych, lekko odciążone.
    - >=6 (prawidłowa/wysoka): standardowe wartości zależne od celu i poziomu.
    Brak danych (None) -> zachowanie standardowe bez korekty regeneracji.
    """
    ex_type = getattr(ex_obj, "type", "compound") if ex_obj else "compound"
    is_compound = ex_type != "isolation"
    lowered_reps = str(reps_str or "").strip().lower()
    is_timed = lowered_reps.endswith(" s") or lowered_reps.endswith(" sek") or lowered_reps.endswith(" min")
    is_explosive = _is_explosive_exercise(ex_obj)
    is_beginner = str(strength_level or "").strip().casefold() in {"początkujący", "beginner"}
    weight_step = get_weight_step(equipment) if equipment else 2.5

    if is_timed:
        rest_seconds = 60
        tempo = "izometria"
    elif goal_category == "strength":
        rest_seconds = 180 if is_compound else 90
        tempo = "2-1-X-0" if is_compound else "2-0-1-0"
    elif goal_category == "explosiveness" or is_explosive:
        rest_seconds = 180 if (is_explosive or is_compound) else 90
        tempo = "X-0-X-0"
    elif goal_category == "hypertrophy":
        _major_compound_patterns = {"squat", "hinge", "horizontal_push", "horizontal_pull", "vertical_pull"}
        _ex_pat = getattr(ex_obj, "movement_pattern", "") if ex_obj else ""
        rest_seconds = 120 if (is_first_compound or (is_compound and _ex_pat in _major_compound_patterns)) else (90 if is_compound else 60)
        tempo = "3-0-1-0" if is_compound else "3-1-1-0"
    elif goal_category == "reduction":
        rest_seconds = 90 if is_compound else 60
        tempo = "2-0-1-0"
    else:
        rest_seconds = 90 if is_compound else 60
        tempo = "3-0-1-0" if is_beginner else "2-0-1-0"

    # --- Korekta intensywności na podstawie regeneracji ---
    recovery_low = recovery_score is not None and recovery_score <= 3
    recovery_moderate = recovery_score is not None and 4 <= recovery_score <= 5

    if is_minor:
        target_rir = "2-3"
        target_rpe = "7.0-7.5"
        recovery_note = ""
    elif recovery_low:
        # Bardzo niska regeneracja: duży zapas powtórzeń,特别是 na złożonych.
        target_rir = "3" if is_compound else "2-3"
        target_rpe = "7.0-7.5"
        recovery_note = " Niska regeneracja – wysiłek submaksymalny, duży RIR."
    elif recovery_moderate:
        # Niska regeneracja: umiarkowany zapas, unikaj blisko-upadkowych serii złożonych.
        target_rir = "2-3" if is_compound else "2"
        target_rpe = "7.5-8.0"
        recovery_note = " Umiarkowana regeneracja – unikaj wysiłku blisko upadku."
    elif is_beginner:
        target_rir = "2-3"
        target_rpe = "7.0-8.0"
        recovery_note = ""
    elif goal_category == "explosiveness" or is_explosive:
        target_rir = "2-3"
        target_rpe = "7.0-8.0"
        recovery_note = ""
    elif goal_category == "strength":
        target_rir = "1-2" if is_compound else "2"
        target_rpe = "8.0-8.5" if is_compound else "7.5-8.0"
        recovery_note = ""
    else:
        target_rir = "1-2" if is_compound else "1"
        target_rpe = "8.0-8.5" if is_compound else "8.5-9.0"
        recovery_note = ""

    ex_id = getattr(ex_obj, "id", "") if ex_obj else ""
    ex_eq = set(getattr(ex_obj, "equipment", []) or []) if ex_obj else set()
    is_pure_bodyweight = bool(ex_eq) and ex_eq <= {"bodyweight"}

    if is_timed:
        if is_minor or is_beginner or recovery_low:
            target_rir = "zapas 10-15 s (pełna kontrola pozycji)"
        else:
            target_rir = "zapas 5-10 s (stop przed utratą pozycji)"
        progression_rule = (
            f"Wydłużaj czas utrzymania pozycji aż wykonasz górną granicę ({reps_str}) "
            f"we wszystkich seriach z pełną kontrolą."
        )
    elif ex_id == "negative_pullup":
        progression_rule = (
            f"Priorytet: jakość ekscentryki (3-5 s kontrolowanego opuszczania w każdym powtórzeniu, bez dojścia do upadku). "
            f"Gdy wykonasz {reps_str} czystych, kontrolowanych powtórzeń z RIR {target_rir}, "
            f"przejdź do podciągania wspomaganego gumą lub pełnego podciągania."
        )
    elif is_pure_bodyweight:
        progression_rule = (
            f"Zwiększaj liczbę czystych powtórzeń w zakresie {reps_str} przy RIR {target_rir} "
            f"i pełnej kontroli tempa; po zaliczeniu górnej granicy przejdź do wariantu "
            f"z obciążeniem lub trudniejszej wersji jednostronnej."
        )
    elif bool(ex_eq) and ex_eq <= {"bands"}:
        progression_rule = (
            f"Kontroluj pełny zakres ruchu i 1-2 s zatrzymanie w szczytowym skurczu (RIR {target_rir}). "
            f"Po zaliczeniu {reps_str} czystych powtórzeń we wszystkich seriach zwiększ opór gumy "
            f"(grubsza guma lub większe wstępne napięcie) i wróć do dolnej granicy zakresu."
        )
    elif is_minor:
        progression_rule = (
            f"Najpierw idealna technika i wysiłek submaksymalny (RIR {target_rir}); "
            f"zwiększaj obciążenie stopniowo po zaliczeniu {reps_str} we wszystkich seriach."
        )
    elif goal_category == "explosiveness" or is_explosive:
        progression_rule = (
            "Maksymalna prędkość koncentryczna w każdym powtórzeniu; "
            "zwiększ opór dopiero gdy każda seria jest dynamiczna bez spadku mocy."
        )
    else:
        progression_rule = (
            f"Podwójna progresja: gdy wykonasz górną granicę ({reps_str}) we wszystkich seriach "
            f"przy zachowaniu RIR {target_rir}, zwiększ ciężar o {weight_step} kg na kolejnym treningu "
            f"i wróć do dolnej granicy powtórzeń ({reps_str.split('-')[0] if '-' in str(reps_str) else reps_str}). "
            f"Jeśli nie możesz ukończyć wszystkich serii z tym RIR, zachowaj obecny ciężar."
        )
    if recovery_note:
        progression_rule += recovery_note

    how_to = ""
    if ex_obj and getattr(ex_obj, "description", None):
        how_to = str(getattr(ex_obj.description, "summary", "") or "").strip()

    return {
        "reps_range": str(reps_str or ""),
        "target_rir": target_rir,
        "target_rpe": target_rpe,
        "rest_seconds": rest_seconds,
        "tempo": tempo,
        "progression_rule": progression_rule,
        "how_to": how_to,
    }


def _goal_rest_interval(goal_category: str) -> float:
    """Zwróć czas przerwy między seriami w zależności od celu (minuty).

    Siła i eksplozywność potrzebują dłuższych przerw dla utrzymania jakości
    ruchu i siły wyjściowej; hipertrofia wystarczy umiarkowana przerwa.
    """
    if goal_category == "strength":
        return 2.5
    if goal_category == "explosiveness":
        return 3.0
    if goal_category == "hypertrophy":
        return 1.5
    return 1.0


def _priority_weight_for_muscle(volume_key: str, priority_scores: dict[str, int]) -> float:
    """Przelicz priorytet użytkownika (0-10) na wagę 0.0-1.0 dla klucza objętości.

    Waga 0.0 = tylko utrzymanie (podłoga), 1.0 = pełny cel (górny zakres).
    """
    polish = _VOLUME_KEY_TO_POLISH.get(volume_key, "")
    score = priority_scores.get(polish, 0)
    # Jeśli użytkownik podał ocenę dla konkretnej podgrupy nóg (uda, pośladki,
    # łydki), użyj jej zamiast ogólnego "nogi". W przeciwnym razie "nogi" działa
    # jako fallback dla wszystkich podgrup nóg (wsteczna kompatybilność).
    _LEG_SPECIFIC = {"quads": "uda", "hamstrings": "uda", "glutes": "pośladki", "calves": "łydki"}
    specific_polish = _LEG_SPECIFIC.get(volume_key)
    if specific_polish:
        specific_score = priority_scores.get(specific_polish, 0)
        if specific_score > 0:
            score = specific_score
    return max(0.0, min(1.0, score / 10.0))


def _compute_allocated_volumes(
    volume_targets: dict[str, tuple[int, int]],
    priority_scores: dict[str, int],
    goal_factor: float,
) -> dict[str, dict]:
    """Oblicz przydzieloną objętość tygodniową per partia.

    Zwraca dict: volume_key -> {"floor", "target", "allocated", "ceiling", "weight"}.

    Zasady:
      - allocated = floor + waga * (target - floor), zaokrąglone.
      - nigdy nie poniżej podłogi (utrzymanie dla niewymienionych mięśni).
      - nigdy powyżej sufitu (target_high * CEILING_FACTOR)  -  priorytet nie omija limitu.
      - mnożnik celu skaluje w obrębie [podłoga, sufit].
    """
    result: dict[str, dict] = {}
    for muscle, (low, high) in volume_targets.items():
        weight = _priority_weight_for_muscle(muscle, priority_scores)
        allocated = low + int(round(weight * (high - low)))
        ceiling = max(low, int(high * CEILING_FACTOR))
        allocated = max(low, min(ceiling, allocated))
        # Mnożnik celu  -  skaluje w obrębie dozwolonego zakresu.
        goal_adjusted = max(low, min(ceiling, int(round(allocated * goal_factor))))
        result[muscle] = {
            "floor": low,
            "target": high,
            "allocated": goal_adjusted,
            "ceiling": ceiling,
            "weight": weight,
        }
    return result




def _is_bodyweight(ex: dict[str, Any]) -> bool:
    ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
    return ex_obj is not None and set(ex_obj.equipment or []) <= {"bodyweight"}


def _is_explosive_exercise(ex_obj: Any) -> bool:
    """True gdy ćwiczenie z istniejącej puli nadaje się do pracy eksplozywnej.

    Klasyfikacja opiera się na metadanych (tag "plyometric" lub "ballistic"),
    a nie na ręcznie prowadzonej liście ID  -  baza ćwiczeń jest źródłem prawdy.
    "plyometric" = ćwiczenia z fazą amortyzacji i odbicia (skoki, pompki z odbiciem).
    "ballistic" = ćwiczenia balistyczne z szybkim podnoszeniem obciążenia (push press, snatch, clean).
    Żadne ćwiczenie balistyczne nie jest automatycznie klasyfikowane jako plyometryczne  - 
    oba tagi są osobne i oba kwalifikują ćwiczenie jako eksplozywne dla celu explosiveness.
    """
    tags = getattr(ex_obj, "tags", None) or []
    return ex_obj is not None and ("plyometric" in tags or "ballistic" in tags)


def _filter_candidates_for_pattern(
    raw_list: list[dict[str, Any]],
    pattern: str,
    kind: str | None,
    equipment: set[str],
    avoid_exercises: list[str],
    training_level: str | None,
    used_names: set[str],
    used_patterns_in_session: dict[str, int],
    used_primary_muscles_in_session: dict[str, int],
    used_families_in_session: set[str],
    exclude_names: set[str] | None,
    blocked_in_session: set[str],
    used_names_global: set[str] | None,
    session_isolation_ids: set[str] | None,
    volume_sets: dict[str, int] | None,
    slot_sets: int | None,
    goal_category: str = "other",
    is_minor: bool = False,
    blocked_contraindications: set[str] | None = None,
    _diag_rejections: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    out = []
    for ex in raw_list:
        ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
        if ex_obj is None:
            if _diag_rejections is not None:
                _diag_rejections.append({"exercise": ex.get("name", "unknown"), "reason": "exercise_not_found_in_catalog", "stage": "catalog_lookup"})
            continue
        if ex["name"] in used_names or ex["name"] in (exclude_names or set()):
            if _diag_rejections is not None:
                _diag_rejections.append({"exercise": ex.get("name", "unknown"), "reason": "already_used_in_session_or_excluded", "stage": "name_check"})
            continue
        if ex_obj.id in blocked_in_session:
            if _diag_rejections is not None:
                _diag_rejections.append({"exercise": ex.get("name", "unknown"), "reason": "blocked_in_session", "stage": "session_block"})
            continue
        if used_names_global:
            if ex_obj.id == "pushups_knee" and any(get_exercise(n) and get_exercise(n).id == "pushups_classic" for n in used_names_global):
                if _diag_rejections is not None:
                    _diag_rejections.append({"exercise": ex.get("name", "unknown"), "reason": "pushups_knee_conflicts_with_pushups_classic", "stage": "pushup_conflict"})
                continue
            if ex_obj.id == "pushups_classic" and any(get_exercise(n) and get_exercise(n).id == "pushups_knee" for n in used_names_global):
                if _diag_rejections is not None:
                    _diag_rejections.append({"exercise": ex.get("name", "unknown"), "reason": "pushups_classic_conflicts_with_pushups_knee", "stage": "pushup_conflict"})
                continue
        if not _exercise_allowed(ex["name"], equipment, avoid_exercises, blocked_contraindications=blocked_contraindications):
            if _diag_rejections is not None:
                req = _exercise_equipment_en(ex["name"])
                missing = None
                if req is not None:
                    missing = sorted(req - equipment) if equipment else sorted(req)
                contra = None
                if blocked_contraindications:
                    ex_c = get_exercise(ex["name"])
                    if ex_c and (set(getattr(ex_c, "contraindications", []) or []) & blocked_contraindications):
                        contra = sorted(set(getattr(ex_c, "contraindications", []) or []) & blocked_contraindications)
                _diag_rejections.append({
                    "exercise": ex.get("name", "unknown"),
                    "reason": "equipment_or_avoid_or_contraindication",
                    "stage": "exercise_allowed",
                    "missing_equipment": missing,
                    "contraindications": contra,
                })
            continue
        if ex_obj.type == "cardio" or (
            "plyometric" in (getattr(ex_obj, "tags", None) or [])
            and not _should_include_plyometrics(goal_category)
        ):
            if _diag_rejections is not None:
                _diag_rejections.append({"exercise": ex.get("name", "unknown"), "reason": "cardio_or_plyometric_not_allowed", "stage": "type_tag_check"})
            continue
        if is_minor and _is_explosive_exercise(ex_obj):
            if _diag_rejections is not None:
                _diag_rejections.append({"exercise": ex.get("name", "unknown"), "reason": "explosive_exercise_minor_restriction", "stage": "minor_restriction"})
            continue
        if not _level_allowed(ex_obj.level, training_level):
            if _diag_rejections is not None:
                _diag_rejections.append({"exercise": ex.get("name", "unknown"), "reason": f"level_not_allowed:{ex_obj.level}", "stage": "level_check"})
            continue
        if pattern != "isolation" and ex_obj.movement_pattern != pattern:
            if _diag_rejections is not None:
                _diag_rejections.append({"exercise": ex.get("name", "unknown"), "reason": f"pattern_mismatch:expected={pattern},actual={ex_obj.movement_pattern}", "stage": "pattern_check"})
            continue
        if kind == "isolation" and ex_obj.type != "isolation":
            if _diag_rejections is not None:
                _diag_rejections.append({"exercise": ex.get("name", "unknown"), "reason": "kind_mismatch:expected=isolation", "stage": "kind_check"})
            continue
        if kind == "compound" and ex_obj.type != "compound":
            if _diag_rejections is not None:
                _diag_rejections.append({"exercise": ex.get("name", "unknown"), "reason": "kind_mismatch:expected=compound", "stage": "kind_check"})
            continue
        if ex_obj.id == "front_raise":
            shoulder_isos = {"lateral_raise", "rear_delt_fly", "face_pull"}
            if session_isolation_ids and (session_isolation_ids & shoulder_isos):
                if _diag_rejections is not None:
                    _diag_rejections.append({"exercise": ex.get("name", "unknown"), "reason": "front_raise_conflicts_with_shoulder_isolation", "stage": "front_raise_check"})
                continue
        if ex_obj.type != "isolation":
            if used_patterns_in_session.get(ex_obj.movement_pattern, 0) >= 2:
                if _diag_rejections is not None:
                    _diag_rejections.append({"exercise": ex.get("name", "unknown"), "reason": f"pattern_limit_reached:{ex_obj.movement_pattern}", "stage": "pattern_limit"})
                continue
        pm = ex_obj.primary_muscles[0] if ex_obj.primary_muscles else ""
        pm_limit = 3 if (kind == "isolation" or ex_obj.type == "isolation") else 2
        if used_primary_muscles_in_session.get(pm, 0) >= pm_limit:
            if _diag_rejections is not None:
                _diag_rejections.append({"exercise": ex.get("name", "unknown"), "reason": f"primary_muscle_limit_reached:{pm}", "stage": "muscle_limit"})
            continue
        fam = getattr(ex_obj, "family", None)
        if fam and fam in used_families_in_session:
            if _diag_rejections is not None:
                _diag_rejections.append({"exercise": ex.get("name", "unknown"), "reason": f"family_conflict:{fam}", "stage": "family_check"})
            continue
        if ex_obj.type == "isolation" and volume_sets is not None:
            is_beg = str(training_level or "").strip().casefold() in {"początkujący", "beginner"}
            if ex_obj.id not in ("face_pull", "rear_delt_fly", "band_pull_apart"):
                sg = _volume_subgroup(ex_obj.primary_muscles)
                if sg and sg in VOLUME_TARGETS_INTERMEDIATE:
                    base_h = VOLUME_TARGETS_INTERMEDIATE[sg][1] * (0.7 if is_beg else 1.0)
                    max_al = base_h * 1.25
                    est_s = slot_sets or 3
                    if is_beg:
                        est_s = min(est_s, 3)
                        if "calves" in (ex_obj.primary_muscles or []):
                            est_s = min(est_s, 2)
                    if volume_sets.get(sg, 0) + est_s > max_al:
                        if _diag_rejections is not None:
                            _diag_rejections.append({"exercise": ex.get("name", "unknown"), "reason": f"volume_limit_exceeded:{sg}", "stage": "volume_check"})
                        continue
        out.append(ex)
    if (
        pattern in ("squat", "hinge")
        and ("gym" in equipment or "dumbbell" in equipment)
        and goal_category != "explosiveness"
    ):
        weighted = [
            ex for ex in out
            if get_exercise(ex.get("exercise_id", ex["name"]))
            and get_exercise(ex.get("exercise_id", ex["name"])).equipment != ["bodyweight"]
        ]
        if weighted:
            if _diag_rejections is not None:
                for ex in out:
                    if ex not in weighted:
                        ex_obj2 = get_exercise(ex.get("exercise_id", ex["name"]))
                        _diag_rejections.append({"exercise": ex.get("name", "unknown"), "reason": "bodyweight_excluded_for_weighted_pattern", "stage": "weighted_filter"})
            return weighted
    return out


def _find_alternative_for_group(
    group: str,
    pool: dict[str, list[dict[str, Any]]],
    equipment: set[str],
    avoid_exercises: list[str],
    training_level: str | None,
    used_names_session: set[str],
    used_patterns_in_session: dict[str, int],
    used_primary_muscles_in_session: dict[str, int],
    used_families_in_session: set[str],
    exclude_names: set[str] | None,
    has_equipment_preset: bool,
    session_isolation_ids: set[str] | None,
    slot_pattern: str | None = None,
    used_names_global: set[str] | None = None,
    slot_kind: str | None = None,
    goal_category: str = "other",
    blocked_contraindications: set[str] | None = None,
) -> dict[str, Any] | None:
    """Znajdź alternatywne ćwiczenie dla tej samej grupy mięśniowej z pool,
    pomijając ćwiczenia już użyte w tej sesji i w used_names_global.

    Używane jako fallback gdy _fill_slot zwraca None na powtarzanym
    szablonie (full_body_3)  -  szuka innego ćwiczenia dla tej samej partii
    zamiast po prostu pominąć slot.
    """
    exclude_names = exclude_names or set()
    for ex in pool.get(group, []):
        ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
        if ex_obj is None:
            continue
        if ex["name"] in used_names_session or ex["name"] in exclude_names:
            continue
        # Dla powtarzanych szablonów nie blokuj po used_names_global  - 
        # szukamy innego ćwiczenia dla tej samej partii, nie powtórzenia
        # tego samego.
        if used_names_global and ex["name"] in used_names_global:
            continue
        # R9: nie łącz pompek klasycznych z kolanymi w jednym tygodniu
        if used_names_global:
            if ex_obj.id == "pushups_knee" and any(
                get_exercise(n) and get_exercise(n).id == "pushups_classic"
                for n in used_names_global
            ):
                continue
            if ex_obj.id == "pushups_classic" and any(
                get_exercise(n) and get_exercise(n).id == "pushups_knee"
                for n in used_names_global
            ):
                continue
        if slot_pattern and ex_obj.movement_pattern != slot_pattern:
            continue
        if not _exercise_allowed(ex["name"], equipment, avoid_exercises, blocked_contraindications=blocked_contraindications):
            continue
        if ex_obj.type == "cardio" or (
            "plyometric" in (getattr(ex_obj, "tags", None) or [])
            and not _should_include_plyometrics(goal_category)
        ):
            continue
        if not _level_allowed(ex_obj.level, training_level):
            continue
        if slot_kind == "isolation" and ex_obj.type != "isolation":
            continue
        if slot_kind == "compound" and ex_obj.type != "compound":
            continue
        if ex_obj.id == "front_raise":
            shoulder_isos = {"lateral_raise", "rear_delt_fly", "face_pull"}
            if session_isolation_ids and (session_isolation_ids & shoulder_isos):
                continue
        if ex_obj.type != "isolation":
            if used_patterns_in_session.get(ex_obj.movement_pattern, 0) >= 2:
                continue
        pm = ex_obj.primary_muscles[0] if ex_obj.primary_muscles else ""
        pm_limit = 3 if (slot_kind == "isolation" or ex_obj.type == "isolation") else 2
        if used_primary_muscles_in_session.get(pm, 0) >= pm_limit:
            continue
        fam = getattr(ex_obj, "family", None)
        if fam and fam in used_families_in_session:
            continue
        return ex
    return None


def _fill_slot(
    slot: dict[str, Any],
    pool: dict[str, list[dict[str, Any]]],
    equipment: set[str],
    avoid_exercises: list[str],
    training_level: str | None,
    used_names: set[str],
    used_patterns_in_session: dict[str, int],
    used_primary_muscles_in_session: dict[str, int],
    used_families_in_session: set[str],
    exclude_names: set[str] | None,
    has_equipment_preset: bool,
    session_isolation_ids: set[str] | None = None,
    session_focus: str | None = None,
    used_names_global: set[str] | None = None,
    weekly_pattern_muscle_usage: dict[tuple[str, str], int] | None = None,
    volume_sets: dict[str, int] | None = None,
    secondary_volume: dict[str, float] | None = None,
    allocated_by_muscle: dict[str, int] | None = None,
    ceiling_by_muscle: dict[str, int] | None = None,
    weekly_remaining: dict[str, int] | None = None,
    priority_scores: dict[str, int] | None = None,
    goal_category: str = "other",
    is_repeat_template: bool = False,
    is_minor: bool = False,
    blocked_contraindications: set[str] | None = None,
    continuity_keys: set[str] | None = None,
    _rejection_log: list[dict[str, Any]] | None = None,
    _diag_day_name: str | None = None,
    _diag_slot_idx: int | None = None,
) -> dict[str, Any] | None:
    prefer_ids = slot.get("prefer_ids") or []
    pattern = slot["pattern"]
    group = slot["group"]
    kind = slot.get("kind")
    fallback_pattern = slot.get("fallback_pattern")

    blocked_in_session: set[str] = set()
    if session_focus not in ("upper_a", "upper_b", "pull"):
        blocked_in_session.update({"rear_delt_fly", "face_pull"})

    # Śledzenie odrzuconych kandydatów tylko gdy diagnostyka aktywna.
    _diag_rejections: list[dict[str, Any]] = _rejection_log if _rejection_log is not None else []

    candidates = _filter_candidates_for_pattern(
        pool.get(group, []), pattern, kind, equipment, avoid_exercises, training_level,
        used_names, used_patterns_in_session, used_primary_muscles_in_session,
        used_families_in_session, exclude_names, blocked_in_session,
        used_names_global, session_isolation_ids, volume_sets, slot.get("sets"),
        goal_category,
        is_minor=is_minor,
        blocked_contraindications=blocked_contraindications,
        _diag_rejections=_diag_rejections,
    )

    # R28: przy sprzęcie obciążeniowym nie podawaj bodyweight w squat/hinge,

    # R28: przy sprzęcie obciążeniowym nie podawaj bodyweight w squat/hinge,
    # jeśli w grupie zostały tylko ćwiczenia własnym ciałem - poszukaj w innych grupach.
    if (
        pattern in ("hinge", "squat")
        and kind == "compound"
        and has_equipment_preset
        and candidates
        and all(_is_bodyweight(ex) for ex in candidates)
    ):
        candidates = []

    if not candidates and pattern in ("hinge", "squat", "lunge", "horizontal_pull", "vertical_pull", "horizontal_push", "vertical_push"):
        other_pool = []
        for og, exs in pool.items():
            if og != group:
                other_pool.extend(exs)
        candidates = _filter_candidates_for_pattern(
            other_pool, pattern, kind, equipment, avoid_exercises, training_level,
            used_names, used_patterns_in_session, used_primary_muscles_in_session,
            used_families_in_session, exclude_names, blocked_in_session,
            used_names_global, session_isolation_ids, volume_sets, slot.get("sets"),
            goal_category,
            is_minor=is_minor,
            blocked_contraindications=blocked_contraindications,
            _diag_rejections=_diag_rejections,
        )

    if not candidates and fallback_pattern:
        candidates = _filter_candidates_for_pattern(
            pool.get(group, []), fallback_pattern, kind, equipment, avoid_exercises, training_level,
            used_names, used_patterns_in_session, used_primary_muscles_in_session,
            used_families_in_session, exclude_names, blocked_in_session,
            used_names_global, session_isolation_ids, volume_sets, slot.get("sets"),
            goal_category,
            is_minor=is_minor,
            blocked_contraindications=blocked_contraindications,
            _diag_rejections=_diag_rejections,
        )
        if not candidates:
            other_pool = []
            for og, exs in pool.items():
                if og != group:
                    other_pool.extend(exs)
            candidates = _filter_candidates_for_pattern(
                other_pool, fallback_pattern, kind, equipment, avoid_exercises, training_level,
                used_names, used_patterns_in_session, used_primary_muscles_in_session,
                used_families_in_session, exclude_names, blocked_in_session,
                used_names_global, session_isolation_ids, volume_sets, slot.get("sets"),
                goal_category,
            blocked_contraindications=blocked_contraindications,
            _diag_rejections=_diag_rejections,
        )

    # R24: Masa własna bez sprzętu ciągnącego
    # Superman i prone_cobra to ćwiczenia posturalne (prostowniki grzbietu),
    # nie ćwiczenia ciągające. Nie podstawiaj ich w miejsce wiosłowania ani
    # podciągania -_slot pozostaje niewypełniony i ograniczenie jest zgłaszane
    # w diagnostyce (już wyżej w build_split_plan).
    if not candidates and pattern in ("horizontal_pull", "vertical_pull"):
        _ranking = [
            {
                "exercise_id": e.get("exercise_id"),
                "exercise_name": e.get("name"),
                "rank_position": i,
            }
            for i, e in enumerate(candidates)
        ]
        record_slot_selection(
            day=_diag_day_name,
            slot_idx=_diag_slot_idx,
            pattern=pattern,
            group=group,
            kind=kind,
            candidates_total=0,
            chosen=None,
            rejections=list(_diag_rejections),
            ranking=_ranking,
            slot_sets=slot.get("sets"),
            fallback_used=bool(fallback_pattern),
            is_repeat_template=is_repeat_template,
        )
        return None

    if not candidates and prefer_ids:
        for pid in prefer_ids:
            for og, exs in pool.items():
                for ex in exs:
                    ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
                    if ex_obj and ex_obj.id == pid and _exercise_allowed(ex["name"], equipment, avoid_exercises, blocked_contraindications=blocked_contraindications):
                        if ex["name"] not in used_names and ex["name"] not in (exclude_names or set()):
                            if _level_allowed(ex_obj.level, training_level):
                                _ranking = [
                                    {
                                        "exercise_id": e.get("exercise_id"),
                                        "exercise_name": e.get("name"),
                                        "rank_position": i,
                                    }
                                    for i, e in enumerate(candidates)
                                ]
                                record_slot_selection(
                                    day=_diag_day_name,
                                    slot_idx=_diag_slot_idx,
                                    pattern=pattern,
                                    group=group,
                                    kind=kind,
                                    candidates_total=len(candidates),
                                    chosen=ex,
                                    rejections=list(_diag_rejections),
                                    ranking=_ranking,
                                    slot_sets=slot.get("sets"),
                                    fallback_used=bool(fallback_pattern),
                                    is_repeat_template=is_repeat_template,
                                )
                                return ex

    if not candidates:
        # --- Diagnostyka: slot niewypełniony ---
        _ranking = [
            {
                "exercise_id": ex.get("exercise_id"),
                "exercise_name": ex.get("name"),
                "rank_position": i,
            }
            for i, ex in enumerate(candidates)
        ]
        record_slot_selection(
            day=_diag_day_name,
            slot_idx=_diag_slot_idx,
            pattern=pattern,
            group=group,
            kind=kind,
            candidates_total=0,
            chosen=None,
            rejections=list(_diag_rejections),
            ranking=_ranking,
            slot_sets=slot.get("sets"),
            fallback_used=bool(fallback_pattern),
            is_repeat_template=is_repeat_template,
        )
        return None

    if prefer_ids:
        for pid in prefer_ids:
            for ex in candidates:
                ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
                if ex_obj and ex_obj.id == pid:
                    if (
                        is_repeat_template
                        and used_names_global
                        and ex["name"] in used_names_global
                        and not slot.get("calf_slot")
                    ):
                        # Powtórzony szablon (full_body_3): nie podstawiaj innego
                        # ćwiczenia w miejsce powtórzonego staple'a (zaburzyłoby to
                        # bilans pchnięcia/ciągnięcia)  -  upuść_slot.
                        _ranking = [
                            {
                                "exercise_id": e.get("exercise_id"),
                                "exercise_name": e.get("name"),
                                "rank_position": i,
                            }
                            for i, e in enumerate(candidates)
                        ]
                        record_slot_selection(
                            day=_diag_day_name,
                            slot_idx=_diag_slot_idx,
                            pattern=pattern,
                            group=group,
                            kind=kind,
                            candidates_total=len(candidates),
                            chosen=None,
                            rejections=list(_diag_rejections),
                            ranking=_ranking,
                            slot_sets=slot.get("sets"),
                            fallback_used=bool(fallback_pattern),
                            is_repeat_template=is_repeat_template,
                        )
                        return None
                    _ranking = [
                        {
                            "exercise_id": e.get("exercise_id"),
                            "exercise_name": e.get("name"),
                            "rank_position": i,
                        }
                        for i, e in enumerate(candidates)
                    ]
                    record_slot_selection(
                        day=_diag_day_name,
                        slot_idx=_diag_slot_idx,
                        pattern=pattern,
                        group=group,
                        kind=kind,
                        candidates_total=len(candidates),
                        chosen=ex,
                        rejections=list(_diag_rejections),
                        ranking=_ranking,
                        slot_sets=slot.get("sets"),
                        fallback_used=bool(fallback_pattern),
                        is_repeat_template=is_repeat_template,
                    )
                    return ex
            # Sprawdź prefer_ids w innych grupach dla dopasowania sprzętu (np. hammer_curl gdy brak maszyny do leg_curl)
            for og, exs in pool.items():
                if og == group:
                    continue
                for ex in exs:
                    ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
                    if ex_obj and ex_obj.id == pid and _exercise_allowed(ex["name"], equipment, avoid_exercises, blocked_contraindications=blocked_contraindications):
                        if ex["name"] not in used_names and ex["name"] not in (exclude_names or set()):
                            if _level_allowed(ex_obj.level, training_level):
                                _ranking = [
                                    {
                                        "exercise_id": e.get("exercise_id"),
                                        "exercise_name": e.get("name"),
                                        "rank_position": i,
                                    }
                                    for i, e in enumerate(candidates)
                                ]
                                record_slot_selection(
                                    day=_diag_day_name,
                                    slot_idx=_diag_slot_idx,
                                    pattern=pattern,
                                    group=group,
                                    kind=kind,
                                    candidates_total=len(candidates),
                                    chosen=ex,
                                    rejections=list(_diag_rejections),
                                    ranking=_ranking,
                                    slot_sets=slot.get("sets"),
                                    fallback_used=bool(fallback_pattern),
                                    is_repeat_template=is_repeat_template,
                                )
                                return ex

    if has_equipment_preset:
        with_eq = [ex for ex in candidates if not _is_bodyweight(ex)]
        if with_eq:
            candidates = with_eq

    candidates.sort(
        key=lambda ex: _slot_rank_key(
            (ex_obj := get_exercise(ex.get("exercise_id", ex["name"]))),
            priority_scores,
            used_names_global,
            weekly_pattern_muscle_usage,
            pattern,
            ex_obj.primary_muscles[0] if ex_obj and ex_obj.primary_muscles else "",
            volume_sets,
            secondary_volume,
            allocated_by_muscle,
            ceiling_by_muscle,
            weekly_remaining,
            goal_category,
            continuity_keys=continuity_keys,
        )
    )
    if goal_category == "explosiveness" and candidates:
        # Aktywnie priorytetyzuj istniejące ćwiczenia eksplozywne (box jumps,
        # kettlebell swing, clean and press) przed pozostałymi kandydatami.
        # Ćwiczenie trafia do slota tylko gdy dopuszcza je sprzęt i poziom
        # (_exercise_allowed, _level_allowed w _filter_candidates_for_pattern).
        # Wewnątrz grupy zachowuje się porządek jakościowy ustalony powyżej.
        ranked_objs = {
            ex["name"]: get_exercise(ex.get("exercise_id", ex["name"]))
            for ex in candidates
        }
        explosive_names = {
            name for name, obj in ranked_objs.items()
            if obj is not None and _is_explosive_exercise(obj)
        }
        candidates = (
            [ex for ex in candidates if ex["name"] in explosive_names]
            + [ex for ex in candidates if ex["name"] not in explosive_names]
        )
    if goal_category == "strength" and candidates:
        # Priorytetyzuj ćwiczenia złożone przed izolacjami dla celu siły.
        # Siła rozwija się najlepiej na ciężkich, wielostawowych wzorcach;
        # izolacje pozostają jako uzupełnienie, nie dominują planu.
        # Wewnątrz każdej grupy zachowuje się porządek jakościowy (selection_rank).
        ranked_objs = {
            ex["name"]: get_exercise(ex.get("exercise_id", ex["name"]))
            for ex in candidates
        }
        compound_names = {
            name for name, obj in ranked_objs.items()
            if obj is not None and obj.type == "compound"
        }
        candidates = (
            [ex for ex in candidates if ex["name"] in compound_names]
            + [ex for ex in candidates if ex["name"] not in compound_names]
        )
    # --- Diagnostyka: wybór ćwiczenia na slocie ---
    _chosen = candidates[0] if candidates else None
    _ranking = [
        {
            "exercise_id": ex.get("exercise_id"),
            "exercise_name": ex.get("name"),
            "rank_position": i,
        }
        for i, ex in enumerate(candidates)
    ]
    record_slot_selection(
        day=_diag_day_name,
        slot_idx=_diag_slot_idx,
        pattern=pattern,
        group=group,
        kind=kind,
        candidates_total=len(candidates),
        chosen=_chosen,
        rejections=list(_diag_rejections),
        ranking=_ranking,
        slot_sets=slot.get("sets"),
        fallback_used=bool(fallback_pattern),
        is_repeat_template=is_repeat_template,
    )
    return _chosen


def _bodyweight_fallback(
    group: str,
    pool: dict[str, list[dict[str, Any]]],
    equipment: set[str],
    avoid_exercises: list[str],
    training_level: str | None,
    used_names: set[str],
    used_patterns_in_session: dict[str, int],
    used_primary_muscles_in_session: dict[str, int],
    used_families_in_session: set[str],
    exclude_names: set[str] | None,
    has_equipment_preset: bool,
    slot_pattern: str | None = None,
    used_names_global: set[str] | None = None,
    blocked_contraindications: set[str] | None = None,
) -> dict[str, Any] | None:
    """Dla masy własnej: szuka ćwiczenia tej samej grupy mięśniowej z innego
    wzorca ruchu, gdy slot nie został obsadzony."""
    exclude_names = exclude_names or set()
    for ex in pool.get(group, []):
        ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
        if ex_obj is None:
            continue
        if ex["name"] in used_names or ex["name"] in exclude_names:
            continue
        # R9: nie łącz pompek klasycznych z kolanymi w jednym tygodniu
        if used_names_global:
            if ex_obj.id == "pushups_knee" and any(get_exercise(n) and get_exercise(n).id == "pushups_classic" for n in used_names_global):
                continue
            if ex_obj.id == "pushups_classic" and any(get_exercise(n) and get_exercise(n).id == "pushups_knee" for n in used_names_global):
                continue
        # R4: respektuj wzorzec ruchu slotu.
        if slot_pattern and ex_obj.movement_pattern != slot_pattern:
            continue
        if not _exercise_allowed(ex["name"], equipment, avoid_exercises, blocked_contraindications=blocked_contraindications):
            continue
        if ex_obj.type == "cardio" or "plyometric" in (getattr(ex_obj, "tags", None) or []):
            continue
        if not _level_allowed(ex_obj.level, training_level):
            continue
        pm = ex_obj.primary_muscles[0] if ex_obj.primary_muscles else ""
        if used_primary_muscles_in_session.get(pm, 0) >= 2:
            continue
        fam = getattr(ex_obj, "family", None)
        if fam and fam in used_families_in_session:
            continue
        return ex
    return None


_ISOLATION_CANDIDATES: dict[str, list[str]] = {
    "chest": ["cable_crossover", "pec_deck"],
    "side_delts": ["lateral_raise"],
    "biceps": ["cable_curl", "hammer_curl", "barbell_curl"],
    "triceps": ["triceps_pushdown"],
    "quads": ["leg_extension"],
    "hamstrings": ["leg_curl"],
    "calves": ["standing_calf_raise"],
    "back": ["face_pull", "rear_delt_fly"],
}


def _add_isolation_if_needed(
    days: list[dict],
    pool: dict[str, list[dict[str, Any]]],
    equipment: set[str],
    avoid_exercises: list[str],
    training_level: str | None,
    used_names_global: set[str],
    has_equipment_preset: bool,
    volume_sets: dict[str, int],
    weekly_sets: dict[str, int],
    weekly_sessions: dict[str, int],
    diagnostics: list[str],
) -> None:
    """Jeśli objętość grupy mięśniowej poniżej minimum (tylko intermediate),
    dokup ćwiczenie izolujące do sesji upper lub push (limit 7 upper, 6 push)."""
    if training_level in (None, "początkujący", "beginner"):
        return

    for muscle, (low, high) in VOLUME_TARGETS_INTERMEDIATE.items():
        actual = volume_sets.get(muscle, 0)
        if actual >= low:
            continue
        _try_add_isolation(
            muscle, days, pool, equipment, avoid_exercises,
            training_level, used_names_global, volume_sets, weekly_sets,
        )


def _try_add_isolation(
    muscle: str,
    days: list[dict],
    pool: dict[str, list[dict[str, Any]]],
    equipment: set[str],
    avoid_exercises: list[str],
    training_level: str | None,
    used_names_global: set[str],
    volume_sets: dict[str, int],
    weekly_sets: dict[str, int],
    goal_category: str = "other",
    is_minor: bool = False,
) -> None:
    """Próbuje dodać jedno ćwiczenie izolujące dla grupy do pierwszej sesji z miejscem."""
    for ex_id in _ISOLATION_CANDIDATES.get(muscle, []):
        ex = get_exercise(ex_id)
        if ex is None:
            continue
        if not _exercise_allowed(ex.name_pl, equipment, avoid_exercises):
            continue
        if not _level_allowed(ex.level, training_level):
            continue
        if ex.name_pl in used_names_global:
            continue
        target_pm = ex.primary_muscles[0] if ex.primary_muscles else ""
        for day in days:
            if day["day_type"] == "rest":
                continue
            focus = day["workout"]["focus"]
            # Klatka dodajemy tylko do push, pozostałe grupy do upper.
            if muscle == "chest" and focus != "push":
                continue
            if muscle != "chest" and focus not in ("upper_a", "upper_b"):
                continue
            exercises = day["workout"]["exercises"]
            limit = 6 if focus == "push" else 7
            if len(exercises) >= limit:
                continue
            pm_count: dict[str, int] = {}
            fam_set: set[str] = set()
            for e in exercises:
                eo = get_exercise(e.get("exercise_id", e["name"]))
                if eo is None:
                    continue
                p = eo.primary_muscles[0] if eo.primary_muscles else ""
                pm_count[p] = pm_count.get(p, 0) + 1
                f = getattr(eo, "family", None)
                if f:
                    fam_set.add(f)
            if pm_count.get(target_pm, 0) >= 2:
                continue
            fam = getattr(ex, "family", None)
            if fam and fam in fam_set:
                continue
            exercises.append({
                "exercise_id": ex.id,
                "name": ex.name_pl,
                "sets": _parse_sets(ex.sets_range, False),
                "reps": _goal_reps_string(goal_category, ex),
                "how_to": "",
                "alternatives": [],
                **({"effort": "submaximal"} if is_minor else {}),
            })
            used_names_global.add(ex.name_pl)
            sets_val = _parse_sets(ex.sets_range, False)
            group = _summary_group(ex.primary_muscles) if ex.primary_muscles else ""
            if group in weekly_sets:
                weekly_sets[group] += sets_val
            return  # Only one exercise per muscle group


def _ensure_bodyweight_minimums(
    days: list[dict],
    pool: dict[str, list[dict[str, Any]]],
    equipment: set[str],
    avoid_exercises: list[str],
    training_level: str | None,
    used_names_global: set[str],
    has_equipment_preset: bool,
    volume_sets: dict[str, int],
    weekly_sets: dict[str, int],
    diagnostics: list[str],
    goal_category: str = "other",
    is_minor: bool = False,
) -> None:
    """Dla użytkowników masy własnej gwarantuje w tygodniu co najmniej jedno
    ćwiczenie na plecy (superman, prone_ytw_raises, reverse_snow_angel),
    barki (pike_pushup, jeśli poziom pozwala) i triceps
    (pushups_narrow lub pushups_diamond_knee). Dodaje brakujące do dni z miejscem.

    Ćwiczenie nie powtarza się w sesji A i C, jeśli w bazie jest zamiennik
    (np. reverse_lunge zamiast drugiego bodyweight_squat, wall_sit,
    single_leg_glute_bridge). Pompki na kolanach tylko gdy nie ma klasycznych,
    i nie po klasycznych w tym samym tygodniu. Dodaje tygodniowo co najmniej
    jedno ćwiczenie ciągnące (australian_pullup tylko gdy użytkownik wskazał
    stół lub niski drążek, w pozostałych przypadkach superman i prone_ytw_raises).
    """
    if has_equipment_preset:
        return

    tl = (training_level or "").strip().casefold()
    beginner = tl in {"początkujący", "beginner"}

    back_candidates = []
    # Brak ćwiczeń pleców (lats/upper_back/mid_back/back/traps) dostępnych
    # wyłącznie własnym ciałem. Superman (lower_back), prone_ytw_raises i
    # reverse_snow_angel (rear_delts) to ćwiczenia posturalne/tył barku,
    # nie ciągnięcie pleców – nie można ich użyć jako substitute_back.
    shoulder_candidates = ["pike_pushup"] if not beginner else []
    triceps_candidates = ["pushups_narrow", "pushups_diamond_knee"]
    pull_candidates = ["australian_pullup"]

    # Sprawdź co już jest w tygodniu.
    week_groups: set[str] = set()
    week_has_classic_pushups = False
    week_has_knee_pushups = False
    week_has_real_pull = False
    for day in days:
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj is None:
                continue
            if ex_obj.id == "pushups_classic":
                week_has_classic_pushups = True
            if ex_obj.id == "pushups_knee":
                week_has_knee_pushups = True
            if ex_obj.primary_muscles:
                week_groups.add(_summary_group(ex_obj.primary_muscles))
            if ex_obj.movement_pattern in ("horizontal_pull", "vertical_pull"):
                week_has_real_pull = True

    missing_back = "plecy" not in week_groups
    missing_shoulder = "barki" not in week_groups and shoulder_candidates
    missing_triceps = "triceps" not in week_groups
    missing_pull = not week_has_real_pull  # ciągające to horizontal_pull/vertical_pull, nie posturalne

    if not (missing_back or missing_shoulder or missing_triceps or missing_pull):
        return

    # Dodaj brakujące ćwiczenia do dni z miejscem (maksymalnie 5 ćwiczeń na sesję).
    for day in days:
        if day["day_type"] == "rest":
            continue
        exercises = day["workout"]["exercises"]
        if len(exercises) >= 6:
            continue
        # Śledź grupy i rodziny w tej sesji.
        pm_count: dict[str, int] = {}
        fam_set: set[str] = set()
        names_in_session: set[str] = set()
        for e in exercises:
            eo = get_exercise(e.get("exercise_id", e["name"]))
            if eo is None:
                continue
            p = eo.primary_muscles[0] if eo.primary_muscles else ""
            pm_count[p] = pm_count.get(p, 0) + 1
            f = getattr(eo, "family", None)
            if f:
                fam_set.add(f)
            names_in_session.add(eo.id)

        candidates: list[tuple[str, str]] = []  # (ex_id, target_group)
        if missing_back:
            for cid in back_candidates:
                candidates.append((cid, "plecy"))
        if missing_shoulder:
            for cid in shoulder_candidates:
                candidates.append((cid, "barki"))
        if missing_triceps:
            for cid in triceps_candidates:
                candidates.append((cid, "triceps"))
        if missing_pull:
            for cid in pull_candidates:
                candidates.append((cid, "plecy"))

        for ex_id, target_group in candidates:
            if len(exercises) >= 5:
                break
            ex = get_exercise(ex_id)
            if ex is None:
                continue
            if not _exercise_allowed(ex.name_pl, equipment, avoid_exercises):
                continue
            if not _level_allowed(ex.level, training_level):
                continue
            if ex.name_pl in used_names_global:
                continue
            # Nie powtarzaj ćwiczenia w A i C jeśli jest zamiennik.
            if ex_id in names_in_session:
                continue
            # Pompki na kolanach tylko gdy nie ma klasycznych w tym samym tygodniu.
            if ex.id == "pushups_knee" and week_has_classic_pushups:
                continue
            # Pompki klasyczne i na kolanach nie w tym samym tygodniu.
            if ex.id == "pushups_classic" and week_has_knee_pushups:
                continue
            if pm_count.get(target_group, 0) >= 2:
                continue
            fam = getattr(ex, "family", None)
            if fam and fam in fam_set:
                continue
            exercises.append({
                "exercise_id": ex.id,
                "name": ex.name_pl,
                "sets": _parse_sets(ex.sets_range, False),
                "reps": _goal_reps_string(goal_category, ex),
                "how_to": "",
                "alternatives": [],
                **({"effort": "submaximal"} if is_minor else {}),
            })
            used_names_global.add(ex.name_pl)
            names_in_session.add(ex.id)
            pm = ex.primary_muscles[0] if ex.primary_muscles else ""
            pm_count[pm] = pm_count.get(pm, 0) + 1
            if fam:
                fam_set.add(fam)
            sets_val = _parse_sets(ex.sets_range, False)
            subgroup = _volume_subgroup(ex.primary_muscles)
            if subgroup and subgroup in volume_sets:
                volume_sets[subgroup] += sets_val
            if target_group in weekly_sets:
                weekly_sets[target_group] += sets_val
            if target_group == "plecy":
                missing_back = False
                missing_pull = False
            elif target_group == "barki":
                missing_shoulder = False
            elif target_group == "triceps":
                missing_triceps = False

    # Dla dni full_body/legs użytkownika masy własnej: upewnij się, że jest squat lub hinge.
    if not has_equipment_preset:
        for day in days:
            if day["day_type"] == "rest":
                continue
            focus = day["workout"]["focus"]
            if "full_body" not in focus and "legs" not in focus:
                continue
            exercises = day["workout"]["exercises"]
            has_squat_hinge = any(
                (get_exercise(e.get("exercise_id", e["name"])) or type("X", (), {"movement_pattern": ""})()).movement_pattern
                in ("squat", "hinge")
                for e in exercises
            )
            if has_squat_hinge or len(exercises) >= 6:
                continue
            for ex_id in ("bodyweight_squat", "bodyweight_good_morning"):
                if len(exercises) >= 6:
                    break
                ex = get_exercise(ex_id)
                if ex is None:
                    continue
                if not _exercise_allowed(ex.name_pl, equipment, avoid_exercises):
                    continue
                if not _level_allowed(ex.level, training_level):
                    continue
                exercises.append({
                    "exercise_id": ex.id,
                    "name": ex.name_pl,
                    "sets": _parse_sets(ex.sets_range, False),
                    "reps": _goal_reps_string(goal_category, ex),
                    "how_to": "",
                    "alternatives": [],
                    **({"effort": "submaximal"} if is_minor else {}),
                })
                used_names_global.add(ex.name_pl)
                sets_val = _parse_sets(ex.sets_range, False)
                subgroup = _volume_subgroup(ex.primary_muscles)
                if subgroup and subgroup in volume_sets:
                    volume_sets[subgroup] += sets_val
                tg = _summary_group(ex.primary_muscles)
                if tg in weekly_sets:
                    weekly_sets[tg] += sets_val
                break


def _ensure_beginner_full_body_rules(
    days: list[dict],
    pool: dict[str, list[dict[str, Any]]],
    equipment: set[str],
    avoid_exercises: list[str],
    training_level: str | None,
    used_names_global: set[str],
    has_equipment_preset: bool,
    volume_sets: dict[str, int],
    weekly_sets: dict[str, int],
    weekly_plan: Any | None = None,
    is_minor: bool = False,
    goal_category: str = "other",
    blocked_contraindications: set[str] | None = None,
    day_equipment_map: dict[str, set[str]] | None = None,
) -> None:
    """Początkujący full body: co najmniej jedno vertical_push w tygodniu,
    nie więcej niż dwa wyciskania poziome w tygodniu, rotacja wzorców zamiast
    drugiego wyciskania na płaskiej ławce. Co najmniej jedno ćwiczenie na
    triceps lub biceps (izolacja w jednej z sesji), jeśli sesja ma <5 ćwiczeń."""
    tl = (training_level or "").strip().casefold()
    if tl not in {"początkujący", "beginner"}:
        return

    week_has_vertical_push = False
    week_has_vertical_pull = False
    week_push_count = 0
    week_pull_count = 0
    for day in days:
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj is None:
                continue
            mp = ex_obj.movement_pattern
            if mp in ("horizontal_push", "vertical_push"):
                week_push_count += 1
                if mp == "vertical_push":
                    week_has_vertical_push = True
            elif mp in ("horizontal_pull", "vertical_pull"):
                week_pull_count += 1
                if mp == "vertical_pull":
                    week_has_vertical_pull = True

    # Ocenić ciągnięcie niezależnie od objętości popychania.
    # Jeśli w tygodniu nie ma żadnego ćwiczenia ciągającego, uzupełnij je  - 
    # bez względu na liczbę wyciskanić.
    if week_pull_count == 0:
        for day in days:
            if day["day_type"] == "rest":
                continue
            if "full_body" not in day["workout"]["focus"]:
                continue
            exercises = day["workout"]["exercises"]
            if len(exercises) >= 5:
                continue
            pm_count: dict[str, int] = {}
            for e in exercises:
                eo = get_exercise(e.get("exercise_id", e["name"]))
                if eo is None:
                    continue
                p = eo.primary_muscles[0] if eo.primary_muscles else ""
                pm_count[p] = pm_count.get(p, 0) + 1
            if pm_count.get("lats", 0) >= 1:
                continue
            day_eq = (day_equipment_map or {}).get(day["day"], equipment)
            for ex_id in ("one_arm_dumbbell_row", "lat_pulldown", "pullup_wide", "seated_cable_row"):
                ex = get_exercise(ex_id)
                if ex is None:
                    continue
                if not _exercise_allowed(ex.name_pl, day_eq, avoid_exercises, blocked_contraindications=blocked_contraindications):
                    continue
                if not _level_allowed(ex.level, training_level):
                    continue
                if ex.name_pl in used_names_global:
                    continue
                exercises.append({
                    "exercise_id": ex.id,
                    "name": ex.name_pl,
                    "effort": "submaximal",
                    "sets": _parse_sets(ex.sets_range, False),
                    "reps": _goal_reps_string(goal_category, ex),
                    "how_to": "",
                    "alternatives": [],
                })
                used_names_global.add(ex.name_pl)
                sets_val = _parse_sets(ex.sets_range, False)
                subgroup = _volume_subgroup(ex.primary_muscles)
                if weekly_plan is not None and subgroup and subgroup in volume_sets:
                    _wk = remaining_weekly(weekly_plan, subgroup)
                    if _wk <= 0:
                        continue
                    sets_val = min(sets_val, _wk)
                    if sets_val <= 0:
                        continue
                if subgroup and subgroup in volume_sets:
                    volume_sets[subgroup] += sets_val
                tg = _summary_group(ex.primary_muscles)
                if tg in weekly_sets:
                    weekly_sets[tg] += sets_val
                if weekly_plan is not None and subgroup and subgroup in volume_sets:
                    record_sets(weekly_plan, day["day"], subgroup, sets_val)
                break
        # Po uzupełnieniu ciągnięcia, nie dokładaj już wyciskania.
        return

    # Upewnij się, że w tygodniu jest choć jedna izolacja na triceps (jeśli sesja ma miejsce).
    week_has_triceps = False
    for day in days:
        if day["day_type"] == "rest":
            continue
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj and _volume_subgroup(ex_obj.primary_muscles) == "triceps":
                week_has_triceps = True
                break
        if week_has_triceps:
            break

    if not week_has_triceps:
        for day in days:
            if day["day_type"] == "rest":
                continue
            exercises = day["workout"]["exercises"]
            if len(exercises) >= 6:
                continue
            pm_count: dict[str, int] = {}
            for e in exercises:
                eo = get_exercise(e.get("exercise_id", e["name"]))
                if eo is None:
                    continue
                p = eo.primary_muscles[0] if eo.primary_muscles else ""
                pm_count[p] = pm_count.get(p, 0) + 1
            if pm_count.get("triceps", 0) >= 1:
                continue
            day_eq = (day_equipment_map or {}).get(day["day"], equipment)
            for ex_id in ("triceps_pushdown", "band_pushdown", "dumbbell_overhead_extension"):
                ex = get_exercise(ex_id)
                if ex is None:
                    continue
                if not _exercise_allowed(ex.name_pl, day_eq, avoid_exercises, blocked_contraindications=blocked_contraindications):
                    continue
                if not _level_allowed(ex.level, training_level):
                    continue
                if ex.name_pl in used_names_global:
                    continue
                exercises.append({
                    "exercise_id": ex.id,
                    "name": ex.name_pl,
                    "effort": "submaximal",
                    "sets": _parse_sets(ex.sets_range, False),
                    "reps": _goal_reps_string(goal_category, ex),
                    "how_to": "",
                    "alternatives": [],
                })
                used_names_global.add(ex.name_pl)
                sets_val = _parse_sets(ex.sets_range, False)
                subgroup = _volume_subgroup(ex.primary_muscles)
                if weekly_plan is not None and subgroup and subgroup in volume_sets:
                    _wk = remaining_weekly(weekly_plan, subgroup)
                    if _wk <= 0:
                        continue
                    sets_val = min(sets_val, _wk)
                    if sets_val <= 0:
                        continue
                if subgroup and subgroup in volume_sets:
                    volume_sets[subgroup] += sets_val
                tg = _summary_group(ex.primary_muscles)
                if tg in weekly_sets:
                    weekly_sets[tg] += sets_val
                if weekly_plan is not None and subgroup and subgroup in volume_sets:
                    record_sets(weekly_plan, day["day"], subgroup, sets_val)
                break

    # Zapewnij vertical_pull, gdy użytkownik ma sprzęt do ciągnięcia pionowego,
    # ale tydzień go nie zawiera. Zastąp drugie horizontal_push (jeśli jest ich
    # ≥2 w tygodniu) zamiast bezmyślnie dodawać kolejne ćwiczenie — objętość i
    # czas treningu zostają niezmienione, a równowaga push/pull się poprawia.
    if not week_has_vertical_pull and (equipment & _PULL_EQUIPMENT_VERTICAL):
        for day in days:
            if day["day_type"] == "rest":
                continue
            if "full_body" not in day["workout"]["focus"]:
                continue
            exercises = day["workout"]["exercises"]
            day_eq = (day_equipment_map or {}).get(day["day"], equipment)
            replace_idx = None
            for i, e in enumerate(exercises):
                eo = get_exercise(e.get("exercise_id", e["name"]))
                if eo is None:
                    continue
                if eo.movement_pattern == "horizontal_push" and week_push_count >= 2:
                    replace_idx = i
                    break
            if replace_idx is None:
                continue
            for ex_id in ("lat_pulldown", "band_lat_pulldown"):
                ex = get_exercise(ex_id)
                if ex is None:
                    continue
                if not _exercise_allowed(ex.name_pl, day_eq, avoid_exercises, blocked_contraindications=blocked_contraindications):
                    continue
                if not _level_allowed(ex.level, training_level):
                    continue
                if ex.name_pl in used_names_global:
                    continue
                old = exercises[replace_idx]
                eo_old = get_exercise(old.get("exercise_id", old["name"]))
                old_subgroup = _volume_subgroup(eo_old.primary_muscles) if eo_old else None
                old_sets = _parse_sets(old.get("sets", 0), False)
                # Usuń stare serie z liczników przed wstawieniem nowego ćwiczenia.
                if old_subgroup:
                    volume_sets[old_subgroup] = volume_sets.get(old_subgroup, 0) - old_sets
                old_tg = _summary_group(eo_old.primary_muscles) if eo_old else None
                if old_tg and old_tg in weekly_sets:
                    weekly_sets[old_tg] -= old_sets
                if weekly_plan is not None and old_subgroup:
                    record_sets(weekly_plan, day["day"], old_subgroup, -old_sets)
                # Zachowaj liczbę serii zastępowanego ćwiczenia — objętość nie rośnie.
                sets_val = old_sets
                exercises[replace_idx] = {
                    "exercise_id": ex.id,
                    "name": ex.name_pl,
                    "effort": "submaximal",
                    "sets": sets_val,
                    "reps": _goal_reps_string(goal_category, ex),
                    "how_to": "",
                    "alternatives": [],
                }
                used_names_global.add(ex.name_pl)
                subgroup = _volume_subgroup(ex.primary_muscles)
                if subgroup:
                    volume_sets[subgroup] = volume_sets.get(subgroup, 0) + sets_val
                tg = _summary_group(ex.primary_muscles)
                if tg in weekly_sets:
                    weekly_sets[tg] += sets_val
                if weekly_plan is not None and subgroup:
                    record_sets(weekly_plan, day["day"], subgroup, sets_val)
                week_has_vertical_pull = True
                week_push_count -= 1
                break
            if week_has_vertical_pull:
                break

    # Nie dokładaj wyciskania na już obciążony popychający tydzień
    # (maksymalnie dwa wyciskania tygodniowo dla początkującego).
    if week_push_count >= 2:
        return


def _ensure_high_priority_coverage(
    days: list[dict],
    pool: dict[str, list[dict[str, Any]]],
    equipment: set[str],
    avoid_exercises: list[str],
    training_level: str | None,
    priority_scores: dict[str, int],
    volume_targets: dict[str, tuple[int, int]],
    ceiling_by_muscle: dict[str, int],
    allocated_by_muscle: dict[str, int],
    used_names_global: set[str],
    session_duration_minutes: int | None,
    exercise_limit: int,
    volume_sets: dict[str, int],
    secondary_volume: dict[str, float],
    weekly_sets: dict[str, int],
    is_minor: bool = False,
    goal_category: str = "other",
    weekly_plan: Any | None = None,
    blocked_contraindications: set[str] | None = None,
    day_equipment_map: dict[str, set[str]] | None = None,
) -> None:
    """Dodaje izolację dla wysokopriorytetowych mięśni bez bezpośredniej pracy,
    gdy w sesji jest czas i miejsce. Nie narusza sufitu objętości, limitu
    ćwiczeń na sesję ani limitu czasu.

    Rozróżnia pracę bezpośrednią (primary) od pomocniczej (secondary)  -  samo
    poboczne zaangażowanie mięśnia w ćwiczeniu złożonym nie liczy się jako
    bezpośrednia praca dla tej partii.

    Twardy sufit liczby ćwiczeń na sesję to exercise_limit (bez +1): priorytet
    nie może popchnąć sesji ponad dozwolony limit ćwiczeń.
    """
    tl = (training_level or "").strip().casefold()
    is_beginner = tl in {"początkujący", "beginner"}

    # Mapowanie jeden-do-wielu: etykieta polska (np. "barki", "nogi") -> lista podgrup.
    polish_to_volume_keys: dict[str, list[str]] = {}
    for _vk, _pl in _VOLUME_KEY_TO_POLISH.items():
        polish_to_volume_keys.setdefault(_pl, []).append(_vk)
    volume_key_to_polish = {k: v for k, v in _VOLUME_KEY_TO_POLISH.items()}

    day_info: dict[str, dict] = {}
    for day in days:
        if day["day_type"] == "rest":
            continue
        dn = day["day"]
        day_info[dn] = {
            "count": len(day["workout"]["exercises"]),
            "minutes": day["workout"].get("estimated_minutes", 0),
        }

    # Zbuduj listę (volume_key, polish, score) do uzupełnienia:
    # 1) wszystkie podgrupy partii z wysokim priorytetem (score >= 7),
    # 2) podgrupy z przydzielonym budżetem (>= 3), które mają 0 serii bezpośrednich.
    candidate_subgroups: list[tuple[str, str, int]] = []
    seen_vk: set[str] = set()
    for polish, score in sorted(priority_scores.items(), key=lambda x: -x[1]):
        for vk in polish_to_volume_keys.get(polish, []):
            if vk in seen_vk or vk not in volume_targets:
                continue
            alloc = allocated_by_muscle.get(vk, 0)
            curr = volume_sets.get(vk, 0)
            if score >= 7 or (alloc >= 3 and curr == 0):
                candidate_subgroups.append((vk, polish, score))
                seen_vk.add(vk)
    for vk, alloc in allocated_by_muscle.items():
        if vk in seen_vk or vk not in volume_targets:
            continue
        if alloc >= 3 and volume_sets.get(vk, 0) == 0:
            pl = volume_key_to_polish.get(vk, "")
            candidate_subgroups.append((vk, pl, priority_scores.get(pl, 0)))
            seen_vk.add(vk)

    candidate_subgroups.sort(
        key=lambda item: (
            -item[2],
            -(1 if volume_sets.get(item[0], 0) == 0 else 0),
            -(allocated_by_muscle.get(item[0], 0) - volume_sets.get(item[0], 0)),
        )
    )

    def _day_has_subgroup(day_obj: dict, vk: str) -> bool:
        for ex_item in day_obj["workout"]["exercises"]:
            eo = get_exercise(ex_item.get("exercise_id", ex_item["name"]))
            if eo is not None and _volume_subgroup(eo.primary_muscles) == vk:
                return True
        return False

    def _exercise_name_week_count(ex_name: str) -> int:
        cnt = 0
        for d_obj in days:
            if d_obj["day_type"] == "rest":
                continue
            for ex_item in d_obj["workout"]["exercises"]:
                if ex_item.get("name") == ex_name:
                    cnt += 1
        return cnt

    for volume_key, polish, score in candidate_subgroups:
        allocated = allocated_by_muscle.get(volume_key, 0)
        current_direct = volume_sets.get(volume_key, 0)
        if allocated > 0 and current_direct >= allocated:
            continue
        if score < 7 and current_direct > 0:
            continue
        ceiling = ceiling_by_muscle.get(volume_key, 0)
        if ceiling <= 0:
            continue

        polish_group = volume_key_to_polish.get(volume_key, polish)
        candidates = []
        for ex in pool.get(polish_group, []):
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj is None or ex_obj.type != "isolation":
                continue
            if ex["name"] in used_names_global:
                continue
            if not _exercise_allowed(ex["name"], equipment, avoid_exercises, blocked_contraindications=blocked_contraindications):
                continue
            if not _level_allowed(ex_obj.level, training_level):
                continue
            sg = _volume_subgroup(ex_obj.primary_muscles)
            if sg != volume_key:
                continue
            candidates.append(ex)

        if not candidates:
            continue

        candidates.sort(key=lambda ex: _selection_rank_key(
            get_exercise(ex.get("exercise_id", ex["name"])), priority_scores,
            goal_category
        ))
        # Wybierz pierwszego kandydata dostępnego na sprzęcie któregokolwiek z dni
        # treningowych (day_equipment_map może być węższy niż globalne equipment).
        _active_day_eqs = [
            (day_equipment_map or {}).get(d["day"], equipment)
            for d in days if d["day_type"] != "rest"
        ]
        ex = None
        ex_obj = None
        _has_upper_or_pull_day = any(
            d["day_type"] != "rest" and d["workout"].get("focus") in ("upper_a", "upper_b", "pull")
            for d in days
        )
        for _cand in candidates:
            _cand_obj = get_exercise(_cand.get("exercise_id", _cand["name"]))
            if _cand_obj is None:
                continue
            if _cand_obj.id in ("rear_delt_fly", "face_pull") and not _has_upper_or_pull_day:
                continue
            if any(_exercise_allowed(_cand_obj.name_pl, _deq, avoid_exercises, blocked_contraindications=blocked_contraindications) for _deq in _active_day_eqs):
                ex = _cand
                ex_obj = _cand_obj
                break
        if ex_obj is None:
            continue

        sets_val = _parse_sets(ex_obj.sets_range, False)
        if is_minor and allocated <= 0:
            # Niepełnoletni bez budżetu (test_b312): maksymalnie 1 seria.
            sets_val = 1
        else:
            if is_beginner or is_minor:
                sets_val = min(sets_val, 3)
            _max_cov = 3 if (volume_key == "biceps" and score >= 9 and (allocated - current_direct) >= 3) else 2
            sets_val = min(sets_val, _max_cov)
            if allocated > 0:
                sets_val = min(sets_val, max(1, allocated - current_direct))

        # Nie przekraczaj twardego sufitu serii bezpośrednich (allocated dotyczy
        # serii bezpośrednich, więc secondary nie powinno blokować realizacji celu).
        effective_cap = max(ceiling, allocated) if allocated > 0 else ceiling
        if current_direct + sets_val > effective_cap:
            sets_val = max(0, int(effective_cap - current_direct))
            if sets_val <= 0:
                continue

        est_min = sets_val * _SET_EXECUTION_MIN + max(0, sets_val - 1) * _goal_rest_interval(goal_category) + _TRANSITION_MIN
        if _is_unilateral_exercise(ex_obj):
            est_min += _UNILATERAL_EXTRA_MIN

        hard_ceiling = min(exercise_limit + 1, 6)
        target_day = None
        # Preferuj dni bez tej podgrupy i z wolnym slotem, potem dowolny dzień z wolnym slotem.
        for prefer_distinct_day in (True, False):
            if target_day is not None:
                break
            for day in days:
                if day["day_type"] == "rest":
                    continue
                if prefer_distinct_day and _day_has_subgroup(day, volume_key):
                    continue
                dn = day["day"]
                if weekly_plan is not None and volume_key in volume_targets:
                    _sess_rem = remaining_for_session(weekly_plan, dn, volume_key)
                    if _sess_rem <= 0:
                        continue
                day_eq = (day_equipment_map or {}).get(dn, equipment)
                if not _exercise_allowed(ex_obj.name_pl, day_eq, avoid_exercises, blocked_contraindications=blocked_contraindications):
                    continue
                info = day_info[dn]
                if info["count"] >= hard_ceiling:
                    continue
                if session_duration_minutes is not None and info["minutes"] + est_min > session_duration_minutes:
                    continue
                target_day = day
                break

        # Jeśli sesje są pełne (limit 6 ćwiczeń), a priorytet jest wysoki lub
        # podgrupa ma 0 serii bezpośrednich, zastąp powtórzoną/nadmiarową izolację
        # o niższym priorytecie (np. 2. raz plank w tygodniu przy abs > allocated).
        if target_day is None and (score >= 7 or (allocated >= 3 and current_direct == 0)):
            best_replace: tuple[int, dict, int, float] | None = None
            for day in days:
                if day["day_type"] == "rest":
                    continue
                if _day_has_subgroup(day, volume_key):
                    continue
                dn = day["day"]
                if weekly_plan is not None and volume_key in volume_targets:
                    if remaining_for_session(weekly_plan, dn, volume_key) <= 0:
                        continue
                day_eq = (day_equipment_map or {}).get(dn, equipment)
                if not _exercise_allowed(ex_obj.name_pl, day_eq, avoid_exercises, blocked_contraindications=blocked_contraindications):
                    continue
                exs_in_day = day["workout"]["exercises"]
                for idx_rem in range(len(exs_in_day) - 1, -1, -1):
                    rem = exs_in_day[idx_rem]
                    rem_obj = get_exercise(rem.get("exercise_id", rem["name"]))
                    if rem_obj is None or rem_obj.type != "isolation":
                        continue
                    # R30: dla >= 3 dni treningowych nie usuwaj core, jeśli w tygodniu
                    # pozostałoby mniej niż 2 sesje z ćwiczeniem core.
                    if rem_obj.movement_pattern == "core":
                        active_days_count = sum(1 for d_x in days if d_x["day_type"] != "rest")
                        if active_days_count >= 3:
                            core_days_count = sum(
                                1 for d_x in days if d_x["day_type"] != "rest" and any(
                                    (eo := get_exercise(ex_x.get("exercise_id", ex_x["name"]))) is not None
                                    and (eo.movement_pattern == "core" or any(m in (eo.primary_muscles or []) for m in ("abs", "core")))
                                    for ex_x in d_x["workout"]["exercises"]
                                )
                            )
                            if core_days_count <= 2:
                                continue
                    rem_vk = _volume_subgroup(rem_obj.primary_muscles)
                    if not rem_vk or rem_vk == volume_key:
                        continue
                    rem_pl = volume_key_to_polish.get(rem_vk, "")
                    rem_score = priority_scores.get(rem_pl, 0)
                    if rem_score >= score:
                        continue
                    rem_sets = int(rem.get("sets") or 0)
                    rem_alloc = allocated_by_muscle.get(rem_vk, 0)
                    rem_curr = volume_sets.get(rem_vk, 0)
                    is_dup = _exercise_name_week_count(rem["name"]) > 1
                    is_over_alloc = rem_alloc > 0 and rem_curr > rem_alloc
                    has_other_work = (rem_curr - rem_sets) >= 2
                    if not (is_dup or is_over_alloc or (current_direct == 0 and (has_other_work or (score >= 6 and rem_score < score)))):
                        continue
                    # Nie usuwaj jedynego ćwiczenia bezpośredniego dla podgrupy z przydzielonym budżetem,
                    # chyba że zastępująca partia ma wyraźnie wyższy priorytet (>= 6).
                    if rem_alloc > 0 and (rem_curr - rem_sets) <= 0 and score < 6:
                        continue
                    rem_min = rem_sets * _SET_EXECUTION_MIN + max(0, rem_sets - 1) * _goal_rest_interval(goal_category) + _TRANSITION_MIN
                    new_minutes = day_info[dn]["minutes"] - rem_min + est_min
                    if session_duration_minutes is not None and new_minutes > session_duration_minutes:
                        continue
                    # Wyższy priorytet zamiany dla duplikatów i przekroczonego budżetu.
                    rank_rep = (2 if is_dup else 0) + (1 if is_over_alloc else 0) - rem_score
                    if best_replace is None or rank_rep > best_replace[0]:
                        best_replace = (rank_rep, day, idx_rem, rem_min)
            if best_replace is not None:
                _, rep_day, rep_idx, rep_min = best_replace
                rep_dn = rep_day["day"]
                removed_ex = rep_day["workout"]["exercises"].pop(rep_idx)
                rem_obj = get_exercise(removed_ex.get("exercise_id", removed_ex["name"]))
                rem_sets = int(removed_ex.get("sets") or 0)
                if rem_obj is not None:
                    rem_vk = _volume_subgroup(rem_obj.primary_muscles)
                    if rem_vk and rem_vk in volume_sets:
                        volume_sets[rem_vk] = max(0, volume_sets[rem_vk] - rem_sets)
                    rem_tg = _summary_group(rem_obj.primary_muscles)
                    if rem_tg in weekly_sets:
                        weekly_sets[rem_tg] = max(0, weekly_sets[rem_tg] - rem_sets)
                if _exercise_name_week_count(removed_ex["name"]) == 0:
                    used_names_global.discard(removed_ex["name"])
                day_info[rep_dn]["count"] -= 1
                day_info[rep_dn]["minutes"] = max(0, day_info[rep_dn]["minutes"] - round(rep_min))
                target_day = rep_day
                dn = rep_dn

        if target_day is None:
            continue

        # Egzekwuj tygodniowy budżet również dla izolacji priorytetowych.
        if weekly_plan is not None and volume_key in volume_targets:
            _wk = remaining_weekly(weekly_plan, volume_key)
            if _wk <= 0:
                continue
            sets_val = min(sets_val, _wk)
            if sets_val <= 0:
                continue

        _cov_entry = {
            "exercise_id": ex_obj.id,
            "name": ex_obj.name_pl,
            "sets": sets_val,
            "reps": _goal_reps_string(goal_category, ex_obj),
            "how_to": "",
            "alternatives": [],
        }
        if is_minor:
            _cov_entry["effort"] = "submaximal"
        target_day["workout"]["exercises"].append(_cov_entry)
        used_names_global.add(ex_obj.name_pl)
        volume_sets[volume_key] = volume_sets.get(volume_key, 0) + sets_val
        tg = _summary_group(ex_obj.primary_muscles)
        if tg in weekly_sets:
            weekly_sets[tg] = weekly_sets.get(tg, 0) + sets_val
        if weekly_plan is not None and volume_key in volume_targets:
            record_sets(weekly_plan, target_day["day"], volume_key, sets_val)
        day_info[dn]["count"] += 1
        day_info[dn]["minutes"] += round(est_min)
        target_day["workout"]["estimated_minutes"] = round(day_info[dn]["minutes"])




# ---------------------------------------------------------------------------
# Realistic session-time budgeting (Stage C1).
# Estimates clock time, not just working-set time.
# ---------------------------------------------------------------------------
_SET_EXECUTION_MIN = 1.25         # realistic time for one working set
_REST_INTERVAL_MIN = 1.0          # rest between sets of the same exercise
_WARMUP_MIN_PER_SESSION = 5.0     # general warm-up, once per session
_TRANSITION_MIN = 0.75            # transition/setup between distinct exercises
_UNILATERAL_EXTRA_MIN = 1.0       # extra time for a unilateral (per-side) exercise


def _is_unilateral_exercise(ex_obj: Any) -> bool:
    if ex_obj is None:
        return False
    reps = str(getattr(ex_obj, "reps_range", "") or "")
    if "/strona" in reps or "per side" in reps.lower():
        return True
    name = " ".join(
        [getattr(ex_obj, "name_pl", "") or "", getattr(ex_obj, "name_en", "") or ""]
    ).lower()
    return any(term in name for term in ("one_arm", "single_leg", "bulgarian", "alternating", "one-leg", "jednorącz"))


def _calculate_estimated_minutes(exercises: list[dict[str, Any]], goal_category: str = "other") -> int:
    """Szacowany czas sesji w minutach.

    Uwzględnia: serie robocze, przerwy między seriami (zależne od celu),
    jednorazową rozgrzewkę, przejścia między ćwiczeniami oraz dodatkowy czas
    na ćwiczenia jednostronne (obie strony). Zwraca czas w minutach (zaokrąglony w górę).
    """
    total_sets = 0
    rest_sets = 0
    num_exercises = 0
    unilateral_extra = 0.0
    rest_interval = _goal_rest_interval(goal_category)
    for ex in exercises:
        sets_val = ex.get("sets", 3)
        if isinstance(sets_val, int):
            sets_int = sets_val
        elif isinstance(sets_val, str):
            try:
                sets_int = int(sets_val.split("-")[0])
            except (ValueError, AttributeError):
                sets_int = 3
        else:
            sets_int = 3
        if sets_int < 1:
            sets_int = 1
        total_sets += sets_int
        rest_sets += max(0, sets_int - 1)
        num_exercises += 1
        ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
        if _is_unilateral_exercise(ex_obj):
            unilateral_extra += _UNILATERAL_EXTRA_MIN

    execution = total_sets * _SET_EXECUTION_MIN
    rest = rest_sets * rest_interval
    warmup = _WARMUP_MIN_PER_SESSION if num_exercises > 0 else 0.0
    transitions = max(0, num_exercises - 1) * _TRANSITION_MIN
    minutes = execution + rest + warmup + transitions + unilateral_extra
    return int(math.ceil(minutes))


def calculate_push_pull_sets(days: list[dict[str, Any]]) -> tuple[int, int]:
    """Oblicza sumę serii pchania i ciągnięcia w gotowym planie treningowym."""
    push_sets = 0
    pull_sets = 0
    push_patterns = {"horizontal_push", "vertical_push"}
    pull_patterns = {"horizontal_pull", "vertical_pull"}

    for day in days:
        if day.get("day_type") == "rest":
            continue
        for e in day.get("workout", {}).get("exercises", []):
            ex_obj = get_exercise(e.get("exercise_id", e.get("name", "")))
            if ex_obj is None or not ex_obj.primary_muscles:
                continue
            mp = ex_obj.movement_pattern
            pm = ex_obj.primary_muscles[0]
            if mp in push_patterns or (ex_obj.type == "isolation" and pm in ("chest", "triceps", "front_delts")):
                push_sets += e["sets"]
            elif mp in pull_patterns or (ex_obj.type == "isolation" and pm in ("back", "lats", "upper_back", "mid_back", "traps", "biceps", "rear_delts")):
                pull_sets += e["sets"]
    return push_sets, pull_sets


def _recompute_plan_volumes(
    days: list[dict], volume_targets: dict[str, tuple[int, int]]
) -> tuple[dict[str, int], dict[str, float], dict[str, int], dict[str, int]]:
    """Przelicz objętość bezpośrednio z gotowego planu.

    Zwraca (volume_sets, secondary_volume, weekly_sets, weekly_sessions).
    weekly_sets to objętość EFEKTYWNA (główne 1.0 + pomocnicze 0.35)
    przeliczona na polskie grupy podsumowania  -  taka sama jak w diagnostyce,
    aby różne sekcje raportu nie pokazywały rozbieżnych totals.
    """
    volume_sets = {m: 0 for m in volume_targets}
    secondary_volume = {m: 0.0 for m in volume_targets}
    weekly_sets = {g: 0.0 for g in _SUMMARY_GROUPS}
    weekly_sessions = {g: 0 for g in _SUMMARY_GROUPS}
    for day in days:
        if day["day_type"] == "rest":
            continue
        day_groups = set()
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj is None or not ex_obj.primary_muscles:
                continue
            subgroup = _volume_subgroup(ex_obj.primary_muscles)
            if subgroup and subgroup in volume_sets:
                volume_sets[subgroup] += ex["sets"]
            if ex_obj.secondary_muscles:
                for sm in ex_obj.secondary_muscles:
                    sm_key = _MUSCLE_TO_VOLUME_SUBGROUP.get(sm)
                    if sm_key and sm_key in secondary_volume:
                        secondary_volume[sm_key] += ex["sets"] * SECONDARY_MUSCLE_COEFF
                        sm_polish = _MUSCLE_TO_SUMMARY_GROUP.get(sm_key)
                        if sm_polish and sm_polish in weekly_sets:
                            weekly_sets[sm_polish] += ex["sets"] * SECONDARY_MUSCLE_COEFF
                            day_groups.add(sm_polish)  # partia pracuje też pomocniczo w tej sesji
            g = _summary_group(ex_obj.primary_muscles)
            if g and g in weekly_sets:
                weekly_sets[g] += ex["sets"]  # praca bezpośrednia (primary)
                day_groups.add(g)
        for g in day_groups:
            if g in weekly_sessions:
                weekly_sessions[g] += 1
    weekly_sets = {g: int(round(v)) for g, v in weekly_sets.items()}
    return volume_sets, secondary_volume, weekly_sets, weekly_sessions


# ---------------------------------------------------------------------------
# Final prescription validation (EVOLVE 2.2B1).
# Wykrywa problemy integralności gotowego planu i rozróżnia:
# - błąd generatora (error) — naruszenie zasad, których generator powinien przestrzegać;
# - ograniczenie sprzętowe (equipment_limit) — brak sprzętu uniemożliwiający wzorzec;
# - decyzję programistyczną (programming_decision) — świadome pominięcie (np. poziom, czas);
# - ostrzeżenie (warning) — sytuacja wymagająca uwagi, ale nie błędu.
# ---------------------------------------------------------------------------

_POSTURAL_EXERCISE_IDS: frozenset[str] = frozenset(
    {"superman", "prone_cobra", "prone_ytw_raises", "reverse_snow_angel"}
)

_PULL_EQUIPMENT_HORIZONTAL: frozenset[str] = frozenset(
    {"pullup_bar", "table_or_low_bar", "bands", "barbell", "dumbbell", "cable", "machine"}
)
_PULL_EQUIPMENT_VERTICAL: frozenset[str] = frozenset(
    {"pullup_bar", "table_or_low_bar", "bands", "cable", "machine"}
)


def validate_final_plan(
    days: list[dict],
    user: Any,
    equipment: set[str],
    priority_scores: dict[str, int],
    volume_sets: dict[str, int],
    secondary_volume: dict[str, float],
    allocated_by_muscle: dict[str, int],
    ceiling_by_muscle: dict[str, int],
    weekly_summary: dict[str, Any],
    diagnostics: list[str] | None = None,
    day_equipment_map: dict[str, set[str]] | None = None,
) -> dict[str, Any]:
    """Walidacja końcowa kompletnego planu treningowego.

    Rozróżnia błąd generatora, ograniczenie sprzętowe, świadomą decyzję
    programistyczną oraz sytuację wymagającą ostrzeżenia. Nie odrzuca
    planów bezwarunkowo — zwraca clasificację i szczegóły.
    """
    errors: list[str] = []
    warnings: list[str] = []
    info_list: list[str] = []
    diagnostics = diagnostics or []

    # Zbierz wszystkie ćwiczenia z planu.
    all_exercises: list[tuple[str, dict, Any]] = []
    patterns_used: set[str] = set()
    has_real_pull = False
    has_horizontal_push = False
    has_vertical_push = False
    has_horizontal_pull = False
    has_vertical_pull = False
    has_squat = False
    has_hinge = False
    has_unilateral_leg = False
    has_core = False
    postural_as_pull: list[tuple[str, str]] = []
    equipment_issues: list[tuple[str, str, list[str]]] = []

    for day in days:
        if day.get("day_type") == "rest":
            continue
        day_name = day.get("day", "")
        for ex in day.get("workout", {}).get("exercises", []):
            ex_obj = get_exercise(ex.get("exercise_id", ex.get("name", "")))
            if ex_obj is None:
                continue
            all_exercises.append((day_name, ex, ex_obj))
            mp = ex_obj.movement_pattern
            patterns_used.add(mp)

            if mp == "horizontal_push":
                has_horizontal_push = True
            elif mp == "vertical_push":
                has_vertical_push = True
            elif mp == "horizontal_pull":
                has_horizontal_pull = True
                has_real_pull = True
            elif mp == "vertical_pull":
                has_vertical_pull = True
                has_real_pull = True
            elif mp == "squat":
                has_squat = True
            elif mp == "hinge":
                has_hinge = True
            elif mp == "lunge":
                has_unilateral_leg = True
            elif mp == "core":
                has_core = True

            # Ćwiczenia jednostronne nogi (wykroki, przysiad bułgarski itp.)
            if _is_unilateral_exercise(ex_obj) and mp in ("squat", "hinge", "lunge"):
                has_unilateral_leg = True

            # Ćwiczenia posturalne błędnie zaklasyfikowane jako ciągające
            if mp in ("horizontal_pull", "vertical_pull") and ex_obj.primary_muscles and ex_obj.primary_muscles[0] == "lower_back":
                postural_as_pull.append((day_name, ex_obj.name_pl))

            # Sprawdź zgodność ze sprzętem konkretnego dnia (lub profilu).
            req = _exercise_equipment_en(ex_obj.name_pl)
            if req is not None and not (req <= {"bodyweight"}):
                day_eq = (day_equipment_map or {}).get(day_name, equipment)
                missing = sorted(req - day_eq)
                if missing:
                    equipment_issues.append((day_name, ex_obj.name_pl, missing))

    push_sets, pull_sets = calculate_push_pull_sets(days)

    # --- 1. Brak istotnych wzorców ruchowych ---
    essential_patterns = {
        "horizontal_push": has_horizontal_push,
        "vertical_push": has_vertical_push,
        "horizontal_pull": has_horizontal_pull,
        "vertical_pull": has_vertical_pull,
        "squat": has_squat,
        "hinge": has_hinge,
    }
    missing_patterns = [p for p, present in essential_patterns.items() if not present]
    if missing_patterns:
        equipment_limited = []
        for p in missing_patterns:
            if p == "horizontal_pull":
                if not (equipment & _PULL_EQUIPMENT_HORIZONTAL):
                    equipment_limited.append(p)
            elif p == "vertical_pull":
                if not (equipment & _PULL_EQUIPMENT_VERTICAL):
                    equipment_limited.append(p)
        if equipment_limited:
            warnings.append(
                "Brak wzorców ciągających (" + ", ".join(equipment_limited) + ") z powodu braku sprzętu ciągnącego. "
                "Dodaj drążek, stół, gumę lub sztangę w profilu."
            )
        else:
            errors.append(
                "Brak kluczowych wzorców ruchowych w planie: " + ", ".join(missing_patterns) + "."
            )

    if not has_unilateral_leg:
        info_list.append("Plan nie zawiera wyraźnej pracy jednostronnej nóg (wykroki, przysiad bułgarski itp.).")
    if not has_core:
        info_list.append("Plan nie zawiera ćwiczeń core (brzuch, stabilizacja tułowia).")

    # --- 2. Brak rzeczywistego ciągnięcia ---
    if not has_real_pull:
        if not (equipment & _PULL_EQUIPMENT_HORIZONTAL) and not (equipment & _PULL_EQUIPMENT_VERTICAL):
            warnings.append(
                "Plan nie zawiera prawdziwych ćwiczeń ciągających (wiosłowanie, podciąganie, ściąganie wyciągu). "
                "Brak sprzętu ciągnącego w profilu."
            )
        else:
            errors.append(
                "Plan nie zawiera ćwiczeń ciągających pomimo dostępnego sprzętu. "
                "Generator nie powinien pominąć całego wzorca ciągnięcia."
            )

    # --- 3. Nieuzasadniona dominacja push nad pull ---
    has_pull_equipment = bool(equipment & _PULL_EQUIPMENT_HORIZONTAL) or bool(
        equipment & _PULL_EQUIPMENT_VERTICAL
    )
    if push_sets > 0 and pull_sets == 0:
        if has_pull_equipment:
            errors.append(
                f"Plan zawiera {push_sets} serii push i 0 serii pull. Dominacja push bez pull jest nieuzasadniona."
            )
    elif push_sets > 0 and pull_sets > 0 and push_sets > pull_sets * 2:
        warnings.append(
            f"Plan ma znaczną dominację push nad pull ({push_sets} vs {pull_sets} serii). "
            f"Zalecane zwiększenie objętości ciągnięcia."
        )

    # --- 4. Ćwiczenia niezgodne ze sprzętem ---
    for day_name, ex_name, missing in equipment_issues:
        errors.append(
            f"Ćwiczenie '{ex_name}' (dzień {day_name}) wymaga niedostępnego sprzętu: {', '.join(missing)}."
        )

    # --- 5. Brak realizacji wysokich priorytetów ---
    unfulfilled_priorities: list[tuple[str, int, int, int]] = []
    for polish, score in priority_scores.items():
        if score >= 7:
            matched_keys = [vk for vk, pl in _VOLUME_KEY_TO_POLISH.items() if pl == polish]
            for volume_key in matched_keys:
                direct = volume_sets.get(volume_key, 0)
                allocated = allocated_by_muscle.get(volume_key, 0)
                if direct == 0 and allocated > 0:
                    label = f"{polish}:{volume_key}" if len(matched_keys) > 1 else polish
                    unfulfilled_priorities.append((label, score, direct, allocated))
    for polish, score, direct, allocated in unfulfilled_priorities:
        warnings.append(
            f"Wysoki priorytet ({score}/10): '{polish}' — brak pracy bezpośredniej "
            f"({direct} serii, przydzielono {allocated})."
        )

    # --- 6. Rozbieżności między objętością pomocniczą a bezpośrednią ---
    secondary_masking: list[tuple[str, int, float, int]] = []
    for volume_key in volume_sets:
        direct = volume_sets.get(volume_key, 0)
        secondary = secondary_volume.get(volume_key, 0.0)
        allocated = allocated_by_muscle.get(volume_key, 0)
        if direct == 0 and secondary > 0 and allocated > 0:
            secondary_masking.append((volume_key, direct, secondary, allocated))
    for vk, direct, secondary, allocated in secondary_masking:
        warnings.append(
            f"Grupa {vk}: praca bezpośrednia = 0, ale pomocnicza {secondary:.0f} "
            f"(przydzielono {allocated}). Objętość pomocnicza nie zastępuje pracy bezpośredniej."
        )

    # --- 7. Ćwiczenia błędnie sklasyfikowane (posturalne jako ciągające) ---
    for day_name, ex_name in postural_as_pull:
        errors.append(
            f"Ćwiczenie '{ex_name}' (dzień {day_name}) zaklasyfikowane jako ciągające, "
            f"ale to ćwiczenie posturalne (prostowniki grzbietu), nie ciągnięcie."
        )

    # --- 8. Niepotrzebna redundancja ćwiczeń ---
    exercise_counts: dict[str, int] = {}
    for day_name, _, ex_obj in all_exercises:
        exercise_counts[ex_obj.name_pl] = exercise_counts.get(ex_obj.name_pl, 0) + 1
    redundant_exercises = [
        (name, count) for name, count in sorted(exercise_counts.items()) if count > 2
    ]
    for name, count in redundant_exercises:
        warnings.append(
            f"Ćwiczenie '{name}' pojawia się {count} razy w tygodniu. "
            f"Rozważ zastąpienie części sesji alternatywą."
        )

    # --- 9. Odpowiedniość doboru ćwiczeń względem celu ---
    goal_cat = _goal_category(getattr(user, "goal", None))
    compound_count = 0
    isolation_count = 0
    for _, _, ex_obj in all_exercises:
        if ex_obj.type == "compound":
            compound_count += 1
        elif ex_obj.type == "isolation":
            isolation_count += 1
    if goal_cat == "strength" and compound_count > 0:
        compound_ratio = compound_count / (compound_count + isolation_count) if (compound_count + isolation_count) > 0 else 0
        if compound_ratio < 0.6:
            warnings.append(
                f"Cel siły, ale ćwiczenia złożone stanowią tylko {compound_ratio:.0%} "
                f"wszystkich ćwiczeń. Siła wymaga dominacji ruchów wielostawowych."
            )
    if goal_cat == "hypertrophy" and compound_count > 0 and isolation_count > 0:
        # Hipertrofia powinna mieć zarówno złożone, jak i izolacje
        pass  # neutralne, oba typy są wskazane
    if goal_cat == "explosiveness":
        explosive_count = sum(
            1 for _, _, ex_obj in all_exercises if _is_explosive_exercise(ex_obj)
        )
        if explosive_count == 0 and compound_count > 0:
            warnings.append(
                "Cel eksplozywności, ale plan nie zawiera ćwiczeń plyometrycznych/balistycznych."
            )

    # --- 10. Częściowa realizacja wysokich priorytetów ---
    partial_priorities: list[tuple[str, int, int, int, float]] = []
    for polish, score in priority_scores.items():
        if score >= 7:
            matched_keys = [vk for vk, pl in _VOLUME_KEY_TO_POLISH.items() if pl == polish]
            for volume_key in matched_keys:
                direct = volume_sets.get(volume_key, 0)
                allocated = allocated_by_muscle.get(volume_key, 0)
                effective = round(direct + secondary_volume.get(volume_key, 0.0), 2)
                if 0 < direct < allocated:
                    label = f"{polish}:{volume_key}" if len(matched_keys) > 1 else polish
                    partial_priorities.append((label, score, direct, allocated, effective))
    for polish, score, direct, allocated, effective in partial_priorities:
        if effective >= allocated:
            warnings.append(
                f"Wysoki priorytet ({score}/10): '{polish}' — efektywny cel objętości osiągnięty "
                f"({effective:.1f}/{allocated} serii efektywnych), choć praca bezpośrednia jest mniejsza "
                f"od pierwotnego przydziału ({direct} z {allocated} serii bezpośrednich)."
            )
        else:
            warnings.append(
                f"Wysoki priorytet ({score}/10): '{polish}' — niedobór objętości "
                f"({direct} z {allocated} serii bezpośrednich, efektywnie {effective:.1f}/{allocated})."
            )

    # --- Klasyfikacja ogólna ---
    if errors:
        classification = "error"
        passed = False
    elif warnings:
        classification = "warning"
        passed = True
    else:
        classification = "programming_decision"
        passed = True

    ceiling_overages: list[tuple[str, float, int]] = []
    for _vk in volume_sets:
        _eff = round(volume_sets.get(_vk, 0) + secondary_volume.get(_vk, 0.0), 2)
        _ceil = ceiling_by_muscle.get(_vk, 0)
        if _ceil > 0 and _eff > _ceil:
            ceiling_overages.append((_vk, _eff, _ceil))
            warnings.append(
                f"Grupa {_vk}: efektywna objętość {_eff:.2f} przekracza sufit {_ceil}."
            )
    structural_passed = len(errors) == 0
    if errors:
        quality_status = "needs_attention"
    elif warnings:
        quality_status = "warning"
    else:
        quality_status = "good"
    return {
        "passed": structural_passed,
        "structural_validation_passed": structural_passed,
        "training_quality_status": quality_status,
        "classification": classification,
        "errors": errors,
        "warnings": warnings,
        "ceiling_overages": ceiling_overages,
        "info": info_list,
        "details": {
            "push_sets": push_sets,
            "pull_sets": pull_sets,
            "patterns_used": sorted(patterns_used),
            "has_real_pull": has_real_pull,
            "postural_as_pull": postural_as_pull,
            "equipment_issues": equipment_issues,
            "missing_patterns": missing_patterns,
            "unfulfilled_priorities": unfulfilled_priorities,
            "partial_priorities": partial_priorities,
            "secondary_masking": secondary_masking,
        },
    }


def build_split_plan(
    user: Any,
    assessment: Any = None,
    progress_evidence: list[dict[str, Any]] | None = None,
) -> dict:
    """Generuje plan tygodniowy używając szablonów sesji opartych na wzorcach ruchu (v2).

    weekly_summary zawiera dla każdej grupy mięśniowej dwie liczby:
    sessions_per_week (liczba różnych dni treningowych, w których grupa występuje
    jako primary_muscles któregokolwiek ćwiczenia) oraz sets_per_week (suma serii
    roboczych tej grupy w tygodniu).
    """
    # --- H-GEN-START: rejestracja danych wejściowych do generowania ---
    _gen_start = timed_capture()
    _gen_start.__enter__()
    try:
        ctx_diag = None
        from app.diagnostics.context import get_context as _gc

        ctx_diag = _gc()
        if ctx_diag is not None:
            _event(
                "generation_start",
                inputs={
                    "profile_keys": {
                        "goal": getattr(user, "goal", None),
                        "frequency": getattr(user, "frequency", None),
                        "age": getattr(user, "age", None),
                        "weight": getattr(user, "weight", None),
                        "target_weight": getattr(user, "target_weight", None),
                        "sport_focus": getattr(user, "sport_focus", None),
                        "sport_specialization": getattr(user, "sport_specialization", None),
                        "training_experience": getattr(user, "training_experience", None),
                        "strength_training_experience": getattr(
                            user, "strength_training_experience", None
                        ),
                        "equipment": getattr(user, "equipment", None),
                        "health_limitations": getattr(user, "health_limitations", None),
                        "injuries": getattr(user, "injuries", None),
                    },
                    "assessment_used": assessment is not None,
                    "progress_evidence_count": len(progress_evidence or []),
                    "generator_variant": os.environ.get("PLAN_GENERATOR", "v2"),
                },
            )
    except Exception:
        pass
    _gen_start.__exit__(None, None, None)

    meal_catalog = _default_meal_catalog(user.diet or "")
    pool = build_exercise_pool()
    training_locations = user.get_list("training_locations_json")

    # -- Wiek użytkownika: wymagany do bezpiecznego programowania --
    age = getattr(user, "age", None)
    if age is None:
        raise ValueError(
            "Wiek użytkownika jest wymagany do wygenerowania planu treningowego. "
            "Uzupełnij wiek w profilu przed wygenerowaniem planu."
        )
    try:
        age = int(age)
    except (ValueError, TypeError):
        raise ValueError(
            "Nieprawidłowy wiek użytkownika. Wiek musi być liczbą całkowitą."
        )
    if age < 13 or age > 100:
        raise ValueError(
            "Wiek użytkownika jest poza dopuszczalnym zakresem (13-100 lat)."
        )
    is_minor = age < 18

    profile_days = _frequency_days(user.frequency)
    assessment_days = _assessment_value(assessment, "sessions_per_week")
    target_days = max(1, min(6, int(assessment_days or profile_days)))

    availability_raw = getattr(user, "training_availability_json", "{}")
    configured_availability: list[str] | None = None
    session_duration_minutes: int | None = None
    parsed: dict[str, Any] = {}
    if isinstance(availability_raw, str) and availability_raw.strip():
        import json as _json
        try:
            parsed = _json.loads(availability_raw)
        except (TypeError, ValueError):
            parsed = {}
        if isinstance(parsed, dict):
            if "days" in parsed:
                configured_availability = [
                    d for d in parsed["days"]
                    if isinstance(d, str) and _normalize_weekday(d) is not None
                ]
            raw_minutes = parsed.get("session_duration_minutes")
            if (
                isinstance(raw_minutes, int)
                and not isinstance(raw_minutes, bool)
                and 15 <= raw_minutes <= 240
            ):
                session_duration_minutes = raw_minutes

    selected_days, schedule_notes = _select_training_days(target_days, configured_availability)

    strength_level = _resolve_strength_level(user, assessment)
    split_key = _split_key(len(selected_days), strength_level)
    # --- H-GEN-SPLIT: wybór splitu ---
    _event(
        "split_selection",
        decision=split_key,
        inputs={
            "selected_days_count": len(selected_days),
            "strength_level": strength_level,
        },
        outputs={"split_key": split_key},
    )
    template_names = SPLIT_TEMPLATES[split_key]

    focus_raw = user.get_list("training_focus_json")
    improve_raw = user.get_list("improvement_areas_json")

    def _parse_priority_items(items: list) -> list[tuple[str, int]]:
        """Parsuje elementy priorytetów: stringi lub obiekty z name/score lub area/priority.

        Zwraca listę par (nazwa_polska, score_0_10). Zwykły string (brak jawnej oceny)
        otrzymuje score = -1, co oznacza "użyj priorytetu pozycyjnego". Obiekt z
        score = 0 oznacza świadomie ustawiony priorytet zerowy (nie jest traktowany
        jak brak oceny).
        """
        out: list[tuple[str, int]] = []
        for item in items:
            if isinstance(item, str):
                name = item.strip().lower()
                if name:
                    out.append((name, -1))
            elif isinstance(item, dict):
                name = str(item.get("name") or item.get("area") or "").strip().lower()
                score = item.get("score", item.get("priority", 0))
                try:
                    score = int(score)
                except (TypeError, ValueError):
                    score = 0
                if name:
                    out.append((name, max(0, min(10, score))))
        return out

    focus_items = _parse_priority_items(focus_raw)
    improve_items = _parse_priority_items(improve_raw)

    # Scal, zachowując kolejność first-occurrence i biorąc wyższy score gdy duplikat.
    focus_areas: list[str] = []
    priority_map: dict[str, int] = {}
    for name, score in focus_items + improve_items:
        if name not in priority_map:
            focus_areas.append(name)
        if score >= 0:
            priority_map[name] = max(priority_map.get(name, 0), score)

    user_declared_focus = bool(focus_items or improve_raw)
    if not focus_areas:
        # Domyślna lista używana tylko do objętości celów, nie do priorytetów.
        focus_areas = ["klatka", "plecy", "nogi", "brzuch", "barki"]

    # Ocena priorytetów mięśniowych: jawne score (1-10) mają pierwszeństwo.
    # Gdy użytkownik nie podał oceny, kolejność na liście determinuje wagę
    # (pierwszy = 10, ostatni = 1). Niewymienione mięśnie otrzymują priorytet 0.
    priority_scores: dict[str, int] = {}
    if user_declared_focus:
        n = len(focus_areas)
        for i, area in enumerate(focus_areas):
            if area in priority_map:
                priority_scores[area] = priority_map[area]
            else:
                # Pierwszy na liście = 10, ostatni = 1 (spośród wymienionych, tylko dla stringów bez jawnej oceny).
                priority_scores[area] = max(1, 10 - i)

    sport_days_raw = user.get_list("sport_training_days_json")
    sport_days: set[str] = set()
    for d in sport_days_raw:
        nd = _normalize_weekday(d)
        if nd:
            sport_days.add(nd)
    sport_focus = (getattr(user, "sport_focus", None) or "").strip().lower()
    if getattr(user, "_plan_scope", "all") == "strength":
        # A strength-only Plan request must not schedule sport sessions merely
        # because the shared user profile keeps a basketball/sport schedule.
        sport_focus = ""
        sport_days.clear()

    # Read reserved sport time windows (optional). Only compared against strength
    # availability windows when both exist for the same day.
    sport_windows: dict[str, dict[str, str]] = {}
    sport_schedule_raw = getattr(user, "sport_training_schedule_json", "{}")
    if isinstance(sport_schedule_raw, str) and sport_schedule_raw.strip():
        import json as _json
        try:
            _sport_schedule = _json.loads(sport_schedule_raw)
        except (TypeError, ValueError):
            _sport_schedule = {}
        if isinstance(_sport_schedule, dict):
            sport_windows = {
                day: win
                for day, win in _sport_schedule.get("windows", {}).items()
                if isinstance(win, dict) and win.get("start") and win.get("end")
            }
            sport_intensities_raw = _sport_schedule.get("intensities", {})
            if isinstance(sport_intensities_raw, dict):
                sport_intensities: dict[str, str] = {
                    day: val
                    for day, val in sport_intensities_raw.items()
                    if isinstance(val, str) and val in {"light", "moderate", "demanding"}
                }
            else:
                sport_intensities = {}
        else:
            sport_intensities = {}

    raw_equipment = user.get_list("available_equipment_json")
    if not raw_equipment and getattr(user, "equipment", None):
        equipment_preset = str(getattr(user, "equipment", "")).strip()
        # Nie używaj domyślnego "gym_full" jako źródła sprzętu – odblokowałoby
        # to cały sprzęt dla użytkowników, którzy nie skonfigurowali wyposażenia.
        # Preset używany tylko gdy użytkownik jawnie wybrał wartość inną niż domyślna.
        if equipment_preset and equipment_preset != "gym_full":
            preset_map = {
                "gym_free": ["sztanga", "hantle", "ławka", "poręcze"],
                "dumbbells": ["hantle", "ławka"],
                "bodyweight": [],
                "court": ["piłka", "kosz"],
                "hybrid": ["sztanga", "hantle", "maszyny", "wyciąg", "ławka", "poręcze", "siłownia", "piłka", "kosz"],
            }
            raw_equipment = preset_map.get(equipment_preset, [])
    equipment = _equipment_aliases(raw_equipment)
    has_equipment_preset = ("gym" in equipment) or ("dumbbell" in equipment)

    avoid_exercises = _normalized_constraints(user.get_list("avoid_exercises_json"))
    health_limitations = f"{getattr(user, 'health_limitations', '') or ''} {getattr(user, 'injuries', '') or ''}".lower()
    blocked_contraindications = _extract_contraindications(health_limitations)
    if ("kolan" in health_limitations or "kolana" in health_limitations) and not any("kolan" in x for x in avoid_exercises):
        avoid_exercises.append("przysiad ze sztangą")
    if ("bark" in health_limitations or "barki" in health_limitations) and not any("bark" in x for x in avoid_exercises):
        avoid_exercises.append("wyciskanie żołnierskie")

    sufficient_evidence = [
        item for item in (progress_evidence or [])
        if isinstance(item, dict) and item.get("sufficient_data")
    ]
    continuity_keys = {
        str(item.get("exercise_key") or "").strip().lower()
        for item in sufficient_evidence
        if item.get("exercise_key")
    }
    calibrated_weights: dict[str, float] = {}
    for item in sufficient_evidence:
        _ek = str(item.get("exercise_key") or "").strip().lower()
        _latest = item.get("latest")
        if not _ek or not isinstance(_latest, dict):
            continue
        for _wkey in ("weight_kg", "max_weight_kg", "avg_weight_kg"):
            _wval = _latest.get(_wkey)
            if isinstance(_wval, (int, float)) and not isinstance(_wval, bool) and float(_wval) > 0:
                calibrated_weights[_ek] = round(float(_wval), 1)
                break

    location_equipment_union: set[str] = set()
    for loc in training_locations or []:
        if isinstance(loc, dict) and isinstance(loc.get("equipment"), list):
            location_equipment_union.update(_equipment_aliases([str(x) for x in loc["equipment"]]))
    if not equipment and location_equipment_union:
        equipment = set(location_equipment_union)
        has_equipment_preset = ("gym" in equipment) or ("dumbbell" in equipment)

    sport_spec_raw = (getattr(user, "sport_specialization", None) or "").strip()
    bball_pos_raw = (getattr(user, "basketball_position", None) or "").strip()
    specialization_label = (
        f"{sport_spec_raw} ({bball_pos_raw})" if sport_spec_raw and bball_pos_raw
        else (sport_spec_raw or bball_pos_raw or None)
    )

    recovery = _assessment_value(assessment, "recovery_score")
    hours = _assessment_value(assessment, "availability_hours_per_week")
    exercise_limit = _exercise_limit(strength_level, recovery, hours, len(selected_days))
    try:
        _hours_per_day_tight = hours is not None and (float(hours) / max(1, len(selected_days))) < 0.75
    except (TypeError, ValueError):
        _hours_per_day_tight = False
    _tight_time_budget = (
        (session_duration_minutes is not None and session_duration_minutes <= 45)
        or _hours_per_day_tight
    )

    base_calories = user.calories_target
    if not base_calories:
        from app.legacy_routes import calc_calories
        base_calories = calc_calories(user)

    meals_per_day = getattr(user, "meals_per_day", 3) or 3
    meal_slots = _meal_slots(max(3, min(5, int(meals_per_day))))

    volume_targets = _volume_targets(strength_level)
    volume_sets: dict[str, int] = {m: 0 for m in volume_targets}
    secondary_volume: dict[str, float] = {m: 0.0 for m in volume_targets}
    weekly_sets: dict[str, int] = {g: 0 for g in _SUMMARY_GROUPS}
    weekly_sessions: dict[str, int] = {g: 0 for g in _SUMMARY_GROUPS}

    # -- Śledzenie objętości na poziomie grup nadrzędnych (np. "barki" =
    # side_delts + front_delts + rear_delts)  -  zapobiega przeciążeniu grupy
    # przez sumę podgrup, gdy każda podgrupa osobno mieści się w suficie.
    group_volume_sets: dict[str, int] = {g: 0 for g in _SUMMARY_GROUPS}
    _ceiling_by_group: dict[str, int] = {}

    _GROUP_TO_VOLUME_KEY = {
        "klatka": "chest", "plecy": "back", "barki": "side_delts",
        "biceps": "biceps", "triceps": "triceps", "nogi": "quads", "brzuch": "abs",
    }
    # Pełne mapowanie klucza objętości (podgrupa) na grupę nadrzędną  -  używane
    # do obliczania sufitów grupowych i śledzenia objętości per grupa.
    _VOLUME_KEY_TO_GROUP: dict[str, str] = {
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
        "glutes": "nogi",
        "calves": "nogi",
    }

    # Unified allocation: maintenance floor + priority-weighted target, hard ceiling.
    goal_factor = _goal_volume_factor(getattr(user, "goal", None))
    goal_category = _goal_category(getattr(user, "goal", None))
    allocated_volumes = _compute_allocated_volumes(volume_targets, priority_scores, goal_factor)
    # --- H-GEN-VOLUME: alokacja objętości per partia ---
    _event(
        "volume_allocation",
        inputs={
            "goal": getattr(user, "goal", None),
            "goal_category": goal_category,
            "goal_factor": goal_factor,
            "priority_scores": dict(priority_scores),
        },
        outputs={
            "allocated_by_muscle": {
                k: int(v.get("allocated", 0)) if isinstance(v, dict) else int(v)
                for k, v in allocated_volumes.items()
            },
            "ceiling_by_muscle": {
                k: int(d.get("ceiling", 0)) if isinstance(d, dict) else int(d)
                for k, d in allocated_volumes.items()
            },
        },
    )
    ceiling_by_muscle = {m: d["ceiling"] for m, d in allocated_volumes.items()}
    allocated_by_muscle = {m: d["allocated"] for m, d in allocated_volumes.items()}

    # Sufity na poziomie grup nadrzędnych. Suma sufitów podgrup dałaby
    # absurdalnie wysokie limity (np. barki = side_delts+front_delts+rear_delts
    # = 15+15+12 = 42), co nie ograniczałoby nic. Zamiast tego stosujemy
    # rozsądne absolutne limity tygodniowe per grupa nadrzędna. Dla grup
    # z jedną podgrupą limit jest taki sam jak sufit tej podgrupy.
    _GROUP_CEILING_CAPS: dict[str, int] = {
        "klatka": 17,
        "plecy": 20,
        "barki": 26,
        "brzuch": 10,
        "nogi": 32,
        "biceps": 12,
        "triceps": 12,
    }
    for sg, ceiling in ceiling_by_muscle.items():
        grp = _VOLUME_KEY_TO_GROUP.get(sg, "")
        if grp:
            if grp in _GROUP_CEILING_CAPS:
                # Grupy z wieloma podgrupami: sztywny cap zamiast sumy.
                _ceiling_by_group[grp] = _GROUP_CEILING_CAPS[grp]
            else:
                # Grupa z jedną podgrupą: sufit taki jak podgrupy.
                _ceiling_by_group[grp] = max(_ceiling_by_group.get(grp, 0), ceiling)

    # --- Priorytetowe przydzielanie objętości ---
    # Grupy niskopriorytetowe (score < 5) otrzymują niższy sufit grupowy,
    # zbliżony do podłogi, aby zwolnić budżet dla priorytetowych partii.
    # Grupy wysokopriorytetowe (score >= 7) zachowują pełny sufit.
    _GROUP_TO_VOLUME_KEYS: dict[str, list[str]] = {}
    for _vk, _grp in _VOLUME_KEY_TO_GROUP.items():
        _GROUP_TO_VOLUME_KEYS.setdefault(_grp, []).append(_vk)

    for _grp, _cap in list(_ceiling_by_group.items()):
        _score = priority_scores.get(_grp, 0)
        _sub_keys = _GROUP_TO_VOLUME_KEYS.get(_grp, [])
        _grp_floor = sum(volume_targets.get(_sk, (0, 0))[0] for _sk in _sub_keys)
        _grp_target = sum(volume_targets.get(_sk, (0, 0))[1] for _sk in _sub_keys)
        if _score < 5 and _grp in _GROUP_CEILING_CAPS:
            # Niski priorytet: sufit bliżej podłogi (maximum 50% powyżej podłogi).
            _new_cap = max(_grp_floor, int(_grp_floor * 1.5))
            _ceiling_by_group[_grp] = min(_cap, _new_cap)
        elif _score >= 7 and _grp in _GROUP_CEILING_CAPS:
            # Wysoki priorytet: zachowaj oryginalny sufit (nie podnosz go).
            pass

    # Dostosuj indywidualne przydziały podgrup do priorytetów:
    # niskopriorytetowe otrzymują tylko podłogę (z małym zapasem),
    # wysokopriorytetowe zachowują obliczony przydział (nie podbijamy wyżej).
    for _sg, _alloc in list(allocated_by_muscle.items()):
        _grp = _VOLUME_KEY_TO_GROUP.get(_sg, "")
        _score = priority_scores.get(_grp, 0) if _grp else 0
        _low, _high = volume_targets.get(_sg, (0, 0))
        if _score < 5 and _grp:
            # Niski priorytet: obniż przydział do podłogi (z małym zapasem).
            allocated_by_muscle[_sg] = max(_low, min(_alloc, _low + 2))

    # --- Tygodniowy plan objętości (warstwa decyzyjna przed wypełnianiem slotów) ---
    # Wyznaczamy budżet serii bezpośrednich per podgrupa i per sesję oraz
    # budżet łączny sesji (z limitu czasu), zanim pętla slotów zacznie dobierać
    # ćwiczenia. Dzięki temu tydzień jest planowany jako całość, a nie slot po
    # slocie niezależnie.
    _day_infos: list[dict[str, Any]] = []
    _session_subgroups: dict[str, set[str]] = {}
    _session_demand: dict[str, dict[str, int]] = {}
    _session_types: dict[str, str] = {}
    _REAR_DELT_IDS = {"face_pull", "rear_delt_fly", "band_pull_apart"}
    for _day_name in selected_days:
        _is_sport_day = _day_name in sport_days
        _fatigued_region = _cross_day_sport_fatigue_region(
            _day_name, sport_focus, sport_days, sport_intensities, sport_windows
        )
        _leg_fatigue = (
            _day_has_high_lower_body_sport_load(
                _day_name, sport_focus, sport_days, sport_intensities
            )
            or _fatigued_region == "nogi"
        )
        _day_infos.append(
            {
                "day": _day_name,
                "leg_fatigue": _leg_fatigue,
                "is_sport_day": _is_sport_day,
                "duration_minutes": session_duration_minutes,
            }
        )
        # Podgrupy trenowane w tej sesji i szacowane zapotrzebowanie per slot,
        # by tygodniowy budżet rozkładał się proporcjonalnie do struktury szablonu
        # (np. upper_b z 2 slotami klatki nie jest przycinane przez upper_a z 1 slotem).
        _template_for_day = SPLIT_TEMPLATES[split_key][len(_day_infos) - 1]
        _sg: set[str] = set()
        _dm: dict[str, int] = {}
        _slots_for_day = (
            SLOT_TEMPLATES.get(f"{_template_for_day}_beginner", SLOT_TEMPLATES[_template_for_day])
            if strength_level == "beginner" and _template_for_day in ("upper_a", "upper_b")
            else SLOT_TEMPLATES.get(_template_for_day, [])
        )
        for _slot in _slots_for_day:
            _grp = _slot.get("group", "")
            _pat = _slot.get("pattern", "")
            _kind = _slot.get("kind", "")
            _pids = set(_slot.get("prefer_ids") or [])
            _slot_sets = int(_slot.get("sets") or (4 if _kind == "compound" else 3))
            _slot_sgs: set[str] = set()
            if _grp == "klatka":
                _slot_sgs = {"chest"}
            elif _grp == "plecy":
                _slot_sgs = {"back"}
            elif _grp == "barki":
                if _kind == "compound" or _pat == "vertical_push":
                    _slot_sgs = {"front_delts"}
                elif _pids and _pids <= _REAR_DELT_IDS:
                    _slot_sgs = {"rear_delts"}
                else:
                    _slot_sgs = {"side_delts"}
            elif _grp == "nogi":
                if _slot.get("calf_slot") or "standing_calf_raise" in _pids:
                    _slot_sgs = {"calves"}
                elif _pat == "hinge":
                    _slot_sgs = {"hamstrings", "glutes"}
                elif _pat == "squat":
                    _slot_sgs = {"quads"}
                elif _pids & {"leg_curl"}:
                    _slot_sgs = {"hamstrings"}
                else:
                    _slot_sgs = {"quads", "hamstrings"}
            elif _grp == "brzuch":
                _slot_sgs = {"abs"}
            elif _grp == "biceps":
                _slot_sgs = {"biceps"}
            elif _grp == "triceps":
                _slot_sgs = {"triceps"}
            _sg.update(_slot_sgs)
            for _s_key in _slot_sgs:
                _dm[_s_key] = _dm.get(_s_key, 0) + _slot_sets
        _session_subgroups[_day_name] = _sg
        _session_demand[_day_name] = _dm
        _session_types[_day_name] = _template_for_day

    weekly_plan = build_weekly_volume_plan(
        _day_infos,
        volume_targets,
        ceiling_by_muscle,
        allocated_by_muscle,
        priority_scores,
        strength_level,
        session_duration_minutes,
        exercise_limit,
        session_subgroups=_session_subgroups,
        session_demand=_session_demand,
        session_types=_session_types,
    )

    days: list[dict] = []
    used_names_global: set[str] = set()
    weekly_pattern_muscle_usage: dict[tuple[str, str], int] = {}
    templates_used_this_week: set[str] = set()
    day_index = 0
    diagnostics: list[str] = list(schedule_notes)
    tracked_shortfalls: dict[str, str] = {}

    is_bodyweight_plan = not has_equipment_preset
    is_single_day = len(selected_days) == 1
    is_beginner = strength_level == "beginner"
    is_intermediate = strength_level == "intermediate"

    # Użytkownicy niepełnoletni: submaximal effort, brak testów maksymalnych,
    # przyrosty obciążeń tylko stopniowe, technika nad objętością.
    if is_minor:
        diagnostics.append(
            "Plan dla użytkownika niepełnoletniego: wysiłek submaksymalny, "
            "brak testów 1RM ani treningu do upadku, przyrosty obciążeń "
            "tylko stopniowe, technika nad objętością."
        )

    # R24: masa wlasna bez drazka/stolu/gum - dodaj komunikat diagnostyczny
    _PULL_EQUIPMENT = {"pullup_bar", "table_or_low_bar", "bands"}
    if is_bodyweight_plan and not (equipment & _PULL_EQUIPMENT):
        diagnostics.append(
            "Brak ćwiczeń ciągnących bez drążka, stołu lub gum. "
            "Dodaj sprzęt w profilu, aby plan zawierał wiosłowanie i podciąganie."
        )
    if blocked_contraindications:
        diagnostics.append(
            "Uwzględniono ograniczenia zdrowotne/przeciwwskazania: "
            + ", ".join(sorted(blocked_contraindications))
            + "."
        )
        # --- Diagnostyka: mapuj contre-indykacje na konkretne ćwiczenia ---
        _blocked_by_tag: dict[str, list[str]] = {}
        for tag in blocked_contraindications:
            _blocked_by_tag[tag] = []
        for _ex in list_exercises():
            _ex_tags = set(getattr(_ex, "contraindications", []) or [])
            for tag in blocked_contraindications:
                if tag in _ex_tags:
                    _blocked_by_tag[tag].append(_ex.name_pl or _ex.name)
        for tag, exercises_blocked in _blocked_by_tag.items():
            record_contraindication_block(
                tag=tag,
                exercises_blocked=exercises_blocked,
                source="health_limitations",
            )
    if specialization_label:
        diagnostics.append(
            f"Uwzględniono specjalizację sportową: {specialization_label}."
        )

    calf_sessions_in_full_body = 0  # R21: licznik sesji ze wspięciami w full_body
    day_equipment_map: dict[str, set[str]] = {}
    day_locations_map: dict[str, list[dict[str, Any]]] = {}
    has_explicit_loc_days = any(
        isinstance(loc, dict) and bool(loc.get("days"))
        for loc in (training_locations or [])
    )

    for day_name in selected_days:
        if training_locations:
            if has_explicit_loc_days:
                matched_locs = [
                    loc for loc in training_locations
                    if isinstance(loc, dict) and day_name in (loc.get("days") or [])
                ]
            else:
                matched_locs = [training_locations[day_index % len(training_locations)]]
        else:
            matched_locs = []
        day_locations_map[day_name] = matched_locs

        day_equipment = set(equipment)
        merged_loc_eq: set[str] = set()
        for loc in matched_locs:
            if isinstance(loc, dict) and isinstance(loc.get("equipment"), list) and loc.get("equipment"):
                merged_loc_eq.update(_equipment_aliases([str(x) for x in loc["equipment"]]))
        if merged_loc_eq:
            day_equipment = merged_loc_eq
        elif has_explicit_loc_days and not matched_locs:
            # Użytkownik ma jawny harmonogram lokalizacji, ale ten dzień nie ma
            # przypisanej żadnej lokalizacji — nie rozszerzamy po cichu o inne lokalizacje (np. siłownię).
            day_equipment = {"bodyweight", "mat"}
            diagnostics.append(
                f"Dzień {day_name}: brak przypisanej lokalizacji treningowej — ograniczono dobór do ćwiczeń bez sprzętu (bodyweight)."
            )
        day_equipment_map[day_name] = day_equipment
        day_has_equipment_preset = ("gym" in day_equipment) or ("dumbbell" in day_equipment)
        is_sport_day = day_name in sport_days
        # Zmęczenie krzyżowe: jeśli poprzedni dzień kalendarzowy był dniem sportowym
        # o intensywności demanding z wysokim obciążeniem danej partii, należy
        # łagodnie obciążyć tę partię w dzisiejszej sesji siłowej. Nieznana
        # intensywność lub brak danych sportowych = brak zmęczenia krzyżowego.
        fatigued_region = _cross_day_sport_fatigue_region(
            day_name, sport_focus, sport_days, sport_intensities, sport_windows
        )
        if fatigued_region == "nogi":
            diagnostics.append(
                f"Dzień {day_name}: zmęczenie krzyżowe po sportowym treningu nóg "
                f"({sport_focus}) z poprzedniego dnia  -  zmniejszono objętość dolnej części ciała."
            )
        template_idx = day_index % len(template_names)
        template_name = SPLIT_TEMPLATES[split_key][template_idx] if False else template_names[template_idx]
        if is_beginner and template_name in ("upper_a", "upper_b"):
            slots = SLOT_TEMPLATES.get(f"{template_name}_beginner", SLOT_TEMPLATES[template_name])
        else:
            slots = SLOT_TEMPLATES[template_name]

        # W splicie full_body_3 trzeci dzień używa tego samego szablonu co pierwszy
        # (full_body_a). Gdy szablon się powtarza w tym tygodniu, nie auto-wybieraj
        # ponownie ćwiczeń z prefer_ids (np. unoszenie bokiem, łyżki), gdy już się
        # pojawiły  -  upuść_slot zamiast podstawiać ćwiczenie, które zaburzyłoby bilans
        # pchnięcia/ciągnięcia. Pozostałe splitach powtórzenia stapeli są wymagane
        # do objętości i częstotliwości (R5, R29).
        is_repeat_template = (
            split_key == "full_body_3"
            and template_name in templates_used_this_week
        )

        used_patterns_in_session: dict[str, int] = {}
        used_primary_muscles_in_session: dict[str, int] = {}
        used_families_in_session: set[str] = set()
        used_names_session: set[str] = set()
        session_minutes_so_far: float = _WARMUP_MIN_PER_SESSION if session_duration_minutes is not None else 0.0
        if is_bodyweight_plan:
            exclude_names = set(used_names_global)
        else:
            exclude_names = set()
            # W sesjach dolnych (lower_a/lower_b) dopuszczamy powtorzenie cwiczenia
            # jesli jego primary grupa mięśniowa jest ponizej celu objętościowego
            # (np. dwugłowe w drugiej sesji dolnej po tym, jak RDL zostal uzyty w pierwszej).
            lower_split = template_name in ("lower_a", "lower_b")
            for name in used_names_global:
                ex = get_exercise(name)
                if ex is None:
                    continue
                if getattr(ex, "allow_repeat_across_sessions", False):
                    continue  # juz dozwolone do powtorzen
                should_exclude = True
                if lower_split and ex.primary_muscles:
                    sg = _volume_subgroup(ex.primary_muscles)
                    if sg and sg in volume_sets and sg in volume_targets:
                        low, _ = volume_targets[sg]
                        if volume_sets.get(sg, 0) < low:
                            should_exclude = False  # potrzebne do pokrycia poniżej celu objętości
                if should_exclude:
                    exclude_names.add(name)
        session_isolation_ids: set[str] = set()

        selected_exercises: list[dict[str, Any]] = []
        first_compound_done = False
        session_limit = exercise_limit if is_beginner else (8 if template_name in ("upper_a", "upper_b") else exercise_limit)
        # Dni sportowe nie automatycznie skracają całej sesji siłowej.
        # Obciążenie specyficzne dla partii ciała oraz redukcje objętości są
        # obsługiwane w późniejszych etapach integracji sport-regeneracja.
        def _slot_sg_key(_sl: dict[str, Any]) -> str | None:
            if _sl.get("subgroup"):
                return str(_sl["subgroup"])
            _g = _sl.get("group", "")
            _pids = _sl.get("prefer_ids") or []
            if _sl.get("calf_slot") or "standing_calf_raise" in _pids:
                return "calves"
            for _pid in _pids:
                _peo = get_exercise(_pid)
                if _peo and _peo.primary_muscles:
                    _psg = _volume_subgroup(_peo.primary_muscles)
                    if _psg:
                        return _psg
            if _g == "barki":
                if set(_pids) & {"face_pull", "rear_delt_fly", "band_pull_apart", "reverse_fly_db"}:
                    return "rear_delts"
                return "front_delts" if _sl.get("kind") == "compound" or _sl.get("pattern") == "vertical_push" else "side_delts"
            if _g == "nogi":
                return "hamstrings" if _sl.get("pattern") == "hinge" else "quads"
            return {"klatka": "chest", "plecy": "back", "biceps": "biceps", "triceps": "triceps", "brzuch": "abs"}.get(_g)
        for slot_idx, slot in enumerate(slots):
            if len(selected_exercises) >= session_limit:
                for _rem_sl in slots[slot_idx:]:
                    _rsk = _slot_sg_key(_rem_sl)
                    if _rsk and _rsk not in tracked_shortfalls:
                        tracked_shortfalls[_rsk] = f"osiągnięto limit {session_limit} ćwiczeń w sesji ({day_name})"
                break
            if session_duration_minutes is not None and session_minutes_so_far >= session_duration_minutes:
                for _rem_sl in slots[slot_idx:]:
                    _rsk = _slot_sg_key(_rem_sl)
                    if _rsk and _rsk not in tracked_shortfalls:
                        tracked_shortfalls[_rsk] = f"osiągnięto limit czasu sesji {session_duration_minutes} min ({day_name})"
                break
            # Kopia slota, aby priorytetowe dostosowanie serii nie mutowało szablonu.
            slot = dict(slot)
            # R21: wspięcia na palce maks 1 sesja/tyg w full_body (chyba że cel łydki)
            # W powtórzonym szablonie full_body (np. Piątek) pomiń 3. w tygodniu
            # slot hinge, jeśli nogi i pośladki mają niski priorytet (<=4 / <=3)
            # i w tygodniu były już co najmniej 2 ćwiczenia hinge — zwalnia to
            # miejsce na priorytetową pracę górnej części ciała (np. biceps/tylne barki).
            if (
                is_repeat_template
                and "full_body" in template_name
                and slot.get("pattern") == "hinge"
                and priority_scores.get("nogi", 5) <= 4
                and priority_scores.get("pośladki", 5) <= 3
            ):
                _hinge_count = sum(
                    1 for _d in days if _d["day_type"] != "rest"
                    for _e in _d["workout"]["exercises"]
                    if (_eo := get_exercise(_e.get("exercise_id", _e["name"]))) is not None
                    and _eo.movement_pattern == "hinge"
                )
                if _hinge_count >= 2:
                    tracked_shortfalls.setdefault(
                        "hamstrings",
                        f"pominięto 3. slot hinge w {day_name} (niski priorytet nóg/pośladków, 2 hinge już w tygodniu)",
                    )
                    continue
            if (
                is_repeat_template
                and "full_body" in template_name
                and slot.get("pattern") == "squat"
                and priority_scores.get("nogi", 5) <= 3
                and priority_scores.get("pośladki", 5) <= 3
                and volume_sets.get("quads", 0) >= 3
                and volume_sets.get("glutes", 0) >= 3
            ):
                tracked_shortfalls.setdefault(
                    "quads",
                    f"pominięto powtórzony slot przysiadu w {day_name} (niski priorytet nóg/pośladków, miejsce dla innych partii)",
                )
                continue
            if slot.get("calf_slot") and "full_body" in template_name:
                calves_target_low = volume_targets.get("calves", (0, 0))[0]
                calves_actual = volume_sets.get("calves", 0)
                # Priorytet samej podgrupy łydek, nie ogólnej kategorii nóg.
                calves_polish = _VOLUME_KEY_TO_POLISH.get("calves", "łydki")
                calves_high_prio = priority_scores.get(calves_polish, 0) >= 7
                if calf_sessions_in_full_body >= 1 and (calves_actual >= calves_target_low or not calves_high_prio):
                    tracked_shortfalls.setdefault(
                        "calves",
                        f"limit 1 sesji łydek w full_body przy priorytecie < 7 ({day_name})",
                    )
                    continue

            # Obciążenie sportowe: w dniach z wysokim obciążeniem nóg (np.
            # demanding koszykówka) oraz w dniu po takim treningu sportowym
            # (zmęczenie krzyżowe) pomijaj izolacje nóg, aby nie nakładać
            # dodatkowego zmęczenia dolnej części ciała. Ćwiczenia złożone
            # nóg zostają  -  nie usuwamy całego treningu nóg.
            leg_fatigue = _day_has_high_lower_body_sport_load(
                day_name, sport_focus, sport_days, sport_intensities
            ) or fatigued_region == "nogi"
            if (
                slot.get("kind") == "isolation"
                and slot.get("group") == "nogi"
                and leg_fatigue
            ):
                _lsk = _slot_sg_key(slot)
                if _lsk:
                    tracked_shortfalls.setdefault(_lsk, f"zmęczenie krzyżowe nóg po treningu sportowym ({day_name})")
                continue

            # Planer objętości: jeśli objętość skuteczna podgrupy (główne + pomocnicze)
            # przekroczy twardy sufit tygodniowy, pomiń slot izolacji. Priorytet nigdy
            # nie omija sufitu.
            if slot.get("kind") == "isolation":
                target_sg = None
                p_ids = slot.get("prefer_ids") or []
                if "standing_calf_raise" in p_ids:
                    target_sg = "calves"
                elif "face_pull" in p_ids or "rear_delt_fly" in p_ids or "band_pull_apart" in p_ids:
                    target_sg = None  # Tył barku nie jest blokowany przez side_delts
                elif slot.get("group") == "barki":
                    target_sg = "side_delts"
                elif slot.get("group") == "triceps":
                    target_sg = "triceps"
                elif slot.get("group") == "biceps":
                    target_sg = "biceps"
                elif slot.get("group") == "klatka":
                    target_sg = "chest"
                if target_sg and target_sg in volume_targets:
                    est_sets = slot.get("sets") or 3
                    # Uwzględnij możliwy bonus serii za wysoki priorytet (poniżej).
                    if (
                        priority_scores
                        and target_sg
                    ):
                        group_label = _VOLUME_KEY_TO_GROUP.get(target_sg, "")
                        score = priority_scores.get(group_label, 0)
                        if score >= 7:
                            est_sets += 1
                    # Twardy sufit objętości skutecznej: główne 1.0 + pomocnicze 0.35.
                    # Priorytet nigdy nie omija limitu, z wyjątkiem ochrony R19
                    # (biceps/triceps potrzebują >= 2 sesji w planach >= 4 dni).
                    effective_ceiling = int(volume_targets[target_sg][1] * CEILING_FACTOR)
                    effective_before = volume_sets.get(target_sg, 0) + secondary_volume.get(target_sg, 0.0)
                    allow_ceiling_breach = False
                    if (
                        target_days >= 4
                        and target_sg in ("biceps", "triceps")
                        and template_names
                    ):
                        remaining_of_type = sum(
                            1 for t in template_names[day_index:] if t == template_name
                        )
                        if remaining_of_type <= 1:
                            # Ostatnia sesja tego typu w tygodniu  -  zezwól na
                            # przekroczenie sufitu o jeden slot, aby zachować >=2 sesje.
                            allow_ceiling_breach = True
                    if not allow_ceiling_breach and effective_before + est_sets > effective_ceiling:
                        tracked_shortfalls.setdefault(
                            target_sg,
                            f"osiągnięto sufit objętości efektywnej ({effective_ceiling} serii) w sesji {day_name}",
                        )
                        continue
            # Dostosuj serie izolacji do priorytetu mięśnia (tylko gdy użytkownik zadeklarował priorytety).
            # Wysoki priorytet zwiększa serie; niski lub brak priorytetu nigdy nie obniża poniżej bazy.
            # Bonusa nie stosuje się, gdyby przekroczył zadebrany limit czasu sesji.
            if (
                slot.get("kind") == "isolation"
                and priority_scores
                and target_sg
                and (session_duration_minutes is None or session_minutes_so_far + 3.0 <= session_duration_minutes)
            ):
                group_label = _VOLUME_KEY_TO_GROUP.get(target_sg, "")
                score = priority_scores.get(group_label, 0)
                if score >= 7:
                    base_sets = slot.get("sets") or 3
                    slot["sets"] = base_sets + 1
            _slot_rejections: list[dict[str, Any]] = []
            ex = _fill_slot(
                slot, pool, day_equipment, avoid_exercises, strength_level,
                used_names_session, used_patterns_in_session,
                used_primary_muscles_in_session, used_families_in_session,
                exclude_names, day_has_equipment_preset,
                session_isolation_ids, template_name, used_names_global,
                weekly_pattern_muscle_usage,
                volume_sets, secondary_volume,
                allocated_by_muscle, ceiling_by_muscle,
                weekly_remaining=weekly_plan.weekly_remaining,
                priority_scores=priority_scores,
                goal_category=goal_category,
                is_repeat_template=is_repeat_template,
                is_minor=is_minor,
                blocked_contraindications=blocked_contraindications,
                continuity_keys=continuity_keys,
                _rejection_log=_slot_rejections,
                _diag_day_name=day_name,
                _diag_slot_idx=slot_idx,
            )
            if ex is None:
                # Fallback dla masy własnej: to samo mięsień, inny wzorzec.
                if is_bodyweight_plan or not day_has_equipment_preset:
                    group = slot["group"]
                    ex = _bodyweight_fallback(
                        group, pool, day_equipment, avoid_exercises, strength_level,
                        used_names_session, used_patterns_in_session,
                        used_primary_muscles_in_session, used_families_in_session,
                        exclude_names, day_has_equipment_preset,
                        slot.get("pattern"), used_names_global,
                        blocked_contraindications=blocked_contraindications,
                    )
                # Na powtórzonym szablonie (full_body_3) spróbuj innego ćwiczenia dla
                # tej samej partii, gdy _fill_slot zwróci None (np. gdy ćwiczenie
                # było już użyte wcześniej w tygodniu). Dotyczy zarówno ćwiczeń
                # złożonych jak i izolacji  -  izolacje nie są już pomijane bez
                # próby znalezienia sensownej alternatywy.
                if ex is None and is_repeat_template:
                    ex = _find_alternative_for_group(
                        slot["group"], pool, day_equipment, avoid_exercises, strength_level,
                        used_names_session, used_patterns_in_session,
                        used_primary_muscles_in_session, used_families_in_session,
                        exclude_names, day_has_equipment_preset,
                        session_isolation_ids, slot.get("pattern"), used_names_global,
                        slot.get("kind"), goal_category,
                        blocked_contraindications=blocked_contraindications,
                    )
                if ex is None:
                    _fsk = _slot_sg_key(slot)
                    if _fsk:
                        _rej_reasons = {str(r.get("reason", "")).lower() for r in _slot_rejections}
                        if is_repeat_template and slot.get("prefer_ids"):
                            tracked_shortfalls.setdefault(
                                _fsk,
                                f"powtórzony szablon ({template_name}) — brak nowego wariantu w {day_name}",
                            )
                        elif any("equipment" in rr or "sprzęt" in rr for rr in _rej_reasons):
                            tracked_shortfalls.setdefault(
                                _fsk,
                                f"brak wymaganego sprzętu w sesji {day_name}",
                            )
                        elif any("level" in rr or "poziom" in rr for rr in _rej_reasons):
                            tracked_shortfalls.setdefault(
                                _fsk,
                                f"brak ćwiczeń dla poziomu {strength_level} w sesji {day_name}",
                            )
                        elif any("avoid" in rr or "contraind" in rr or "przeciw" in rr for rr in _rej_reasons):
                            tracked_shortfalls.setdefault(
                                _fsk,
                                f"przeciwwskazania lub wykluczenia użytkownika w sesji {day_name}",
                            )
                        else:
                            tracked_shortfalls.setdefault(
                                _fsk,
                                f"brak pasującego ćwiczenia w sesji {day_name}",
                            )
                    continue
            # --- H-GEN-SLOT: wynik doboru ćwiczenia na slocie ---
            _event(
                "slot_selection",
                decision="filled" if ex is not None else "skipped",
                inputs={
                    "day": day_name,
                    "slot_idx": slot_idx,
                    "pattern": slot.get("pattern"),
                    "group": slot.get("group"),
                    "kind": slot.get("kind"),
                    "prefer_ids": slot.get("prefer_ids"),
                    "is_repeat_template": is_repeat_template,
                    "slot_sets": slot.get("sets"),
                },
                outputs={
                    "exercise_id": ex.get("exercise_id") if ex else None,
                    "exercise_name": ex.get("name") if ex else None,
                    "chosen": ex is not None,
                },
            )
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            if ex_obj and ex_obj.id in {"lateral_raise", "rear_delt_fly", "face_pull", "front_raise"}:
                session_isolation_ids.add(ex_obj.id)
            is_compound = ex_obj is not None and ex_obj.type != "isolation"
            is_first_compound = (not first_compound_done) and is_compound
            sets_val = slot.get("sets") or _parse_sets(ex.get("sets"), is_first_compound)
            if (
                not is_compound
                and slot.get("group") == "biceps"
                and priority_scores.get("biceps", 0) >= 9
                and sets_val < 4
            ):
                sets_val = 4

            # -- Sufit objętości na poziomie grupy nadrzędnej --
            # Jeśli ćwiczenie popchnie sumę objętości całej grupy (np. "barki"
            # = side_delts + front_delts + rear_delts) powyżej sufitu grupowego,
            # ogranicz serie lub pomiń ćwiczenie. Zapobiega to przeciążeniu grupy
            # przez sumę podgrup, gdy każda podgrupa osobno mieści się w suficie.
            if ex_obj:
                _group_key = _summary_group(ex_obj.primary_muscles) if ex_obj.primary_muscles else ""
                if _group_key and _group_key in _ceiling_by_group:
                    _group_ceiling = _ceiling_by_group[_group_key]
                    _group_current = group_volume_sets.get(_group_key, 0)
                    _group_after = _group_current + sets_val
                    if _group_after > _group_ceiling:
                        # Spróbuj obniżyć serie do miejsca w suficie grupowym.
                        _room = _group_ceiling - _group_current
                        if _room <= 0:
                            # Grupa wyczerpana  -  pomiń slot.
                            continue
                        sets_val = min(sets_val, _room)
                        if sets_val <= 0:
                            continue
            if is_beginner:
                pm = ex_obj.primary_muscles[0] if ex_obj and ex_obj.primary_muscles else ""
                sg = _volume_subgroup(ex_obj.primary_muscles) if ex_obj and ex_obj.primary_muscles else None
                # Nogi dla początkujących zawsze max 3 serie (regeneracja, technika);
                # priorytet "nogi" nie zwiększa serii compound dolnej części ciała.
                if sg in ("quads", "hamstrings", "calves", "glutes"):
                    sets_val = min(sets_val, 3)
                elif pm != "chest":
                    # Wysoki priorytet górnej partii pozwala na 4 serie nawet na poziomie beginner.
                    priority_score = 0
                    if priority_scores:
                        pg = _MUSCLE_TO_SUMMARY_GROUP.get(pm, "")
                        priority_score = priority_scores.get(pg, 0)
                        if priority_score == 0:
                            for sm in (ex_obj.secondary_muscles or []):
                                sm_g = _MUSCLE_TO_SUMMARY_GROUP.get(sm, "")
                                sm_score = priority_scores.get(sm_g, 0)
                                if sm_score > priority_score:
                                    priority_score = sm_score // 2
                    if priority_score < 7:
                        sets_val = min(sets_val, 3)
            if (is_beginner or is_minor) and ex_obj and ex_obj.id == "negative_pullup":
                sets_val = min(sets_val, 2)
            if is_beginner and ex_obj and "calves" in (ex_obj.primary_muscles or []):
                if sets_val > 2:
                    tracked_shortfalls.setdefault(
                        "calves",
                        "limit 2 serii na ćwiczenie łydek dla początkującego oraz max 1 sesja w full_body",
                    )
                sets_val = min(sets_val, 2)
            # Zmęczenie krzyżowe z poprzedniego dnia sportowego: zmniejsz serie
            # złożonych nóg o jedną (minimum 1), aby dać dolnej części ciała czas
            # na regenerację, nie usuwając jednak całego wzorca ruchu.
            if (
                is_compound
                and fatigued_region == "nogi"
                and slot.get("group") == "nogi"
                and sets_val > 1
            ):
                sets_val -= 1
            # Eksplozywność: niski dystans objętościowy, maksymalnie 3 serie na
            # ćwiczenie balistyczne, aby nie przerodzić się w wysokonapięciowe
            # kondycjonowanie. Jakość ruchu nad ilością  -  nie maksymalne liftingi.
            if goal_category == "explosiveness" and ex_obj and _is_explosive_exercise(ex_obj):
                sets_val = min(sets_val, 3)

            # Warstwa tygodniowa: ogranicz serie bezpośrednie podgrupy do
            # budżetu sesji, łącznego budżetu sesji (czas) oraz pozostałego
            # tygodniowego budżetu (hard limit). Żadne ćwiczenie  -  złożone
            # ani izolacyjne  -  nie może przekroczyć tygodniowego budżetu.
            _weekly_subgroup = (
                _volume_subgroup(ex_obj.primary_muscles) if ex_obj and ex_obj.primary_muscles else None
            )
            # Ćwiczenia hinge na prostowniki (np. back_extension, bodyweight_good_morning)
            # nie zużywają sesyjnego budżetu ciągnięcia górnych pleców, ale nie mogą
            # przekroczyć sufitu tygodniowego dla "back".
            _is_lower_back_hinge = bool(
                ex_obj and ex_obj.movement_pattern == "hinge" and _weekly_subgroup == "back"
            )
            if _weekly_subgroup and _weekly_subgroup in volume_targets:
                _sess_cap = remaining_for_session(weekly_plan, day_name, _weekly_subgroup)
                _total_cap = total_remaining_for_session(weekly_plan, day_name)
                _weekly_cap = remaining_weekly(weekly_plan, _weekly_subgroup)
                _ceil_rem = max(0, int(ceiling_by_muscle.get(_weekly_subgroup, 0) - volume_sets.get(_weekly_subgroup, 0)))
                if _is_lower_back_hinge:
                    _hard_cap = min(_total_cap, _ceil_rem) if _ceil_rem > 0 else 0
                elif _tight_time_budget:
                    if leg_fatigue and is_compound and slot.get("group") == "nogi":
                        _hard_cap = max(1, min(sets_val, _weekly_cap)) if _weekly_cap > 0 else 1
                    else:
                        _hard_cap = min(_sess_cap, _total_cap, _weekly_cap)
                else:
                    # Standardowy plan (bez restrykcji krótkiego czasu <45 min):
                    # - ćwiczenia złożone i core zachowują wzorzec ruchu (do _total_cap i sufitu);
                    # - izolacje szanują _sess_cap i _weekly_cap, dzieląc budżet gdy są 2 sloty
                    #   tej samej podgrupy w sesji (np. 2x biceps w pull), a izolacja nóg w lower_b
                    #   może dopełnić do sufitu min 2 seriami jeśli alloc był wyczerpany przez złożone.
                    if is_compound or slot.get("pattern") == "core":
                        _hard_cap = min(_total_cap, _ceil_rem) if (_total_cap > 0 and _ceil_rem > 0) else (1 if (leg_fatigue and is_compound) else 0)
                        if goal_category == "explosiveness" and is_compound and slot.get("group") == "nogi":
                            _hard_cap = min(_hard_cap, 3) if _hard_cap > 0 else 0
                    else:
                        _same_sub_ahead = sum(
                            1 for s2 in slots[slot_idx + 1:]
                            if s2.get("group") == slot.get("group")
                            and s2.get("kind") == slot.get("kind")
                            and (
                                slot.get("group") != "barki"
                                or (s2.get("prefer_ids") or []) == (slot.get("prefer_ids") or [])
                            )
                        )
                        if _same_sub_ahead > 0 and _sess_cap >= 2 * (_same_sub_ahead + 1):
                            sets_val = min(sets_val, max(2, _sess_cap // (_same_sub_ahead + 1)))
                        _hard_cap = min(_sess_cap, _total_cap, _weekly_cap)
                        if (
                            _hard_cap <= 1
                            and slot.get("group") == "nogi"
                            and set(slot.get("prefer_ids") or []) & {"leg_curl", "leg_extension"}
                            and _ceil_rem >= 2
                        ):
                            _hard_cap = min(_total_cap, 2, _ceil_rem)
                        if (
                            _hard_cap <= 1
                            and template_name == "pull"
                            and slot.get("group") == "biceps"
                            and _ceil_rem >= 2
                        ):
                            _hard_cap = min(_total_cap, 2, _ceil_rem)
                        if (
                            goal_category == "explosiveness"
                            and not _is_explosive_exercise(ex_obj)
                            and sets_val > 2
                        ):
                            sets_val = 2
                            _hard_cap = min(_hard_cap, 2)
                # Dla planu czysto z masą własną bez restrykcji czasu:
                # zachowaj ćwiczenia strukturalne i core mimo ciasnego budżetu.
                _skip_hard_cap = False
                if _hard_cap <= 0 and is_bodyweight_plan and not _tight_time_budget:
                    _hard_cap = 2 if sets_val >= 2 else 1
                if _hard_cap <= 0:
                    # Przed porzuceniem slotu spróbuj wzorca zastępczego
                    # (np. vertical_pull → horizontal_pull), jeśli slot go deklaruje
                    # i jeszcze nie próbowałem fallbacku.
                    fallback = slot.get("fallback_pattern")
                    if (
                        fallback
                        and fallback != slot.get("pattern")
                        and not slot.get("_fallback_tried")
                    ):
                        slot["_fallback_tried"] = True
                        _saved_pattern = slot["pattern"]
                        slot["pattern"] = fallback
                        slot.pop("fallback_pattern", None)
                        _ex_fb = _fill_slot(
                            slot, pool, day_equipment, avoid_exercises, strength_level,
                            used_names_session, used_patterns_in_session,
                            used_primary_muscles_in_session, used_families_in_session,
                            exclude_names, day_has_equipment_preset,
                            session_isolation_ids, template_name, used_names_global,
                            weekly_pattern_muscle_usage,
                            volume_sets, secondary_volume,
                            allocated_by_muscle, ceiling_by_muscle,
                            weekly_remaining=weekly_plan.weekly_remaining,
                            priority_scores=priority_scores,
                            goal_category=goal_category,
                            is_repeat_template=is_repeat_template,
                            is_minor=is_minor,
                            blocked_contraindications=blocked_contraindications,
                            continuity_keys=continuity_keys,
                            _diag_day_name=day_name,
                            _diag_slot_idx=slot_idx,
                        )
                        slot["pattern"] = _saved_pattern
                        if _ex_fb is not None:
                            ex = _ex_fb
                            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
                            # Fallback udany - przeskocz sprawdzenie hard_cap
                            # i przejdź bezpośrednio do przydziału serii.
                            _skip_hard_cap = True
                        else:
                            if _weekly_subgroup:
                                tracked_shortfalls.setdefault(_weekly_subgroup, f"wyczerpano budżet i brak alternatywy ({day_name})")
                            continue
                    else:
                        if _weekly_subgroup:
                            if _ceil_rem <= 0:
                                tracked_shortfalls.setdefault(_weekly_subgroup, f"osiągnięto sufit objętości ({ceiling_by_muscle.get(_weekly_subgroup, 0)} serii)")
                            elif _total_cap <= 0:
                                tracked_shortfalls.setdefault(_weekly_subgroup, f"osiągnięto limit serii w sesji {day_name} (czas {session_duration_minutes} min)")
                            elif _weekly_cap <= 0:
                                tracked_shortfalls.setdefault(_weekly_subgroup, f"wyczerpano tygodniowy budżet serii dla {_weekly_subgroup}")
                            else:
                                tracked_shortfalls.setdefault(_weekly_subgroup, f"wyczerpano budżet sesyjny w sesji {day_name}")
                        continue
                if not _skip_hard_cap:
                    sets_val = min(sets_val, _hard_cap)
                    if sets_val <= 0:
                        continue
                # Nie twórz bezwartościowych 1-seryjnych izolacji w normalnych sesjach
                # (wyjątek: skrajnie krótkie sesje / ciasny budżet, core dla niepełnoletnich lub masa własna).
                if (
                    sets_val == 1
                    and slot.get("kind") == "isolation"
                    and not _tight_time_budget
                    and not is_bodyweight_plan
                    and not (is_minor and _weekly_subgroup == "abs")
                ):
                    continue

            # --- H-GEN-SETS: liczba serii po wszystkich modyfikacjach ---
            _event(
                "set_allocation",
                decision="allocated",
                inputs={
                    "day": day_name,
                    "slot_idx": slot_idx,
                    "exercise_id": ex.get("exercise_id") if ex else None,
                    "exercise_name": ex.get("name") if ex else None,
                    "original_slot_sets": slot.get("sets"),
                    "is_beginner": is_beginner,
                    "fatigued_region": fatigued_region,
                    "goal_category": goal_category,
                    "is_explosive": bool(
                        ex_obj and _is_explosive_exercise(ex_obj)
                    ),
                    "is_compound": is_compound,
                    "is_first_compound": is_first_compound,
                },
                outputs={
                    "final_sets": sets_val,
                    "subgroup": _volume_subgroup(ex_obj.primary_muscles)
                    if ex_obj and ex_obj.primary_muscles
                    else None,
                },
            )

            ex_with_sets = dict(ex)
            ex_with_sets["sets"] = sets_val
            ex_with_sets["reps"] = _goal_reps_string(goal_category, ex_obj) if ex_obj else ex.get("reps", "")
            # Aktualizuj szacowany czas sesji (wykonanie + przerwy + przejście).
            _rest_sets = max(0, sets_val - 1)
            _rest_interval = _goal_rest_interval(goal_category)
            session_minutes_so_far += sets_val * _SET_EXECUTION_MIN + _rest_sets * _rest_interval + _TRANSITION_MIN
            if ex_obj and _is_unilateral_exercise(ex_obj):
                session_minutes_so_far += _UNILATERAL_EXTRA_MIN
            selected_exercises.append(ex_with_sets)
            # R21: policz sesje ze wspięciami na palce dopiero po faktycznym dodaniu ćwiczenia do sesji
            if "full_body" in template_name and ex_obj and "calves" in (ex_obj.primary_muscles or []):
                calf_sessions_in_full_body += 1
            used_names_session.add(ex["name"])
            used_names_global.add(ex["name"])
            if _weekly_subgroup and _weekly_subgroup in volume_targets and not _is_lower_back_hinge:
                record_sets(weekly_plan, day_name, _weekly_subgroup, sets_val)
            if is_compound:
                first_compound_done = True
                mp = ex_obj.movement_pattern
                used_patterns_in_session[mp] = used_patterns_in_session.get(mp, 0) + 1
            pm = ex_obj.primary_muscles[0] if ex_obj and ex_obj.primary_muscles else ""
            used_primary_muscles_in_session[pm] = used_primary_muscles_in_session.get(pm, 0) + 1
            fam = getattr(ex_obj, "family", None)
            if fam:
                used_families_in_session.add(fam)
            subgroup = _volume_subgroup(ex_obj.primary_muscles) if ex_obj else None
            if subgroup and subgroup in volume_sets:
                volume_sets[subgroup] += sets_val
                # Mięśnie pomocnicze: dolicz ułamek serii do ich objętości
                if ex_obj and ex_obj.secondary_muscles:
                    for sm in ex_obj.secondary_muscles:
                        sm_key = _MUSCLE_TO_VOLUME_SUBGROUP.get(sm)
                        if sm_key and sm_key in secondary_volume:
                            secondary_volume[sm_key] += sets_val * SECONDARY_MUSCLE_COEFF
                # Śledź użycie wzorca+mięśnia między sesjami (kara za powtórzenia cross-session).
                if ex_obj:
                    pm_key = (ex_obj.movement_pattern, pm)
                    weekly_pattern_muscle_usage[pm_key] = weekly_pattern_muscle_usage.get(pm_key, 0) + 1
            group = _summary_group(ex_obj.primary_muscles) if ex_obj else ""
            if group in weekly_sets:
                weekly_sets[group] += sets_val
            # -- Objętość grupy nadrzędnej --
            if group and group in group_volume_sets:
                group_volume_sets[group] = group_volume_sets.get(group, 0) + sets_val

        # Upewnij się że dzień ma co najmniej 3 ćwiczenia (fallback tej samej grupy).
        while len(selected_exercises) < 3 and len(selected_exercises) < session_limit:
            added_any = False
            for slot in slots:
                if len(selected_exercises) >= 3:
                    break
                group = slot["group"]
                ex = _bodyweight_fallback(
                    group, pool, day_equipment, avoid_exercises, strength_level,
                    used_names_session, used_patterns_in_session,
                    used_primary_muscles_in_session, used_families_in_session,
                    exclude_names, day_has_equipment_preset,
                    slot.get("pattern"), used_names_global,
                    blocked_contraindications=blocked_contraindications,
                )
                if ex is None:
                    continue
                ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
                is_compound = ex_obj is not None and ex_obj.type != "isolation"
                is_first_compound = (not first_compound_done) and is_compound
                sets_val = slot.get("sets") or _parse_sets(ex.get("sets"), is_first_compound)
                if is_beginner:
                    # Klatka jako priorytet użytkownika może wykonać 4 serie nawet na poziomie beginner.
                    pm = ex_obj.primary_muscles[0] if ex_obj and ex_obj.primary_muscles else ""
                    if pm != "chest":
                        sets_val = min(sets_val, 3)
                if is_beginner and ex_obj and "calves" in (ex_obj.primary_muscles or []):
                    sets_val = min(sets_val, 2)

                # Egzekwuj tygodniowy budżet również w pętli fallback (brak ćwiczeń
                # z zerową liczbą serii, brak pomijania record_sets).
                _fb_subgroup = (
                    _volume_subgroup(ex_obj.primary_muscles) if ex_obj and ex_obj.primary_muscles else None
                )
                if ex_obj and ex_obj.movement_pattern == "hinge" and _fb_subgroup == "back":
                    _fb_subgroup = None
                if _fb_subgroup and _fb_subgroup in volume_targets:
                    _fb_sess_cap = remaining_for_session(weekly_plan, day_name, _fb_subgroup)
                    _fb_total_cap = total_remaining_for_session(weekly_plan, day_name)
                    _fb_weekly_cap = remaining_weekly(weekly_plan, _fb_subgroup)
                    # W pętli <3 ćwiczeń dla planu bez tight time cap nie blokuj innych partii
                    # wyczerpanym subgroup_target szablonu (np. triceps w masie własnej).
                    if not _tight_time_budget:
                        _fb_hard_cap = min(_fb_total_cap, max(_fb_weekly_cap, 2 if is_bodyweight_plan else 0))
                    else:
                        _fb_hard_cap = min(_fb_sess_cap, _fb_total_cap, _fb_weekly_cap)
                    if _fb_hard_cap <= 0:
                        continue
                    sets_val = min(sets_val, _fb_hard_cap)
                    if sets_val <= 0:
                        continue

                ex_with_sets = dict(ex)
                ex_with_sets["sets"] = sets_val
                ex_with_sets["reps"] = _goal_reps_string(goal_category, ex_obj) if ex_obj else ex.get("reps", "")
                selected_exercises.append(ex_with_sets)
                used_names_session.add(ex["name"])
                used_names_global.add(ex["name"])
                if is_compound:
                    first_compound_done = True
                    mp = ex_obj.movement_pattern
                    used_patterns_in_session[mp] = used_patterns_in_session.get(mp, 0) + 1
                pm = ex_obj.primary_muscles[0] if ex_obj and ex_obj.primary_muscles else ""
                used_primary_muscles_in_session[pm] = used_primary_muscles_in_session.get(pm, 0) + 1
                fam = getattr(ex_obj, "family", None)
                if fam:
                    used_families_in_session.add(fam)
                subgroup = _volume_subgroup(ex_obj.primary_muscles) if ex_obj else None
                if subgroup and subgroup in volume_sets:
                    volume_sets[subgroup] += sets_val
                    # Mięśnie pomocnicze: dolicz ułamek serii do ich objętości
                    if ex_obj and ex_obj.secondary_muscles:
                        for sm in ex_obj.secondary_muscles:
                            sm_key = _MUSCLE_TO_VOLUME_SUBGROUP.get(sm)
                            if sm_key and sm_key in secondary_volume:
                                secondary_volume[sm_key] += sets_val * SECONDARY_MUSCLE_COEFF
                if ex_obj:
                    pm_key = (ex_obj.movement_pattern, pm)
                    weekly_pattern_muscle_usage[pm_key] = weekly_pattern_muscle_usage.get(pm_key, 0) + 1
                if _fb_subgroup and _fb_subgroup in volume_targets:
                    record_sets(weekly_plan, day_name, _fb_subgroup, sets_val)
                group_sg = _summary_group(ex_obj.primary_muscles) if ex_obj else ""
                if group_sg in weekly_sets:
                    weekly_sets[group_sg] += sets_val
                if group_sg and group_sg in group_volume_sets:
                    group_volume_sets[group_sg] = group_volume_sets.get(group_sg, 0) + sets_val
                added_any = True
            if not added_any:
                break

        # R3: ćwiczenia złożone przed izolacjami/core w każdej sesji
        selected_exercises.sort(
            key=lambda e: 0 if (
                get_exercise(e.get("exercise_id", e["name"]))
                and get_exercise(e.get("exercise_id", e["name"])).type == "compound"
            ) else 1
        )

        if not selected_exercises:
            diagnostics.append(
                f"Dzień {day_name} pominięty: brak dozwolonych ćwiczeń dla zadeklarowanego sprzętu i poziomu."
            )
            # --- Diagnostyka: pominięty dzień ---
            record_day_skip(
                day=day_name,
                reason="brak_dozwolonych_cwiczen",
                exercises_planned=0,
                exercises_minimum=3,
            )
            continue

        if len(selected_exercises) < 3:
            diagnostics.append(
                f"Dzień {day_name} ma tylko {len(selected_exercises)} ćwiczenia(-ć); "
                f"zmniejszono liczbę dni treningowych."
            )
            # --- Diagnostyka: pominięty dzień ---
            record_day_skip(
                day=day_name,
                reason="za_malo_cwiczen",
                exercises_planned=len(selected_exercises),
                exercises_minimum=3,
            )
            continue

        workout_items = []
        for exercise in selected_exercises:
            ex_obj = get_exercise(exercise.get("exercise_id", exercise["name"]))
            alt_group = ex_obj.primary_muscles[0] if ex_obj and ex_obj.primary_muscles else "klatka"
            alt_group_key = _MUSCLE_TO_SUMMARY_GROUP.get(alt_group, "klatka")
            alternatives = []
            for alt in pool.get(alt_group_key, []):
                if alt["name"] == exercise["name"]:
                    continue
                if not _exercise_allowed(
                    alt["name"],
                    day_equipment,
                    avoid_exercises,
                    blocked_contraindications=blocked_contraindications,
                ):
                    continue
                alt_obj = get_exercise(alt.get("exercise_id", alt["name"]))
                if alt_obj is None or not _level_allowed(alt_obj.level, strength_level):
                    continue
                if alt_obj.type == "cardio":
                    continue
                if "plyometric" in (getattr(alt_obj, "tags", None) or []) and not _should_include_plyometrics(goal_category):
                    continue
                if is_minor and _is_explosive_exercise(alt_obj):
                    continue
                alternatives.append(alt)
                if len(alternatives) >= 3:
                    break
            workout_items.append({
                **exercise,
                "how_to": exercise.get("how_to", ""),
                **({"effort": "submaximal"} if is_minor else {}),
                "alternatives": [
                    {
                        "exercise_id": alt.get("exercise_id"),
                        "name": alt["name"],
                        "sets": alt["sets"],
                        "reps": alt["reps"],
                        **({"effort": "submaximal"} if is_minor else {}),
                    }
                    for alt in alternatives
                ],
            })

        day_type = _day_type(day_name, template_name)
        macros = calc_daily_macros(base_calories, day_type)

        meals = []
        forbidden_foods = _normalized_constraints(
            user.get_list("avoid_foods_json")
        ) + _normalized_constraints(
            (getattr(user, "allergies", "") or "").replace(",", ";").split(";")
        )
        preferred_foods = _normalized_constraints(user.get_list("preferred_foods_json"))
        for slot_name in meal_slots:
            catalog_candidates = list(meal_catalog.get(slot_name, []))
            candidates = [
                item for item in catalog_candidates
                if not any(term in str(item[0]).lower() for term in forbidden_foods if term)
            ]
            if preferred_foods:
                preferred_candidates = [
                    item for item in candidates
                    if any(term in item[0].lower() for term in preferred_foods)
                ]
                if preferred_candidates:
                    candidates = preferred_candidates
            if not candidates:
                meals.append({
                    "slot": slot_name,
                    "name": "Brak bezpiecznej propozycji w katalogu",
                    "kcal": 0,
                    "alternatives": [],
                    "constraint_blocked": True,
                })
                continue
            main = candidates[day_index % len(candidates)]
            meals.append({
                "slot": slot_name,
                "name": main[0],
                "kcal": main[1],
                "alternatives": [
                    {"name": item[0], "kcal": item[1]}
                    for item in candidates if item[0] != main[0]
                ][:3],
                "constraint_blocked": False,
            })
        days.append({
            "day": day_name,
            "locations": day_locations_map.get(day_name, []),
            "day_type": day_type,
            "macros": macros,
            "is_sport_session": is_sport_day,
            "diagnostics": None,
            "workout": {
                "title": (
                    f"Sesja {template_name}{sum(1 for _t in SPLIT_TEMPLATES[split_key][:day_index] if _t == template_name) + 1}"
                    if SPLIT_TEMPLATES[split_key].count(template_name) > 1
                    else f"Sesja {template_name}"
                ) + (" (dzień sportowy)" if is_sport_day else ""),
                "focus": template_name,
                "is_sport_session": is_sport_day,
                "sport": sport_focus if is_sport_day else None,
                "specialization": specialization_label,
                "scheduled_time": None,
                "sport_time_window": sport_windows.get(day_name) if is_sport_day else None,
                "sport_intensity": sport_intensities.get(day_name) if is_sport_day else None,
                "sport_lower_body_load": _sport_region_load(
                    sport_focus, sport_intensities.get(day_name) if is_sport_day else None, "nogi"
                ) if is_sport_day else None,
                "exercises": workout_items,
            },
            "meals": meals,
        })
        templates_used_this_week.add(template_name)
        day_index += 1

    # Oblicz estimated_minutes i ogranicz sesje do zadeklarowanego limitu czasu
    # sesji użytkownika (75 min domyślnie, gdy brak danych). Nigdy nie przekraczaj
    # dichiarowanego limitu; nadmiarowe izolacje są zdejmowane zamiast compound/core.
    session_cap = session_duration_minutes if session_duration_minutes is not None else 75
    for day in days:
        if day["day_type"] == "rest":
            day["workout"]["session_exceeds_cap"] = False
            continue
        exs = day["workout"]["exercises"]
        minutes = _calculate_estimated_minutes(exs, goal_category)
        # R20: usuń nadmiar izolacji jeśli sesja przekracza limit czasu (nigdy compound/core).
        # Dla sesji upper średniozaawansowanego zatrzymujemy się na 7 ćwiczeniach
        # (maksymalnie 7 przy dłuższej sesji; nigdy nie usuwamy złożonych/core).
        min_exercises = 7 if (is_intermediate and day["workout"]["focus"] in ("upper_a", "upper_b")) else 3
        # Zanim usuniesz całe ćwiczenia przy przekroczeniu limitu czasu (np. 60 min),
        # spróbuj najpierw zredukować nadmiarowe serie izolacji (4->3, 3->2), aby zachować
        # wszystkie grupy mięśniowe (w tym priorytetowy biceps/triceps).
        while minutes > session_cap:
            shaved = False
            for i in range(len(exs) - 1, -1, -1):
                ex_i = get_exercise(exs[i].get("exercise_id", exs[i]["name"]))
                if ex_i and ex_i.type == "isolation" and int(exs[i].get("sets") or 0) > 2:
                    exs[i]["sets"] = int(exs[i]["sets"]) - 1
                    shaved = True
                    break
            if not shaved:
                break
            minutes = _calculate_estimated_minutes(exs, goal_category)
        while minutes > session_cap and len(exs) > min_exercises:
            # Szukaj ostatniego ćwiczenia izolacji do usunięcia (nie usuwaj partii priorytetowych, jeśli są inne)
            removed = False
            for prefer_non_priority in (True, False):
                if removed:
                    break
                for i in range(len(exs) - 1, -1, -1):
                    ex_i = get_exercise(exs[i].get("exercise_id", exs[i]["name"]))
                    if not (ex_i and ex_i.type == "isolation" and ex_i.movement_pattern != "core"):
                        continue
                    if prefer_non_priority and priority_scores:
                        pg = _summary_group(ex_i.primary_muscles)
                        if priority_scores.get(pg, 0) > 0:
                            continue
                    exs.pop(i)
                    removed = True
                    break
            if not removed:
                break
            minutes = _calculate_estimated_minutes(exs, goal_category)
        day["workout"]["exercises"] = exs
        day["workout"]["estimated_minutes"] = round(minutes)
        day["workout"]["session_exceeds_cap"] = minutes > session_cap

    # Reguły specjalne dla początkujących na full body (np. dodanie tricepsa,
    # gdy sesja ma miejsce i brak pracy na tę partię).
    if is_beginner:
        _ensure_beginner_full_body_rules(
            days, pool, equipment, avoid_exercises, strength_level,
            used_names_global, has_equipment_preset,
            volume_sets, weekly_sets, weekly_plan,
            is_minor,
            goal_category=goal_category,
            blocked_contraindications=blocked_contraindications,
            day_equipment_map=day_equipment_map,
        )

    # Upewnij się, że wysokopriorytetowe mięśnie mają bezpośrednią pracę,
    # gdy czas i sprzęt na to pozwalają (nie narusza sufitu objętości ani czasu).
    _ensure_high_priority_coverage(
        days, pool, equipment, avoid_exercises, strength_level,
        priority_scores, volume_targets, ceiling_by_muscle,
        allocated_by_muscle,
        used_names_global,
        session_duration_minutes, exercise_limit,
        volume_sets, secondary_volume, weekly_sets,
        is_minor,
        goal_category=goal_category,
        weekly_plan=weekly_plan,
        blocked_contraindications=blocked_contraindications,
        day_equipment_map=day_equipment_map,
    )

    # Po dokładaniu izolacji priorytetowych sprawdź ponownie limity czasu sesji
    # (dodane ćwiczenia mogły przekroczyć cap  -  przycinaj izolacje od końca).
    session_cap = session_duration_minutes if session_duration_minutes is not None else 75
    for day in days:
        if day["day_type"] == "rest":
            continue
        exs = day["workout"]["exercises"]
        minutes = _calculate_estimated_minutes(exs, goal_category)
        min_exercises = 7 if (is_intermediate and day["workout"]["focus"] in ("upper_a", "upper_b")) else 3
        while minutes > session_cap:
            shaved = False
            for i in range(len(exs) - 1, -1, -1):
                ex_i = get_exercise(exs[i].get("exercise_id", exs[i]["name"]))
                if ex_i and ex_i.type == "isolation" and int(exs[i].get("sets") or 0) > 2:
                    exs[i]["sets"] = int(exs[i]["sets"]) - 1
                    shaved = True
                    break
            if not shaved:
                break
            minutes = _calculate_estimated_minutes(exs, goal_category)
        while minutes > session_cap and len(exs) > min_exercises:
            removed = False
            # Najpierw usuń izolację nie-będącą core, potem core (ostatnia deska ratunku).
            for prefer_core in (False, True):
                if removed:
                    break
                for i in range(len(exs) - 1, -1, -1):
                    ex_i = get_exercise(exs[i].get("exercise_id", exs[i]["name"]))
                    if ex_i is None:
                        continue
                    if ex_i.type != "isolation":
                        continue
                    if prefer_core and ex_i.movement_pattern != "core":
                        continue
                    if not prefer_core and ex_i.movement_pattern == "core":
                        continue
                    exs.pop(i)
                    removed = True
                    break
            if not removed:
                break
            minutes = _calculate_estimated_minutes(exs, goal_category)
        # Jeśli sesja nadal przekracza limit czasu po zdjęciu zbędnych izolacji,
        # zmniejsz liczbę serii ćwiczeń złożonych od końca (najpierw > 3, potem > 2),
        # zamiast skracać przerwy lub usuwać kluczowe wzorce ruchowe.
        for _min_comp_sets in (3, 2):
            while minutes > session_cap:
                shaved_comp = False
                for i in range(len(exs) - 1, -1, -1):
                    if int(exs[i].get("sets") or 0) > _min_comp_sets:
                        exs[i]["sets"] = int(exs[i]["sets"]) - 1
                        shaved_comp = True
                        break
                if not shaved_comp:
                    break
                minutes = _calculate_estimated_minutes(exs, goal_category)
        day["workout"]["exercises"] = exs
        day["workout"]["estimated_minutes"] = round(minutes)
        day["workout"]["session_exceeds_cap"] = minutes > session_cap

    # Pełne przeliczenie objętości bezpośrednio z gotowego planu.
    volume_sets, secondary_volume, weekly_sets, weekly_sessions = _recompute_plan_volumes(
        days, volume_targets
    )

    # Jednolite wzbogacenie każdego ćwiczenia o profesjonalne zalecenia trenerskie
    # (RIR, RPE, przerwy, tempo, zasada progresji, opis wykonania).
    for day in days:
        if day["day_type"] == "rest":
            continue
        compound_seen = False
        for ex in day["workout"]["exercises"]:
            ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
            is_comp = ex_obj is not None and ex_obj.type != "isolation"
            is_first_comp = (not compound_seen) and is_comp
            if is_comp:
                compound_seen = True
            reps_str = str(ex.get("reps") or "")
            prescription = _build_coaching_prescription(
                goal_category,
                ex_obj,
                strength_level,
                is_minor,
                is_first_comp,
                reps_str,
                recovery_score=recovery,
                equipment=list(ex_obj.equipment) if ex_obj and getattr(ex_obj, "equipment", None) else None,
            )
            ex["reps_range"] = prescription["reps_range"]
            ex.setdefault("target_rir", prescription["target_rir"])
            ex.setdefault("target_rpe", prescription["target_rpe"])
            ex.setdefault("rest_seconds", prescription["rest_seconds"])
            ex.setdefault("tempo", prescription["tempo"])
            ex.setdefault("progression_rule", prescription["progression_rule"])
            if not ex.get("how_to") and prescription["how_to"]:
                ex["how_to"] = prescription["how_to"]
            if not ex.get("notes") and ex.get("how_to"):
                ex["notes"] = ex["how_to"]
            if is_minor:
                ex["effort"] = "submaximal"

            # --- Ciężar początkowy, kalibracja i instrukcja doboru obciążenia ---
            _BODYWEIGHT_EQ = {"bodyweight", "pullup_bar", "table_or_low_bar", "mat"}
            _cal_key_id = str(ex.get("exercise_id") or "").strip().lower()
            _cal_key_name = str(ex.get("name") or "").strip().lower()
            _calibrated_w = calibrated_weights.get(_cal_key_id) or calibrated_weights.get(_cal_key_name)

            if ex_obj is not None:
                _ex_eq = set(getattr(ex_obj, "equipment", []) or [])
                _is_bodyweight_ex = _ex_eq <= _BODYWEIGHT_EQ
                if _is_bodyweight_ex:
                    ex["weight_kg"] = 0.0
                    ex["weight_basis"] = "bodyweight"
                    ex["calibration_required"] = False
                    ex["weight_instruction"] = "Ćwiczenie własnym ciałem — brak dodatkowego obciążenia."
                elif _calibrated_w is not None and _calibrated_w > 0:
                    ex["weight_kg"] = _calibrated_w
                    ex["weight_basis"] = "calibrated"
                    ex["calibration_required"] = False
                    ex["weight_instruction"] = (
                        f"Skalibrowany ciężar z historii treningów: {_calibrated_w} kg "
                        f"(utrzymuj RIR {prescription['target_rir']})."
                    )
                else:
                    _ex_eq_list = list(getattr(ex_obj, "equipment", []) or [])
                    _is_machine_or_cable = bool(_ex_eq & {"machine", "cable"}) and not (_ex_eq & {"barbell", "dumbbell"})
                    _is_bands_only = bool(_ex_eq) and _ex_eq <= {"bands", "mat", "bodyweight"}
                    if _is_bands_only:
                        ex["weight_kg"] = 0.0
                        ex["weight_basis"] = "bodyweight"
                        ex["calibration_required"] = False
                        ex["weight_instruction"] = (
                            f"Opór gumy dobierz w pierwszej sesji tak, aby ukończyć serie z RIR {prescription['target_rir']}."
                        )
                    elif _is_machine_or_cable:
                        # Opór na maszynach i wyciągach zależy od przełożenia stosu;
                        # zamiast pozornie precyzyjnego ciężaru oznaczamy jako wymagające kalibracji.
                        ex["weight_kg"] = 0.0
                        ex["weight_basis"] = "unknown"
                        ex["calibration_required"] = True
                        ex["weight_instruction"] = (
                            f"Dobierz obciążenie na maszynie/wyciągu w pierwszej sesji (kalibracja przy RIR {prescription['target_rir']})."
                        )
                    else:
                        _user_weight = getattr(user, "weight", None) or 70.0
                        _user_gender = getattr(user, "gender", None) or ""
                        _user_level = strength_level or "beginner"
                        _dumbbell_max = getattr(user, "dumbbell_max_kg_per_dumbbell", None)
                        _dumbbell_inc = getattr(user, "dumbbell_increment_kg", None)
                        _movement = getattr(ex_obj, "movement_pattern", "") or ""
                        _ex_kind = "isolation" if ex_obj.type == "isolation" else "compound"
                        _start_weight = estimate_starting_weight(
                            user_weight_kg=float(_user_weight),
                            exercise_type=_ex_kind,
                            movement_pattern=_movement,
                            gender=_user_gender,
                            training_level=_user_level,
                            equipment=_ex_eq_list,
                            dumbbell_max_kg_per_dumbbell=_dumbbell_max if "dumbbell" in _ex_eq else None,
                            dumbbell_increment_kg=_dumbbell_inc if "dumbbell" in _ex_eq else None,
                        )
                        if _start_weight > 0:
                            ex["weight_kg"] = round(_start_weight, 1)
                            ex["weight_basis"] = "estimated"
                            ex["calibration_required"] = True
                            _db_unit = " (ciężar jednej hantli)" if "dumbbell" in _ex_eq else ""
                            ex["weight_instruction"] = (
                                f"Startuj od {round(_start_weight, 1)} kg{_db_unit} (szacunkowo — pierwsza sesja to kalibracja). "
                                f"Dobierz tak, aby ukończyć wszystkie serie z RIR {prescription['target_rir']}."
                            )
                            if (
                                "dumbbell" in _ex_eq
                                and _dumbbell_inc is not None
                                and float(_dumbbell_inc) > 0
                                and (float(_dumbbell_inc) / _start_weight) > 0.25
                            ):
                                _inc_val = round(float(_dumbbell_inc), 1)
                                _next_w = round(_start_weight + float(_dumbbell_inc), 1)
                                ex["progression_rule"] = (
                                    f"{ex.get('progression_rule', '')} "
                                    f"Przy małym ciężarze ({round(_start_weight, 1)} kg) skok o +{_inc_val} kg (do {_next_w} kg) "
                                    f"jest duży względnie — po osiągnięciu {reps_str} najpierw dodaj 2-3 powtórzenia lub zwolnij tempo, "
                                    f"zanim zwiększysz ciężar."
                                ).strip()
                        else:
                            ex["weight_kg"] = 0.0
                            ex["weight_basis"] = "bodyweight"
                            ex["calibration_required"] = False
                            ex["weight_instruction"] = "Ćwiczenie własnym ciałem — brak dodatkowego obciążenia."
            else:
                ex["weight_kg"] = 0.0
                ex["weight_basis"] = "unknown"
                ex["calibration_required"] = True
                ex["weight_instruction"] = "Nie udało się oszacować wagi startowej — dobierz obciążenie w pierwszej sesji."

    for _wday in days:
        if _wday.get("day_type") == "rest":
            continue
        _wday["workout"].setdefault("warmup_minutes", 5)
        _wday["workout"].setdefault(
            "warmup_guidance",
            "5 min rozgrzewki: 2-3 min lekkiego ruchu ogólnego, mobilizacja bioder i barków oraz 1-2 lekkie serie wstępne pierwszego ćwiczenia złożonego.",
        )

    # Egzekwowanie twardego sufitu objętości skutecznej. Najpierw usuń nadmiarową
    # Egzekwowanie twardego sufitu objętości skutecznej: usuń nadmiarową izolację
    # dla partii, której efektywna objętość przekracza sufit. Nigdy nie usuwaj
    # ćwiczeń złożonych  -  są niezbędne do pokrycia wzorców ruchu i partii (R15),
    # a ich usuwanie zaburza bilans pchanie/ciągnięcie (R16). Częściowe
    # przekroczenie pozostawione przy samych złożonych zostaje zgłoszone w
    # diagnostyce (ochrona pokrycia partii ma priorytet nad zerowym przepełnieniem sufitu).
    for _ in range(12):  # ograniczenie bezpieczeństwa pętli
        worst_muscle = None
        worst_over = 0.0
        for muscle in volume_targets:
            effective = volume_sets.get(muscle, 0) + secondary_volume.get(muscle, 0.0)
            ceiling = ceiling_by_muscle.get(muscle, effective)
            over = effective - ceiling
            if over > worst_over:
                worst_over = over
                worst_muscle = muscle
        if worst_muscle is None or worst_over <= 0:
            break
        # Policzoną liczbę sesji z izolacją per partia w tym tygodniu (unikalne dni).
        iso_sessions_per_muscle: dict[str, set[int]] = {m: set() for m in volume_targets}
        for day_idx, day in enumerate(days):
            if day["day_type"] == "rest":
                continue
            for ex in day["workout"]["exercises"]:
                ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
                if ex_obj is None or ex_obj.type != "isolation":
                    continue
                sg = _volume_subgroup(ex_obj.primary_muscles)
                if sg and sg in iso_sessions_per_muscle:
                    iso_sessions_per_muscle[sg].add(day_idx)
        removed = False
        for day_idx in range(len(days) - 1, -1, -1):
            day = days[day_idx]
            if day["day_type"] == "rest":
                continue
            exs = day["workout"]["exercises"]
            for i in range(len(exs) - 1, -1, -1):
                ex = exs[i]
                ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
                if ex_obj is None:
                    continue
                sg = _volume_subgroup(ex_obj.primary_muscles)
                if sg != worst_muscle:
                    continue
                if ex_obj.type != "isolation" or ex_obj.movement_pattern == "core":
                    continue  # nie usuwaj złożonych ani core
                if int(ex.get("sets") or 0) > 2:
                    _before_dir = volume_sets.get(worst_muscle, 0)
                    _before_sec = secondary_volume.get(worst_muscle, 0.0)
                    _before_ceil = ceiling_by_muscle.get(worst_muscle, 0)
                    ex["sets"] = int(ex["sets"]) - 1
                    tracked_shortfalls[worst_muscle] = (
                        f"zredukowano z {_before_dir} do {_before_dir - 1} serii bezpośrednich, "
                        f"aby nie przekroczyć sufitu {_before_ceil} (z pracą pomocniczą {_before_sec:.2f} dawałoby {_before_dir + _before_sec:.2f})"
                    )
                    removed = True
                    break
                if len(iso_sessions_per_muscle.get(sg, set())) <= 1:
                    continue  # nie usuwaj jedynej izolacji tej partii w tygodniu
                if target_days >= 4 and sg in ("biceps", "triceps") and len(iso_sessions_per_muscle.get(sg, set())) <= 2:
                    worst_effective = volume_sets.get(worst_muscle, 0) + secondary_volume.get(worst_muscle, 0.0)
                    over = worst_effective - ceiling_by_muscle.get(sg, worst_effective)
                    if over <= 2:
                        continue
                exs.pop(i)
                iso_sessions_per_muscle[sg].discard(day_idx)
                removed = True
                break
            if removed:
                break
        if not removed:
            # Jeśli przekroczenie wynika ze złożonych (np. back: 11 bezp + 3.15 pom = 14.15 > 13),
            # obniż o 1 serię najwyżej-seryjnego ćwiczenia złożonego (min 3 serie).
            for day_idx in range(len(days) - 1, -1, -1):
                day = days[day_idx]
                if day["day_type"] == "rest":
                    continue
                for ex in reversed(day["workout"]["exercises"]):
                    ex_obj = get_exercise(ex.get("exercise_id", ex["name"]))
                    if ex_obj is None or ex_obj.type == "isolation":
                        continue
                    if _volume_subgroup(ex_obj.primary_muscles) == worst_muscle and int(ex.get("sets") or 0) > 3:
                        ex["sets"] = int(ex["sets"]) - 1
                        removed = True
                        break
                if removed:
                    break
        if not removed:
            break  # nic więcej do usunięcia; pozostałe przekroczenie w diagnostyce
        volume_sets, secondary_volume, weekly_sets, weekly_sessions = _recompute_plan_volumes(
            days, volume_targets
        )

    # Diagnostyka objętości.
    volume_notes: list[str] = []
    volume_cap_notes: list[str] = []
    for muscle in volume_targets:
        alloc = allocated_by_muscle.get(muscle, 0)
        ceiling = ceiling_by_muscle.get(muscle, alloc)
        primary = volume_sets.get(muscle, 0)
        secondary = secondary_volume.get(muscle, 0.0)
        effective = primary + secondary
        pl_name = {
            "chest": "klatka", "back": "plecy", "side_delts": "barki boczne",
            "biceps": "biceps", "triceps": "triceps", "quads": "czworogłowe",
            "hamstrings": "dwugłowe", "calves": "łydki",
            "abs": "brzuch",
        }.get(muscle, muscle)
        # Dla początkujących nie raportuj braków biceps, triceps, łydek.
        if is_beginner and muscle in ("biceps", "triceps", "calves"):
            continue
        if effective < alloc:
            volume_notes.append(
                f"Grupa {pl_name}: {effective:.0f} serii (główne {primary} + pomocnicze {secondary:.0f}), "
                f"przydzielono {alloc} (brakuje {alloc - effective:.0f})."
            )
        if effective > ceiling:
            volume_cap_notes.append(
                f"Grupa {pl_name}: {effective:.0f} serii (główne {primary} + pomocnicze {secondary:.0f}), "
                f"twardy sufit {ceiling} (przekroczenie o {effective - ceiling:.0f})."
            )
        elif effective > alloc:
            volume_cap_notes.append(
                f"Grupa {pl_name}: {effective:.0f} serii (główne {primary} + pomocnicze {secondary:.0f}), "
                f"powyżej przydziału {alloc}, w suficie {ceiling}."
            )

    # Diagnostyka czasu sesji (>80 min).
    time_notes: list[str] = []
    for day in days:
        if day["day_type"] == "rest":
            continue
        mins = day["workout"].get("estimated_minutes", 0)
        if mins > 80:
            time_notes.append(f"{day['day']}: {mins} min (ponad 80 min).")

    # Dla 1 dnia i masy własnej: jeden krótki komunikat zamiast listy braków.
    if is_single_day or is_bodyweight_plan:
        if volume_notes or time_notes:
            short_parts = []
            if volume_notes:
                short_parts.append("niektóre grupy poniżej celu objętości")
            if time_notes:
                short_parts.append("niektóre sesje przekraczają 80 min")
            diagnostics.append("Uwaga: " + "; ".join(short_parts) + ".")
    else:
        if volume_notes:
            diagnostics.append("Objętość poniżej celu: " + " ".join(volume_notes))
        if volume_cap_notes:
            diagnostics.append("Uwaga objętości: " + " ".join(volume_cap_notes))
        if time_notes:
            diagnostics.extend(time_notes)

    # Compute overlap between strength and sport days.
    overlap_days: list[str] = sorted(day for day in selected_days if day in sport_days)

    # Strength availability windows (from training_availability_json) are NOT
    # confirmed strength-session times  -  they are user-declared windows in which
    # training could occur. Time-window conflicts are only reported when both
    # sport windows and strength availability windows exist for the same day.
    strength_availability_windows: dict[str, dict[str, str]] = {}
    if isinstance(parsed, dict):
        strength_availability_windows = {
            day: win
            for day, win in parsed.get("windows", {}).items()
            if isinstance(win, dict) and win.get("start") and win.get("end")
        }

    time_window_conflicts: list[str] = []
    scheduling_information_complete = False
    if sport_windows and strength_availability_windows:
        scheduling_information_complete = True
        for day in overlap_days:
            if day in sport_windows and day in strength_availability_windows:
                time_window_conflicts.append(day)

    # Compute sport load per day for diagnostics.
    sport_load_per_day: dict[str, str] = {}
    for day_name in selected_days:
        if day_name in sport_days:
            sport_load_per_day[day_name] = _sport_region_load(
                sport_focus, sport_intensities.get(day_name), "nogi"
            )

    schedule_diagnostics = {
        "requested_training_days": target_days,
        "scheduled_training_days": len(selected_days),
        "unmet_training_days": max(0, target_days - len(selected_days)),
        "strength_training_days": sorted(selected_days),
        "sport_training_days": sorted(sport_days),
        "overlap_days": overlap_days,
        "sport_windows": sport_windows,
        "sport_intensities": sport_intensities,
        "sport_load_per_day": sport_load_per_day,
        "strength_availability_windows": strength_availability_windows,
        "time_window_conflicts": time_window_conflicts,
        "scheduling_information_complete": scheduling_information_complete,
        "sport_reserved_days": sorted(sport_days),
        "excluded_days": [],
        "split": split_key,
        "notes": diagnostics,
    }

    push_s, pull_s = calculate_push_pull_sets(days)
    direct_sessions_per_group: dict[str, int] = {g: 0 for g in _SUMMARY_GROUPS}
    secondary_sessions_per_group: dict[str, int] = {g: 0 for g in _SUMMARY_GROUPS}
    direct_sessions_per_subgroup: dict[str, int] = {k: 0 for k in volume_targets}
    secondary_sessions_per_subgroup: dict[str, int] = {k: 0 for k in volume_targets}
    for _wd in days:
        if _wd.get("day_type") == "rest":
            continue
        _wd_dir: set[str] = set()
        _wd_sec: set[str] = set()
        _wd_sg_dir: set[str] = set()
        _wd_sg_sec: set[str] = set()
        for _wex in _wd.get("workout", {}).get("exercises", []):
            _weo = get_exercise(_wex.get("exercise_id", _wex.get("name", "")))
            if not _weo or not _weo.primary_muscles:
                continue
            _wg = _summary_group(_weo.primary_muscles)
            if _wg:
                _wd_dir.add(_wg)
            _wsg = _volume_subgroup(_weo.primary_muscles)
            if _wsg:
                _wd_sg_dir.add(_wsg)
            for _wsm in (_weo.secondary_muscles or []):
                _wsk = _MUSCLE_TO_VOLUME_SUBGROUP.get(_wsm)
                if _wsk:
                    _wd_sg_sec.add(_wsk)
                _wsp = _MUSCLE_TO_SUMMARY_GROUP.get(_wsk) if _wsk else None
                if _wsp:
                    _wd_sec.add(_wsp)
        for _wg in _wd_dir:
            if _wg in direct_sessions_per_group:
                direct_sessions_per_group[_wg] += 1
        for _wg in _wd_sec:
            if _wg not in _wd_dir and _wg in secondary_sessions_per_group:
                secondary_sessions_per_group[_wg] += 1
        for _wsk in _wd_sg_dir:
            if _wsk in direct_sessions_per_subgroup:
                direct_sessions_per_subgroup[_wsk] += 1
        for _wsk in _wd_sg_sec:
            if _wsk not in _wd_sg_dir and _wsk in secondary_sessions_per_subgroup:
                secondary_sessions_per_subgroup[_wsk] += 1
    weekly_summary = {
        "sets_per_group": weekly_sets,
        "sessions_per_group": weekly_sessions,
        "direct_sessions_per_group": direct_sessions_per_group,
        "secondary_sessions_per_group": secondary_sessions_per_group,
        "direct_sessions_per_subgroup": direct_sessions_per_subgroup,
        "secondary_sessions_per_subgroup": secondary_sessions_per_subgroup,
        "push_sets": push_s,
        "pull_sets": pull_s,
        "secondary_volume": {k: round(v, 1) for k, v in secondary_volume.items()},
        "focus_areas": focus_areas,
    }

    performance_signals: dict[str, Any] = {}
    if assessment is not None:
        for attr in ("sprint_30m_seconds", "vertical_jump_cm", "shooting_pct", "free_throw_pct", "recovery_score"):
            val = _assessment_value(assessment, attr)
            if val is not None:
                performance_signals[attr] = val
    if sufficient_evidence:
        performance_signals["tracked_exercises"] = sorted(continuity_keys)
        performance_signals["material_changes"] = sum(
            1 for item in sufficient_evidence if item.get("material_change")
        )

    shortfall_reasons: dict[str, str] = {}
    for _sk, _alloc_val in allocated_by_muscle.items():
        _dir_val = volume_sets.get(_sk, 0)
        if _alloc_val > 0 and _dir_val < _alloc_val:
            if _sk in tracked_shortfalls:
                shortfall_reasons[_sk] = tracked_shortfalls[_sk]
            else:
                _wp_notes = [n for n in (getattr(weekly_plan, "notes", None) or []) if n.startswith(f"{_sk}:")]
                if _wp_notes:
                    shortfall_reasons[_sk] = _wp_notes[0]
                elif _dir_val > 0:
                    shortfall_reasons[_sk] = f"struktura splitu ({split_key}) zaplanowała {_dir_val} z {_alloc_val} serii bezpośrednich"
                else:
                    shortfall_reasons[_sk] = "nieustalona przyczyna"
    volume_budget = {
        "volume_targets": {k: [int(v[0]), int(v[1])] for k, v in volume_targets.items()},
        "allocated_by_muscle": {k: int(v) for k, v in allocated_by_muscle.items()},
        "ceiling_by_muscle": {k: int(v) for k, v in ceiling_by_muscle.items()},
        "direct_sets": {k: int(v) for k, v in volume_sets.items()},
        "secondary_volume": {k: round(v, 2) for k, v in secondary_volume.items()},
        "shortfall_reasons": shortfall_reasons,
    }

    # --- H-GEN-END: wynik końcowy generowania ---
    _gen_end_ms = None
    try:
        _gen_end_ms = int((time.perf_counter() - _gen_start.start) * 1000) if _gen_start.start else None
    except Exception:
        pass
    _event(
        "generation_complete",
        outputs={
            "days_count": len(days),
            "weekly_summary": weekly_summary,
            "volume_budget": volume_budget,
            "schedule_diagnostics": schedule_diagnostics,
            "diagnostics_count": len(diagnostics),
            "reduced_days": [],
            "group_day_count": weekly_sessions,
        },
    )

    # --- Walidacja końcowa kompletnego planu (EVOLVE 2.2B1) ---
    plan_validation = validate_final_plan(
        days=days,
        user=user,
        equipment=equipment,
        priority_scores=priority_scores,
        volume_sets=volume_sets,
        secondary_volume=secondary_volume,
        allocated_by_muscle=allocated_by_muscle,
        ceiling_by_muscle=ceiling_by_muscle,
        weekly_summary=weekly_summary,
        diagnostics=diagnostics,
        day_equipment_map=day_equipment_map,
    )

    return {
        "generated_at": None,
        "weekly_goal": user.goal,
        "days": days,
        "_planner": {
            "version": "deterministic-v2-splits",
            "target_training_days": target_days,
            "assessment_used": assessment is not None,
            "performance_signals": performance_signals,
            "progress_evidence_used": bool(sufficient_evidence),
            "progress_evidence_count": len(sufficient_evidence),
            "schedule_diagnostics": schedule_diagnostics,
            "training_locations_used": bool(training_locations),
            "location_equipment_count": len(location_equipment_union),
            "day_equipment_map": {d: sorted(eq) for d, eq in day_equipment_map.items()},
            "contraindications_applied": sorted(blocked_contraindications),
            "volume_budget": volume_budget,
            "reduced_days": [],
            "group_day_count": weekly_sessions,
            "weekly_summary": weekly_summary,
            "split_key": split_key,
            "minor": is_minor,
            "plan_validation": plan_validation,
        },
    }

