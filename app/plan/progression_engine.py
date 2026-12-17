"""
Silnik progresji siłowej dla Evolve.

Czyste funkcje: bez DB, bez mutacji wejść.
Obsługuje: podwójną progresję, zakres reps, zaokrąglenia sprzętu, szacowanie wagi startowej.
"""

from __future__ import annotations
from typing import Any


# Kroki zaokrąglenia wagowego per typ sprzętu
WEIGHT_STEPS = {
    "barbell": 2.5,
    "dumbbell": 2.0,
    "machine": 2.5,
    "cable": 2.5,
    "default": 2.5,
}

# Zakresy powtórzeń per cel użytkownika
GOAL_REPS_RANGES = {
    "masa mięśniowa": {"compound": (6, 12), "isolation": (10, 20)},
    "siła": {"compound": (3, 6), "isolation": (8, 12)},
    "redukcja": {"compound": (8, 15), "isolation": (12, 20)},
    "rekompozycja": {"compound": (6, 10), "isolation": (10, 15)},
    "default": {"compound": (6, 12), "isolation": (10, 15)},
}


def round_to_step(weight: float, step: float) -> float:
    """Zaokrąglij ciężar do najbliższego kroku."""
    if step <= 0:
        return max(0.0, float(weight))
    return max(0.0, round(round(weight / step) * step, 2))


def _is_explosiveness_goal(goal: str | None) -> bool:
    """True gdy cel treningowy to eksplozywność/skoczność (ruchy szybkie, nie maksymalny ciężar)."""
    goal_str = (goal or "").lower().strip()
    return any(k in goal_str for k in ("skoczność", "skocznosc", "eksplozywność", "eksplozywnosc"))


def get_weight_step(equipment: list[str] | None) -> float:
    """Zwróć krok wagowy dla danego sprzętu."""
    if not equipment:
        return WEIGHT_STEPS["default"]
    for eq in equipment:
        key = str(eq).lower().strip()
        if key in WEIGHT_STEPS:
            return WEIGHT_STEPS[key]
        if "hant" in key or "dumbbell" in key:
            return WEIGHT_STEPS["dumbbell"]
        if "sztang" in key or "barbell" in key:
            return WEIGHT_STEPS["barbell"]
        if "maszyn" in key or "machine" in key:
            return WEIGHT_STEPS["machine"]
        if "wyciąg" in key or "wyciag" in key or "cable" in key:
            return WEIGHT_STEPS["cable"]
    return WEIGHT_STEPS["default"]


def get_rep_range_for_goal(goal: str | None, exercise_type: str) -> tuple[int, int]:
    """Zwróć (min_reps, max_reps) na podstawie celu i typu ćwiczenia."""
    goal_str = (goal or "").lower().strip()
    ex_type = "isolation" if exercise_type == "isolation" else "compound"

    if any(k in goal_str for k in ("siła", "sila", "strength", "dynamika", "skoczność", "skocznosc", "eksplozywność", "eksplozywnosc")):
        ranges = GOAL_REPS_RANGES["siła"]
    elif any(k in goal_str for k in ("masa", "hipertrof", "hypertrophy", "mięśni", "miesni", "budowa masy", "budowa beztłuszczowej")):
        ranges = GOAL_REPS_RANGES["masa mięśniowa"]
    elif any(k in goal_str for k in ("redukcja", "cut", "spalanie", "odchudzanie")) or ("tłuszcz" in goal_str and "beztłuszcz" not in goal_str):
        ranges = GOAL_REPS_RANGES["redukcja"]
    elif any(k in goal_str for k in ("rekompozycj", "recomposition")):
        ranges = GOAL_REPS_RANGES["rekompozycja"]
    else:
        ranges = GOAL_REPS_RANGES["default"]

    return ranges[ex_type]


# Ćwiczenia eksplozywne/plyometryczne z ISTNIEJĄCEJ puli bazy ćwiczeń.
# Nie dodajemy nowych ćwiczeń  -  korzystamy wyłącznie z identyfikatorów już
# obecnych w modelu danych (respektowane też przez generator planów).
EXPLOSIVE_EXERCISE_IDS: frozenset[str] = frozenset(
    {"box_jumps", "kettlebell_swing", "clean_and_press"}
)


def _is_explosive_exercise(exercise_key: str | None) -> bool:
    """True gdy podany klucz ćwiczenia to r-elne ćwiczenie eksplozywne/plyometryczne.

    Identyfikacja oparta wyłącznie na istniejącym identyfikatorze z modelu danych
    (brak nowych pól ani metadanych ćwiczeń).
    """
    if not exercise_key:
        return False
    return str(exercise_key).strip().lower() in EXPLOSIVE_EXERCISE_IDS


def estimate_starting_weight(
    user_weight_kg: float,
    exercise_type: str,  # "compound" or "isolation"
    movement_pattern: str,  # "squat", "hinge", "horizontal_push", etc.
    gender: str,
    training_level: str,
    equipment: list[str] | None = None,
    dumbbell_max_kg_per_dumbbell: float | None = None,
    dumbbell_increment_kg: float | None = None,
) -> float:
    """
    Szacuj wagę startową na podstawie wagi ciała, wzorca ruchu, sprzętu i profilu.
    Konserwatywne wartości startowe zapewniające bezpieczną kalibrację.

    Dla hantli waga jest wyrażona na jeden hantel (per dumbbell). Gdy użytkownik
    potwierdził maksymalny ładunek per hantel, szacunek nigdy go nie przekracza.
    Gdy pojemność jest nieznana (None), nie sztucznie zawyżamy ani nie oznaczamy
    oszacowania jako zweryfikowanego recepty.
    """
    eq_set = {str(e).lower().strip() for e in (equipment or [])}
    if eq_set and eq_set <= {"bodyweight"} or movement_pattern == "core":
        return 0.0

    bw = max(45.0, float(user_weight_kg or 70.0))

    # Bazowe % masy ciała dla sztangi (compound) u średniozaawansowanego mężczyzny
    pattern_pct = {
        "squat": 0.70,
        "hinge": 0.75,
        "horizontal_push": 0.55,
        "vertical_push": 0.35,
        "horizontal_pull": 0.50,
        "vertical_pull": 0.20,  # wyciąg/podciąganie – 0.0 tylko dla ćwiczeń własnym ciałem (wcześniejszy return)
        "lunge": 0.30,
        "core": 0.00,
        "isolation": 0.12,
    }
    base_pct = pattern_pct.get(movement_pattern, 0.30)
    if exercise_type == "isolation":
        base_pct = 0.12

    # Korekta poziomu zaawansowania
    level_str = (training_level or "").lower().strip()
    if any(k in level_str for k in ("beginner", "początkujący", "poczatkujacy")):
        level_mult = 0.60
    elif any(k in level_str for k in ("advanced", "zaawansowany", "elite")):
        level_mult = 1.00
    else:
        level_mult = 0.80

    # Korekta płci
    gender_str = (gender or "").lower().strip()
    gender_mult = 0.65 if any(k in gender_str for k in ("kobieta", "female", "f")) else 1.0

    weight = bw * base_pct * level_mult * gender_mult

    # Dla hantli waga jest podawana na jedną rękę (hantel) -> ok. 40-50% oburęcznej sztangi
    is_dumbbell = any("hant" in e or "dumbbell" in e for e in eq_set)
    if is_dumbbell:
        weight = weight * 0.45
        # Twardy sufit: nigdy nie przepisz więcej niż użytkownik ma na jednym hantlu.
        if dumbbell_max_kg_per_dumbbell is not None:
            weight = min(weight, float(dumbbell_max_kg_per_dumbbell))
        # Szanuj potwierdzony skok wagowy tylko gdy użytkownik go podał.
        # Nie zakładaj domyślnego przyrostu ani kroku sprzętu, którego użytkownik nie potwierdził.
        if dumbbell_increment_kg is not None:
            step = float(dumbbell_increment_kg)
            weight = round_to_step(weight, step)
            # Zaokrąglenie nie może wyjść ponad potwierdzone maksimum.
            if dumbbell_max_kg_per_dumbbell is not None:
                weight = min(weight, float(dumbbell_max_kg_per_dumbbell))
    else:
        weight = round_to_step(weight, get_weight_step(equipment))

    return weight


def decide_next_step(
    current_weight: float,
    current_reps: int,
    reps_min: int,
    reps_max: int,
    average_rpe: float | None,
    completion_pct: float,
    equipment: list[str] | None,
    sessions_without_progress: int = 0,
    target_rir: int | None = None,
    goal: str | None = None,
    exercise_key: str | None = None,
    reps_at_current_weight: int | None = None,
    dumbbell_max_kg_per_dumbbell: float | None = None,
    dumbbell_increment_kg: float | None = None,
) -> dict:
    """
    Podwójna progresja: decyduj o kolejnym kroku (ciężar vs powtórzenia).
    
    Zwraca:
        dict: action, next_weight, next_reps, reason
    """
    eq_set = {str(e).lower().strip() for e in (equipment or [])}

    is_pure_bodyweight = (eq_set and eq_set <= {"bodyweight"}) or (current_weight == 0.0 and not equipment)
    is_dumbbell = any("hant" in e or "dumbbell" in e for e in eq_set)
    if is_dumbbell and dumbbell_increment_kg is not None and dumbbell_increment_kg > 0:
        step = float(dumbbell_increment_kg)
    else:
        step = get_weight_step(equipment)

    # Progi RPE z uwzględnieniem RIR (Reps In Reserve): RPE - 10 - RIR.
    # Domyślny target_rir=2 - progi-- przy RPE 8.5, redukcja przy 9.0.
    rpe_maintain_threshold = 8.5
    rpe_reduce_threshold = 9.5
    if target_rir is not None:
        rpe_maintain_threshold = max(7.0, 10.0 - float(target_rir) + 0.5)
        rpe_reduce_threshold = max(8.0, 10.0 - float(target_rir) + 1.0)

    # Stagnacja: brak progresji przez kilka sesji -> najpierw utrzymanie, potem redukcja (deload).
    stagnation = sessions_without_progress or 0
    if stagnation >= 5:
        if is_pure_bodyweight or current_weight <= 0:
            return {
                "action": "reduce_reps",
                "next_weight": 0.0,
                "next_reps": max(reps_min, current_reps - 1),
                "reason": f"Brak progresji przez {stagnation} sesji  -  obniżam powtórzenia (deload).",
            }
        next_weight = round_to_step(current_weight * 0.90, step)
        if next_weight == current_weight:
            next_weight = max(0.0, current_weight - step)
        return {
            "action": "reduce_load",
            "next_weight": max(0.0, next_weight),
            "next_reps": reps_min,
            "reason": f"Brak progresji przez {stagnation} sesji  -  redukcja obciążenia (deload).",
        }
    if stagnation >= 3:
        # Tymczasowe utrzymanie: nie progresuj, ale nie redukuj jeszcze obciążenia.
        pass  # Zostawia --ą ścieżkę, ale niżej zablokujemy progresję.

    # 1. Redukcja przy złym wykonaniu (<80% serii)
    if completion_pct < 80:
        if is_pure_bodyweight or current_weight <= 0:
            next_reps = max(1, current_reps - 1)
            return {
                "action": "reduce_reps",
                "next_weight": 0.0,
                "next_reps": max(reps_min, next_reps),
                "reason": "Ukończono mniej niż 80% zaplanowanych serii  -  obniżam liczbę powtórzeń",
            }
        next_weight = round_to_step(current_weight * 0.925, step)
        if next_weight == current_weight:
            next_weight = max(0.0, current_weight - step)
        return {
            "action": "reduce_load",
            "next_weight": max(0.0, next_weight),
            "next_reps": reps_min,
            "reason": "Ukończono mniej niż 80% serii  -  zmniejszam ciężar roboczy o 10%",
        }

    # 2. Redukcja przy przeciążeniu (RPE >= reduce threshold)
    if average_rpe is not None and average_rpe >= rpe_reduce_threshold:
        if is_pure_bodyweight or current_weight <= 0:
            return {
                "action": "maintain",
                "next_weight": 0.0,
                "next_reps": max(reps_min, current_reps - 1),
                "reason": "RPE - 9.0 (blisko upadku)  -  obniżam powtórzenia dla regeneracji",
            }
        next_weight = round_to_step(current_weight * 0.925, step)
        if next_weight == current_weight:
            next_weight = max(0.0, current_weight - step)
        return {
            "action": "reduce_load",
            "next_weight": max(0.0, next_weight),
            "next_reps": reps_min,
            "reason": "Średnie RPE - 9.0 (zbyt duży wysiłek)  -  zmniejszam obciążenie",
        }

    # 3. Utrzymanie przy wysokim zmęczeniu (maintain <= RPE < reduce)
    if average_rpe is not None and average_rpe >= rpe_maintain_threshold:
        return {
            "action": "maintain",
            "next_weight": current_weight,
            "next_reps": min(current_reps + 1, reps_max) if current_reps < reps_max else current_reps,
            "reason": f"RPE {average_rpe} (wysoki wysiłek)  -  utrzymuję obecny ciężar ({current_weight} kg)",
        }

    # Stagnacja >= 3 sesji bez progresji: blokuj progresję, wymuś utrzymanie.
    if stagnation >= 3:
        return {
            "action": "maintain",
            "next_weight": current_weight,
            "next_reps": current_reps,
            "reason": f"Brak progresji przez {stagnation} sesji  -  utrzymuję obciążenie (przerwana progresja).",
        }

    # Eksplozywność: dla rzeczywistych ćwiczeń eksplozywnych/plyometrycznych (np. box jumps,
    # kettlebell swing, clean and press) nie stosuj ślepej progresji obciążenia ani powtórzeń.
    # Zachowaj receptę  -  jakość ruchu i szybkość są priorytetem, nie ciężar. Zwykłe ćwiczenia
    # siłkowe w planie eksplozywności progresują normalnie z istniejącymi zabezpieczeniami RPE/RIR.
    # Sprawdzenie oparte wyłącznie na istniejącym identyfikatorze ćwiczenia z modelu danych.
    if _is_explosiveness_goal(goal) and _is_explosive_exercise(exercise_key):
        return {
            "action": "maintain",
            "next_weight": current_weight,
            "next_reps": current_reps,
            "reason": f"Ćwiczenie eksplozywne ({exercise_key}): utrzymuję receptę ({current_weight} kg, {current_reps} powt.)  -  progresja przez jakość ruchu, nie przez większy obciążenie lub liczbę powtórzeń",
        }

    # 4. Progresja dla masy własnej
    if is_pure_bodyweight or current_weight <= 0:
        if current_reps >= reps_max:
            # Osiągnięto górę zakresu dla masy własnej -> można zwiększyć reps lub utrzymać
            return {
                "action": "progress_reps",
                "next_weight": 0.0,
                "next_reps": current_reps + 1,
                "reason": f"Osiągnięto górną granicę {reps_max} powtórzeń  -  dodaję +1 powtórzenie (cel: {current_reps + 1})",
            }
        next_reps = min(current_reps + 1, reps_max)
        return {
            "action": "progress_reps",
            "next_weight": 0.0,
            "next_reps": next_reps,
            "reason": f"W zakresie {reps_min}-{reps_max}  -  dodaję 1 powtórzenie (cel: {next_reps})",
        }

    # 5. Podwójna progresja z ciężarem zewnętrznym:
    # Czy osiągnięto górę zakresu powtórzeń?
    if current_reps >= reps_max:
        # Zwiększaj obciążenie tylko gdy użytkownik już udowodnił górę zakresu
        # przy obecnym ciężarze (reps_at_current_weight). Zapobiega to ślepej
        # progresji po pojedynczym, niepewnym treningu  -  wymagana jest spójna
        # wykonawczość. Brak takiego dowodu - utrzymanie, nie podwyższenie.
        demonstrated_at_weight = reps_at_current_weight if reps_at_current_weight is not None else current_reps
        if demonstrated_at_weight < reps_max:
            return {
                "action": "maintain",
                "next_weight": current_weight,
                "next_reps": current_reps,
                "reason": f"Brak potwierdzonego pełnego zakresu ({reps_max}) przy obecnym ciężarze  -  utrzymuję {current_weight} kg, nie zwiększam obciążenia.",
            }
        # Ochrona przed zbyt dużym względnym skokiem ciężaru (np. hantle 2 kg -> 4 kg = +100%).
        # Gdy pojedynczy krok sprzętu przekracza 25% bieżącego ciężaru, najpierw wydłużamy
        # zakres powtórzeń (do reps_max + 3), zanim wymusimy skok obciążenia.
        if current_weight > 0 and (step / current_weight) > 0.25 and current_reps < reps_max + 3:
            target_reps = current_reps + 1
            return {
                "action": "progress_reps",
                "next_weight": current_weight,
                "next_reps": target_reps,
                "reason": (
                    f"Krok sprzętu (+{step} kg) to duży względny skok przy {current_weight} kg "
                    f"(+{step / current_weight:.0%}) — zamiast skoku ciężaru dodaję +1 powtórzenie (cel: {target_reps})."
                ),
            }
        # Siła / hipertrofia / inne: podnieś ciężar o 1 krok, wróć do dolnej granicy zakresu powtórzeń.
        # Eksplozywność jest obsługiwana wcześniej (ćwiczenia eksplozywne utrzymują receptę),
        # więc tutaj docierają tylko zwykłe ćwiczenia siłkowe  -  progresja bez zmian.
        if is_dumbbell and dumbbell_max_kg_per_dumbbell is not None:
            cap = float(dumbbell_max_kg_per_dumbbell)
            if current_weight >= cap:
                # Osiągnięto limit hantli użytkownika  -  zamiast przekraczać sprzęt, progresuj powtórzenia lub utrzymuj.
                return {
                    "action": "progress_reps" if current_reps < reps_max + 3 else "maintain",
                    "next_weight": cap,
                    "next_reps": min(current_reps + 1, reps_max + 3),
                    "reason": f"Osiągnięto maksymalny ciężar hantli ({cap} kg)  -  zwiększam powtórzenia zamiast obciążenia.",
                }
        new_weight = round_to_step(current_weight + step, step)

        # Bezpieczeństwo: limit skoku maksymalnie 10% bieżącego ciężaru (chyba że 1 krok to minimum)
        max_jump = max(step, current_weight * 0.10)
        if (new_weight - current_weight) > max_jump:
            new_weight = round_to_step(current_weight + max_jump, step)
        if new_weight <= current_weight:
            new_weight = current_weight + step
        if is_dumbbell and dumbbell_max_kg_per_dumbbell is not None:
            new_weight = min(new_weight, float(dumbbell_max_kg_per_dumbbell))

        return {
            "action": "progress_load",
            "next_weight": new_weight,
            "next_reps": reps_min,
            "reason": f"Osiągnięto {reps_max} powtórzeń przy kontrolowanym wysiłku  -  zwiększam ciężar o {step} kg (do {new_weight} kg) i wracam do {reps_min} powt.",
        }

    # W zakresie, ale poniżej góry zakresu -> ten sam ciężar, +1 powtórzenie
    target_reps = min(current_reps + 1, reps_max)
    return {
        "action": "progress_reps",
        "next_weight": current_weight,
        "next_reps": target_reps,
        "reason": f"W zakresie {reps_min}-{reps_max} powtórzeń  -  utrzymuję {current_weight} kg i dodaję +1 powtórzenie (cel: {target_reps})",
    }

