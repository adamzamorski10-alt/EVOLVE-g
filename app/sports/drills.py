"""Canonical basketball drill catalog.

The catalog is used by Sport, planning integrations and future drill loggers.
Every entry has a stable ID and a result model suitable for the training flow.
"""

from __future__ import annotations

from typing import Iterable, Optional


LEVEL_BEGINNER = "beginner"
LEVEL_INTERMEDIATE = "intermediate"
LEVEL_ADVANCED = "advanced"

RESULT_SCHEMAS: dict[str, dict] = {
    "shooting": {
        "result_type": "shooting",
        "label": "Skuteczność rzutu (trafienia / próby)",
        "fields": [
            {"name": "made", "label": "Trafienia", "type": "int", "unit": "szt.", "required": True, "min": 0, "max": 5000, "step": "1", "placeholder": "np. 18"},
            {"name": "attempts", "label": "Próby", "type": "int", "unit": "szt.", "required": True, "min": 1, "max": 5000, "step": "1", "placeholder": "np. 25"},
        ],
    },
    "shooting_sides": {
        "result_type": "shooting_sides",
        "label": "Skuteczność osobno dla lewej i prawej strony",
        "fields": [
            {"name": "left_made", "label": "Lewo — trafienia", "type": "int", "unit": "szt.", "required": True, "min": 0, "max": 1000, "step": "1", "placeholder": "np. 4"},
            {"name": "left_attempts", "label": "Lewo — próby", "type": "int", "unit": "szt.", "required": True, "min": 1, "max": 1000, "step": "1", "placeholder": "np. 5"},
            {"name": "right_made", "label": "Prawo — trafienia", "type": "int", "unit": "szt.", "required": True, "min": 0, "max": 1000, "step": "1", "placeholder": "np. 4"},
            {"name": "right_attempts", "label": "Prawo — próby", "type": "int", "unit": "szt.", "required": True, "min": 1, "max": 1000, "step": "1", "placeholder": "np. 5"},
        ],
    },
    "shooting_with_decisions": {
        "result_type": "shooting_with_decisions",
        "label": "Skuteczność rzutu i trafność decyzji",
        "fields": [
            {"name": "made", "label": "Trafienia", "type": "int", "unit": "szt.", "required": True, "min": 0, "max": 5000, "step": "1", "placeholder": "np. 8"},
            {"name": "attempts", "label": "Próby rzutów", "type": "int", "unit": "szt.", "required": True, "min": 1, "max": 5000, "step": "1", "placeholder": "np. 12"},
            {"name": "correct_decisions", "label": "Trafne decyzje", "type": "int", "unit": "szt.", "required": False, "min": 0, "max": 5000, "step": "1", "placeholder": "opcjonalnie"},
            {"name": "decision_attempts", "label": "Sytuacje decyzyjne", "type": "int", "unit": "szt.", "required": False, "min": 1, "max": 5000, "step": "1", "placeholder": "opcjonalnie"},
        ],
    },
    "shooting_with_turnovers": {
        "result_type": "shooting_with_turnovers",
        "label": "Skuteczność wykończenia i utraty piłki",
        "fields": [
            {"name": "made", "label": "Trafienia", "type": "int", "unit": "szt.", "required": True, "min": 0, "max": 5000, "step": "1", "placeholder": "np. 14"},
            {"name": "attempts", "label": "Próby", "type": "int", "unit": "szt.", "required": True, "min": 1, "max": 5000, "step": "1", "placeholder": "np. 18"},
            {"name": "errors", "label": "Utraty piłki", "type": "int", "unit": "szt.", "required": False, "min": 0, "max": 1000, "step": "1", "placeholder": "opcjonalnie"},
        ],
    },
    "target_attempts": {
        "result_type": "target_attempts",
        "label": "Liczba prób do osiągnięcia 10 trafień",
        "fields": [
            {"name": "attempts", "label": "Liczba prób do 10 trafień", "type": "int", "unit": "szt.", "required": True, "min": 10, "max": 5000, "step": "1", "placeholder": "np. 16"},
        ],
    },
    "streak": {
        "result_type": "streak",
        "label": "Najdłuższa seria trafień z rzędu",
        "fields": [
            {"name": "best_streak", "label": "Najdłuższa seria trafień", "type": "int", "unit": "szt.", "required": True, "min": 0, "max": 5000, "step": "1", "placeholder": "np. 14"},
        ],
    },
    "passing": {
        "result_type": "passing",
        "label": "Celność podań (celne / próby)",
        "fields": [
            {"name": "made", "label": "Celne podania", "type": "int", "unit": "szt.", "required": True, "min": 0, "max": 5000, "step": "1", "placeholder": "np. 14"},
            {"name": "attempts", "label": "Próby", "type": "int", "unit": "szt.", "required": True, "min": 1, "max": 5000, "step": "1", "placeholder": "np. 16"},
        ],
    },
    "passing_with_decisions": {
        "result_type": "passing_with_decisions",
        "label": "Celność podań i trafność decyzji",
        "fields": [
            {"name": "made", "label": "Celne podania", "type": "int", "unit": "szt.", "required": True, "min": 0, "max": 5000, "step": "1", "placeholder": "np. 12"},
            {"name": "attempts", "label": "Próby podań", "type": "int", "unit": "szt.", "required": True, "min": 1, "max": 5000, "step": "1", "placeholder": "np. 15"},
            {"name": "correct_decisions", "label": "Trafne decyzje", "type": "int", "unit": "szt.", "required": False, "min": 0, "max": 5000, "step": "1", "placeholder": "opcjonalnie"},
            {"name": "decision_attempts", "label": "Sytuacje decyzyjne", "type": "int", "unit": "szt.", "required": False, "min": 1, "max": 5000, "step": "1", "placeholder": "opcjonalnie"},
        ],
    },
    "decisions": {
        "result_type": "decisions",
        "label": "Trafne decyzje / próby i wykonania",
        "fields": [
            {"name": "correct_decisions", "label": "Trafne decyzje", "type": "int", "unit": "szt.", "required": True, "min": 0, "max": 5000, "step": "1", "placeholder": "np. 9"},
            {"name": "attempts", "label": "Próby decyzyjne", "type": "int", "unit": "szt.", "required": True, "min": 1, "max": 5000, "step": "1", "placeholder": "np. 12"},
            {"name": "made", "label": "Poprawne wykonania", "type": "int", "unit": "szt.", "required": False, "min": 0, "max": 5000, "step": "1", "placeholder": "opcjonalnie"},
        ],
    },
    "ball_handling": {
        "result_type": "ball_handling",
        "label": "Prowadzenie piłki (powtórzenia, błędy, opcj. czas)",
        "fields": [
            {"name": "attempts", "label": "Powtórzenia", "type": "int", "unit": "szt.", "required": False, "min": 1, "max": 5000, "step": "1", "placeholder": "np. 30"},
            {"name": "errors", "label": "Błędy kontroli", "type": "int", "unit": "szt.", "required": False, "min": 0, "max": 1000, "step": "1", "placeholder": "np. 2"},
            {"name": "time_seconds", "label": "Czas (opcj.)", "type": "float", "unit": "s", "required": False, "min": 0.1, "max": 36000, "step": "0.1", "placeholder": "np. 24.5"},
        ],
    },
    "distance_handling": {
        "result_type": "distance_handling",
        "label": "Czysty dystans i błędy kontroli",
        "fields": [
            {"name": "distance_meters", "label": "Czysty dystans", "type": "float", "unit": "m", "required": True, "min": 0.5, "max": 50000, "step": "0.5", "placeholder": "np. 56"},
            {"name": "errors", "label": "Utraty kontroli / błędy", "type": "int", "unit": "szt.", "required": False, "min": 0, "max": 1000, "step": "1", "placeholder": "opcjonalnie"},
        ],
    },
    "repetitions": {
        "result_type": "repetitions",
        "label": "Poprawne powtórzenia / próby",
        "fields": [
            {"name": "made", "label": "Poprawne powtórzenia", "type": "int", "unit": "szt.", "required": True, "min": 0, "max": 5000, "step": "1", "placeholder": "np. 10"},
            {"name": "attempts", "label": "Próby", "type": "int", "unit": "szt.", "required": True, "min": 1, "max": 5000, "step": "1", "placeholder": "np. 12"},
        ],
    },
    "repetitions_timed": {
        "result_type": "repetitions_timed",
        "label": "Poprawne powtórzenia i czas serii",
        "fields": [
            {"name": "made", "label": "Poprawne powtórzenia", "type": "int", "unit": "szt.", "required": True, "min": 0, "max": 5000, "step": "1", "placeholder": "np. 8"},
            {"name": "attempts", "label": "Próby", "type": "int", "unit": "szt.", "required": True, "min": 1, "max": 5000, "step": "1", "placeholder": "np. 10"},
            {"name": "time_seconds", "label": "Czas serii", "type": "float", "unit": "s", "required": True, "min": 0.1, "max": 36000, "step": "0.1", "placeholder": "np. 18.4"},
        ],
    },
    "timed": {
        "result_type": "timed",
        "label": "Czas przebiegu i błędy",
        "fields": [
            {"name": "time_seconds", "label": "Czas", "type": "float", "unit": "s", "required": True, "min": 0.1, "max": 36000, "step": "0.1", "placeholder": "np. 14.2"},
            {"name": "errors", "label": "Błędy", "type": "int", "unit": "szt.", "required": False, "min": 0, "max": 1000, "step": "1", "placeholder": "opcjonalnie"},
        ],
    },
    "defense_reaction": {
        "result_type": "defense_reaction",
        "label": "Czyste reakcje / obroty i błędy",
        "fields": [
            {"name": "made", "label": "Poprawne reakcje / obroty", "type": "int", "unit": "szt.", "required": True, "min": 0, "max": 5000, "step": "1", "placeholder": "np. 12"},
            {"name": "errors", "label": "Błędy", "type": "int", "unit": "szt.", "required": False, "min": 0, "max": 1000, "step": "1", "placeholder": "opcjonalnie"},
        ],
    },
    "vertical_jump": {
        "result_type": "vertical_jump",
        "label": "Wysokość wyskoku",
        "fields": [
            {"name": "value", "label": "Wysokość wyskoku", "type": "float", "unit": "cm", "required": True, "min": 1, "max": 200, "step": "0.5", "placeholder": "np. 62.5"},
        ],
    },
    "vertical_jump_stability": {
        "result_type": "vertical_jump_stability",
        "label": "Wysokość wyskoku i stabilność lądowania",
        "fields": [
            {"name": "value", "label": "Wysokość wyskoku", "type": "float", "unit": "cm", "required": True, "min": 1, "max": 200, "step": "0.5", "placeholder": "np. 60.0"},
            {"name": "landing_stability", "label": "Stabilność lądowania (1–5)", "type": "int", "unit": "pkt", "required": False, "min": 1, "max": 5, "step": "1", "placeholder": "1–5 (opcjonalnie)"},
        ],
    },
    "general": {
        "result_type": "general",
        "label": "Wynik ogólny",
        "fields": [
            {"name": "duration_seconds", "label": "Czas trwania", "type": "int", "unit": "s", "required": False, "min": 1, "max": 36000, "step": "1", "placeholder": "np. 600"},
            {"name": "value", "label": "Wynik", "type": "float", "unit": "", "required": False, "min": 0, "max": 100000, "step": "0.1", "placeholder": "opcjonalnie"},
            {"name": "unit", "label": "Jednostka", "type": "str", "unit": "", "required": False, "placeholder": "np. pkt / powt."},
        ],
    },
}

_DRILL_RESULT_TYPE: dict[str, str] = {
    # 15 primary drills
    "bball_three_point_five_spots": "shooting",
    "bball_free_throw_routine": "shooting",
    "bball_midrange_pullup": "shooting",
    "bball_catch_shoot_corner": "shooting",
    "bball_floater_contact": "shooting",
    "bball_stationary_crossover": "ball_handling",
    "bball_hesitation_cone": "ball_handling",
    "bball_mikan_finish": "shooting",
    "bball_eurostep_finish": "shooting",
    "bball_outlet_pass_decision": "passing",
    "bball_closeout_slide": "repetitions_timed",
    "bball_jump_stop_pivot": "repetitions",
    "bball_lane_agility": "timed",
    "bball_vertical_reach": "vertical_jump",
    "bball_live_finishing_read": "shooting_with_decisions",
    # Extended catalog drills (16-61)
    "bball_three_spot_form": "shooting",
    "bball_shootoff_backboard": "shooting_sides",
    "bball_three_corner_continuous": "shooting",
    "bball_three_shoot_move": "shooting",
    "bball_three_make_ten": "target_attempts",
    "bball_three_spot_stepback": "shooting",
    "bball_free_two_sets": "shooting",
    "bball_free_makes_before_miss": "streak",
    "bball_midrange_chair": "shooting",
    "bball_midrange_elbow": "shooting",
    "bball_midrange_turn": "shooting",
    "bball_catch_shoot_left_right": "shooting",
    "bball_catch_shoot_closeout": "shooting",
    "bball_ball_handler_oneball": "distance_handling",
    "bball_betweenlegs_alternating": "repetitions",
    "bball_betweenlegs_walk": "distance_handling",
    "bball_behindback_stationary": "repetitions",
    "bball_behindback_fullcourt": "ball_handling",
    "bball_combo_one_hand": "ball_handling",
    "bball_attack_closeout": "shooting_with_decisions",
    "bball_firststep_cones": "timed",
    "bball_live_oneonone": "shooting_with_decisions",
    "bball_layup_right": "shooting",
    "bball_layup_left": "shooting",
    "bball_reverse_layup": "shooting",
    "bball_reverse_contact": "shooting_with_turnovers",
    "bball_two_hand_finish": "shooting",
    "bball_contact_layup": "shooting_with_turnovers",
    "bball_chest_pass_wall": "passing",
    "bball_bounce_read": "passing_with_decisions",
    "bball_skip_pass": "passing",
    "bball_decision_three": "decisions",
    "bball_jump_stop_outlet": "repetitions",
    "bball_pivot_frontback": "repetitions",
    "bball_defense_stance": "repetitions_timed",
    "bball_defense_slide_reaction": "defense_reaction",
    "bball_defense_closeout_drive": "repetitions",
    "bball_defense_shell": "defense_reaction",
    "bball_agility_t_drill": "timed",
    "bball_rebound_agility": "repetitions_timed",
    "bball_jump_range": "vertical_jump_stability",
    "bball_box_jump_soft": "vertical_jump_stability",
    "bball_shuttle_reaction": "timed",
    "bball_situational_outlet": "passing_with_decisions",
    "bball_situational_drivekick": "shooting_with_decisions",
    "bball_situational_sidepick": "shooting_with_decisions",
}

_CATEGORY_RESULT_TYPE: dict[str, str] = {
    "Rzuty za 3 punkty": "shooting",
    "Rzuty wolne": "shooting",
    "Półdystans": "shooting",
    "Catch and shoot": "shooting",
    "Rzuty po koźle": "shooting",
    "Wykończenia spod kosza": "shooting",
    "Wykończenia kontaktowe": "shooting",
    "Layupy prawą i lewą ręką": "shooting",
    "Mechanika i powtarzalność rzutu": "shooting",
    "Sytuacje meczowe": "shooting",
    "Podania i podejmowanie decyzji": "passing",
    "Ball handling": "ball_handling",
    "Zmiany kierunku i tempa": "ball_handling",
    "Footwork": "repetitions",
    "Szybkość i zwinność": "timed",
    "Obrona": "timed",
    "Wyskok i przygotowanie atletyczne": "vertical_jump",
}


def _drill(
    *,
    drill_id: str,
    name: str,
    category: str,
    skills: list[str],
    goal: str,
    execution: list[str],
    equipment: list[str],
    location: str,
    level: str,
    duration: str,
    sets: str,
    repetitions: str,
    measurement: str,
    common_mistakes: list[str],
    easier_variant: str,
    harder_variant: str,
    progression: str,
    target_pct: Optional[int] = None,
) -> dict:
    """Create a complete catalog entry with explicit variant fields."""
    return {
        "id": drill_id,
        "name": name,
        "sport": "koszykówka",
        "category": category,
        "skills": skills,
        "goal": goal,
        "execution": execution,
        "equipment": equipment,
        "location": location,
        "level": level,
        "duration": duration,
        "sets": sets,
        "repetitions": repetitions,
        "measurement": measurement,
        "target_pct": target_pct,
        "common_mistakes": common_mistakes,
        "easier_variant": easier_variant,
        "harder_variant": harder_variant,
        "variants": [f"Łatwiej: {easier_variant}", f"Trudniej: {harder_variant}"],
        "progression": progression,
    }


_PARTICIPANT_MODE_SOLO = "solo"
_PARTICIPANT_MODE_PARTNER = "partner"
_PARTICIPANT_MODE_GROUP = "group"
_PARTICIPANT_MODE_SOLO_OR_PARTNER = "solo_or_partner"

# Classified from each drill's actual execution instructions, equipment, and variants.
_DRILL_PARTICIPANT_SPEC: dict[str, dict] = {
    # Solo drills (1 person)
    "bball_three_point_five_spots": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_free_throw_routine": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_midrange_pullup": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_floater_contact": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_stationary_crossover": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_hesitation_cone": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_mikan_finish": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_eurostep_finish": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_closeout_slide": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_jump_stop_pivot": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_lane_agility": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_vertical_reach": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_three_spot_form": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_shootoff_backboard": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_three_make_ten": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_three_spot_stepback": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_free_two_sets": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_free_makes_before_miss": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_midrange_chair": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_midrange_turn": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_ball_handler_oneball": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo; znacznik lub sygnał partnera)"},
    "bball_betweenlegs_alternating": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_betweenlegs_walk": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_behindback_stationary": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_behindback_fullcourt": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_combo_one_hand": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_firststep_cones": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_layup_right": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_layup_left": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_reverse_layup": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_chest_pass_wall": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo — podania o ścianę)"},
    "bball_pivot_frontback": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_defense_stance": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_agility_t_drill": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_jump_range": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_box_jump_soft": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},
    "bball_shuttle_reaction": {"mode": _PARTICIPANT_MODE_SOLO, "min": 1, "label": "1 osoba (solo)"},

    # Solo or partner drills (verified solo variant + partner execution)
    "bball_catch_shoot_corner": {
        "mode": _PARTICIPANT_MODE_SOLO_OR_PARTNER,
        "min": 1,
        "label": "1–2 osoby (solo ze ścianą/wyrzutem lub z partnerem)",
        "solo_variant": "Wariant solo: podanie o ścianę lub kontrolowany wyrzut piłki przed siebie (self-toss), ustawienie stóp i rzut z narożnika.",
    },
    "bball_three_corner_continuous": {
        "mode": _PARTICIPANT_MODE_SOLO_OR_PARTNER,
        "min": 1,
        "label": "1–2 osoby (solo ze ścianą/samoprzekazaniem lub z partnerem)",
        "solo_variant": "Wariant solo: zastąp podanie partnera podaniem od ściany lub szybkim kozłem i przejściem na drugi narożnik.",
    },
    "bball_three_shoot_move": {
        "mode": _PARTICIPANT_MODE_SOLO_OR_PARTNER,
        "min": 1,
        "label": "1–2 osoby (solo ze ścianą/wyrzutem lub z partnerem)",
        "solo_variant": "Wariant solo: po ścięciu odbierz piłkę od ściany lub po lekkim wyrzucie przed siebie i ustaw stopy przed rzutem.",
    },
    "bball_midrange_elbow": {
        "mode": _PARTICIPANT_MODE_SOLO_OR_PARTNER,
        "min": 1,
        "label": "1–2 osoby (solo z piłką na ławce/wyrzutem lub z partnerem)",
        "solo_variant": "Wariant solo: po ścięciu do łokcia odbierz piłkę ustawioną na ławce/znaczniku albo po lekkim wyrzucie przed siebie.",
    },
    "bball_reverse_contact": {
        "mode": _PARTICIPANT_MODE_SOLO_OR_PARTNER,
        "min": 1,
        "label": "1–2 osoby (solo nad osią ciała lub z partnerem kontaktowym)",
        "solo_variant": "Wariant solo: bez partnera — skup się na zmianie osi ciała, ochronie piłki przy biodrze i wykończeniu reverse.",
    },
    "bball_two_hand_finish": {
        "mode": _PARTICIPANT_MODE_SOLO_OR_PARTNER,
        "min": 1,
        "label": "1–2 osoby (solo z kozłem/tablicą lub po podaniu partnera)",
        "solo_variant": "Wariant solo: bez partnera — wejdź pod kosz z krótkim kozłem lub wyrzutem piłki o tablicę i wykończ oburącz.",
    },
    "bball_jump_stop_outlet": {
        "mode": _PARTICIPANT_MODE_SOLO_OR_PARTNER,
        "min": 1,
        "label": "1–2 osoby (solo jump stop + pivot/ściana lub podanie do partnera)",
        "solo_variant": "Wariant solo: wykonaj bieg z kozłem, jump stop i pivot, a następnie podanie o ścianę lub symulację outletu.",
    },

    # Partner drills (require at least 2 people)
    "bball_catch_shoot_left_right": {"mode": _PARTICIPANT_MODE_PARTNER, "min": 2, "label": "2+ osoby (podający partner)"},
    "bball_catch_shoot_closeout": {"mode": _PARTICIPANT_MODE_PARTNER, "min": 2, "label": "2+ osoby (partner robiący closeout)"},
    "bball_attack_closeout": {"mode": _PARTICIPANT_MODE_PARTNER, "min": 2, "label": "2+ osoby (partner jako obrońca w closeoucie)"},
    "bball_live_oneonone": {"mode": _PARTICIPANT_MODE_PARTNER, "min": 2, "label": "2 osoby (gra 1 na 1)"},
    "bball_contact_layup": {"mode": _PARTICIPANT_MODE_PARTNER, "min": 2, "label": "2+ osoby (partner dający kontrolowany kontakt)"},
    "bball_bounce_read": {"mode": _PARTICIPANT_MODE_PARTNER, "min": 2, "label": "2+ osoby (partner dający sygnał wyboru)"},
    "bball_skip_pass": {"mode": _PARTICIPANT_MODE_PARTNER, "min": 2, "label": "2+ osoby (partner odbierający skip pass)"},
    "bball_defense_slide_reaction": {"mode": _PARTICIPANT_MODE_PARTNER, "min": 2, "label": "2+ osoby (partner pokazujący sygnał)"},
    "bball_defense_closeout_drive": {"mode": _PARTICIPANT_MODE_PARTNER, "min": 2, "label": "2 osoby (atakujący i obrońca)"},
    "bball_rebound_agility": {"mode": _PARTICIPANT_MODE_PARTNER, "min": 2, "label": "2+ osoby (partner podający piłkę na zbiórkę)"},
    "bball_situational_drivekick": {"mode": _PARTICIPANT_MODE_PARTNER, "min": 2, "label": "2–3 osoby (partner/obrońca pomocniczy)"},

    # Group drills (require 3+ or 4+ people)
    "bball_outlet_pass_decision": {"mode": _PARTICIPANT_MODE_GROUP, "min": 3, "label": "3+ osoby (podający, obrońcy i cel)"},
    "bball_live_finishing_read": {"mode": _PARTICIPANT_MODE_GROUP, "min": 3, "label": "3+ osoby (podający + obrońca)"},
    "bball_decision_three": {"mode": _PARTICIPANT_MODE_GROUP, "min": 3, "label": "3–4+ osoby (partnerzy i sygnał obrońcy)"},
    "bball_situational_outlet": {"mode": _PARTICIPANT_MODE_GROUP, "min": 3, "label": "3+ osoby (atak 2v1: 2 atakujących + obrońca)"},
    "bball_situational_sidepick": {"mode": _PARTICIPANT_MODE_GROUP, "min": 3, "label": "3+ osoby (kozłujący, zasłaniający i obrońcy)"},
    "bball_defense_shell": {"mode": _PARTICIPANT_MODE_GROUP, "min": 4, "label": "4+ osoby (rotacja shell defense)"},
}


def _catalog_copy(drill: dict) -> dict:
    """Return a normalized copy and fill explicit variants for legacy entries."""
    result = dict(drill)
    result.setdefault("easier_variant", "")
    result.setdefault("harder_variant", "")
    if not result["easier_variant"] and result.get("variants"):
        first = str(result["variants"][0])
        result["easier_variant"] = (
            first.replace("Łatwiej:", "", 1)
            .replace("Latwiej:", "", 1)
            .replace("Wariant łatwiejszy:", "", 1)
            .replace("Wariant latwiejszy:", "", 1)
            .strip()
        )
    if not result["harder_variant"] and result.get("variants"):
        last = str(result["variants"][-1])
        result["harder_variant"] = (
            last.replace("Trudniej:", "", 1)
            .replace("Wariant trudniejszy:", "", 1)
            .strip()
        )
    result.setdefault("target_pct", None)
    result.setdefault("common_mistakes", [])
    drill_id = str(result.get("id") or "")
    result_type = (
        result.get("result_type")
        or _DRILL_RESULT_TYPE.get(drill_id)
        or _CATEGORY_RESULT_TYPE.get(result.get("category", ""), "general")
    )
    result["result_type"] = result_type
    result["result_schema"] = RESULT_SCHEMAS.get(result_type, RESULT_SCHEMAS["general"])

    spec = _DRILL_PARTICIPANT_SPEC.get(drill_id)
    if spec is not None:
        result["participant_mode"] = spec["mode"]
        result["min_participants"] = int(spec["min"])
        result["recommended_participants"] = spec["label"]
        result["solo_variant"] = spec.get("solo_variant") or ""
        result["participant_uncertainty"] = False
    else:
        result["participant_mode"] = "unknown"
        result["min_participants"] = 1
        result["recommended_participants"] = "Nieokreślone"
        result["solo_variant"] = ""
        result["participant_uncertainty"] = True
    return result


_BASKETBALL_DRILLS: tuple[dict, ...] = (
    {
        "id": "bball_three_point_five_spots",
        "name": "Rzuty za 3 punkty - pięć pozycji",
        "sport": "koszykówka",
        "category": "Rzuty za 3 punkty",
        "skills": ["mechanika rzutu", "skutecznosc", "powtarzalnosc"],
        "goal": "Utrwalić stabilny rzut z obu narożników, skrzydeł i szczytu.",
        "execution": [
            "Rozstaw pięć pozycji: dwa narożniki, dwa skrzydła i szczyt.",
            "Wykonaj po 5 rzutów z każdej pozycji bez zmiany ustawienia czułości.",
            "Po każdym pudle sprawdź stopy, rytm i tor ręki.",
            "Oddaj serie po 5 rzutów bez przerwy dłuższej niż 20 sekund.",
        ],
        "equipment": ["Piłka do koszykówki", "Kosz", "Znaczniki"],
        "location": "Boisko koszykarskie",
        "level": LEVEL_INTERMEDIATE,
        "duration": "20 min",
        "sets": "5 serii",
        "repetitions": "5 rzutów z pozycji",
        "measurement": "trafienia / 25 prób",
        "target_pct": 60,
        "common_mistakes": ["Wypychanie piłki ramieniem zamiast nadgarstkiem", "Zmienianie stóp między serią a serią", "Śpieszny wyrzut po pudle"],
        "variants": ["Łatwiej: najpierw wykonaj 3 serie z krótszego dystansu.", "Trudniej: skróć limit na serię do 10 sekund i wykonaj ją po ruchu."],
        "progression": "Osiągnij 15/25 trafień w dwóch kolejnych sesjach, potem skróć czas na serię lub dodaj obrońcę.",
    },
    {
        "id": "bball_free_throw_routine",
        "name": "Rzuty wolne - seria z rutyną",
        "sport": "koszykówka",
        "category": "Rzuty wolne",
        "skills": ["rutyna", "koncentracja", "mechanika"],
        "goal": "Zbudować powtarzalną rutynę rzutu wolnego bez zmian pod presją.",
        "execution": [
            "Ustaw stopy wewnątrz linii i wybierz jeden punkt celu.",
            "Wykonaj 2 spokojne oddechy i 1-3 takie same kroki przygotowawcze.",
            "Oddaj rzut bez szybkieego zmieniania oceny wyniku w trakcie serii.",
            "Powtórz 10 rzutów, po czym zapisz trafienia i obserwacje.",
        ],
        "equipment": ["Piłka do koszykówki", "Kosz"],
        "location": "Linia rzutów wolnych",
        "level": LEVEL_BEGINNER,
        "duration": "15 min",
        "sets": "5 serii",
        "repetitions": "4 rzuty",
        "measurement": "trafienia / próby",
        "target_pct": 80,
        "common_mistakes": ["Różna rutyna przed każdym rzutem", "Zbyt szybki rytm oddechu", "Nieutrzymany łuk"],
        "variants": ["Latwiej: 2 oddechy i pelny reset. Trudniej: rzut po krótkim biegu lub pozycjonowaniu obronnym."],
        "progression": "Po 80% trafień przez dwie sesje dodaj bieg i presję czasową.",
    },
    {
        "id": "bball_midrange_pullup",
        "name": "Mid-range pull-up po koźle",
        "sport": "koszykówka",
        "category": "Półdystans",
        "skills": ["hamowanie", "balans", "rzut po kozle"],
        "goal": "Oddać równoważny rzut po zatrzymaniu z kozła.",
        "execution": [
            "Startuj z triple-threat i wykonaj jeden mocny kozioł.",
            "Zatrzymaj się jednym krótkim krokiem i ułóż stopy równolegle.",
            "Przyjmij piłkę do gardy i wykonaj podskok bez odsuwania się.",
            "Powtórz z obu stron kosza.",
        ],
        "equipment": ["Piłka do koszykówki", "Kosz", "Znaczniki"],
        "location": "Półdystansowe strefy",
        "level": LEVEL_INTERMEDIATE,
        "duration": "18 min",
        "sets": "4 serie",
        "repetitions": "5 rzutów na stronę",
        "measurement": "trafienia / próby",
        "target_pct": 68,
        "common_mistakes": ["Zatrzymanie na palcach bez stabilnej podstawy", "Podnoszenie piłki zbyt wysoko", "Pomijanie końcowego kroku hamującego"],
        "variants": ["Latwiej bez obrońcy i z wolnym tempem.", "Trudniej po zmianie kierunku i z ograniczeniem czasu."],
        "progression": "Najpierw porównaj trafienia z obu stron, następnie dodaj obrońcę i ruch po koszu.",
    },
    {
        "id": "bball_catch_shoot_corner",
        "name": "Catch and shoot z narożnika",
        "sport": "koszykówka",
        "category": "Catch and shoot",
        "skills": ["przyjęcie", "gotowość rzutu", "timing bez piłki"],
        "goal": "Przeprowadzić szybkie przyjęcie i rzut z pozycji narożnej.",
        "execution": [
            "Stań poza linią trzech punktów z gotowymi stopami.",
            "Partner lub ściana podaje piłkę między nogami partnera.",
            "Przyjmij piłkę w gardzie i ustaw stopy równolegle.",
            "Wyrzuć rzut natychmiast po znalezieniu równowagi.",
        ],
        "equipment": ["Piłka do koszykówki", "Kosz", "Partner lub ściana"],
        "location": "Narożnik i skrzydło",
        "level": LEVEL_BEGINNER,
        "duration": "15 min",
        "sets": "4 serie",
        "repetitions": "5 rzutów",
        "measurement": "trafienia / próby",
        "target_pct": 70,
        "common_mistakes": ["Oczekiwanie na piłkę zamiast gotowej pozycji", "Stawianie stóp po wyrzuceniu", "Za wczesny lub za późny wyrzut"],
        "variants": ["Latwiej z podaniem pod klatkę.", "Trudniej po ścinaniu i z podaniem z drugiej strony boiska."],
        "progression": "Po serii 70% przyspiesz podanie i dodaj dwa kroki ruchowe przed odbiorem.",
    },
    {
        "id": "bball_floater_contact",
        "name": "Floater po koźle",
        "sport": "koszykówka",
        "category": "Rzuty po koźle",
        "skills": ["czucie dystansu", "rzut nad obronca", "kontrola tempa"],
        "goal": "Wykonać miękkie wykończenie nad wyciągniętą ręką obrońcy.",
        "execution": [
            "Wejdź w półdystans jednym mocnym kozłem.",
            "Zatrzymaj piłkę przy biodrze i wybierz niski punkt trafienia.",
            "Wysuń ramię i wypuść piłkę na krótkiej, miękkiej paraboli.",
            "Powtórz z prawego i lewego boku kosza.",
        ],
        "equipment": ["Piłka do koszykówki", "Kosz"],
        "location": "Strefa kolorowana",
        "level": LEVEL_INTERMEDIATE,
        "duration": "15 min",
        "sets": "4 serie",
        "repetitions": "5 rzutów na stronę",
        "measurement": "trafienia / próby",
        "target_pct": 65,
        "common_mistakes": ["Za mocny i wysoki wyrzut", "Brak kontroli pierwszego kroku", "Rzut z oddalonej ręki zamiast w kierunku kosza"],
        "variants": ["Latwiej bez obrońcy.", "Trudniej z pasywnym obrońcą i ograniczeniem czasu."],
        "progression": "Po 65% z obu stron dodaj zmianę tempa i obrońcę.",
    },
    {
        "id": "bball_stationary_crossover",
        "name": "Crossover w miejscu",
        "sport": "koszykówka",
        "category": "Ball handling",
        "skills": ["kontrola piłki", "niskie prowadzenie", "szybka zmiana ręki"],
        "goal": "Rozwinąć czystą i niską zmianę ręki przed ciałem.",
        "execution": [
            "Przyjmij niską, stabilną pozycję z równą wagą na obu stopach.",
            "Prowadź piłkę nisko przed ciałem i przenoś ją z jednej ręki do drugiej.",
            "Trzymaj głowę uniesioną i nie patrz na piłkę.",
            "Wykonaj serie z równą liczbą zmian na każdą stronę.",
        ],
        "equipment": ["Piłka do koszykówki"],
        "location": "Hala lub boisko",
        "level": LEVEL_BEGINNER,
        "duration": "10 min",
        "sets": "4 serie",
        "repetitions": "20 zmian",
        "measurement": "czas + liczba błędów",
        "target_pct": None,
        "common_mistakes": ["Podnoszenie tułowia", "Wysokie kozłowanie", "Patrzenie w dół"],
        "variants": ["Latwiej wolnym tempem.", "Trudniej z zamkniętymi oczami lub zmianą tempa."],
        "progression": "20 czystych zmian bez patrzenia na piłkę, potem dodaj pierwszy krok do przodu.",
    },
    {
        "id": "bball_hesitation_cone",
        "name": "Hesitation crossover na slalomie",
        "sport": "koszykówka",
        "category": "Zmiany kierunku i tempa",
        "skills": ["hesitation", "crossover", "pierwszy krok"],
        "goal": "Zmienić tempo i natychmiast przyspieszyć po zmianie kierunku.",
        "execution": [
            "Ustaw 4 znaczniki w linii co 2-3 metry.",
            "Prowadź piłkę z równym tempem do każdego znacznika.",
            "Krótko zwolnij tułów i wykonaj crossover przy znaczniku.",
            "Przyspiesz po zmianie ręki i obiegnij kolejny marker.",
        ],
        "equipment": ["Piłka do koszykówki", "4 pachołki"],
        "location": "Boisko lub hala",
        "level": LEVEL_INTERMEDIATE,
        "duration": "12 min",
        "sets": "4 serie",
        "repetitions": "4 przejazdy",
        "measurement": "czas + błędy kontroli",
        "target_pct": None,
        "common_mistakes": ["Zatrzymanie całego ciała zamiast zmiany tempa", "Przyspieszenie przed zamknięciem crossover", "Patrzenie na piłkę"],
        "variants": ["Latwiej wolniejsze pachołki.", "Trudniej z bezdotykowym obrońcą i timerem."],
        "progression": "Kontroluj dwa czyste przejazdy, potem skracaj czas o 5-10% bez utraty kontroli.",
    },
    {
        "id": "bball_mikan_finish",
        "name": "Mikan drill - obie strony",
        "sport": "koszykówka",
        "category": "Wykończenia spod kosza",
        "skills": ["layup oburącz", "praca nóg", "zbiórka"],
        "goal": "Wykończać oburącz w szybkim rytmie pod koszem.",
        "execution": [
            "Stań pod koszem z piłką i zacznij ruch naprzemiennie po lewej i prawej stronie.",
            "Zrób layup z oddalonej ręki i natychmiast wróć pod kosz.",
            "Wykończenie prowadz kilka minut bez oplotu.",
            "Po serii zamień strone startowa.",
        ],
        "equipment": ["Piłka do koszykówki", "Kosz"],
        "location": "Obszar pod koszem",
        "level": LEVEL_BEGINNER,
        "duration": "10 min",
        "sets": "2 serie",
        "repetitions": "10 layupów na stronę",
        "measurement": "trafienia / próby",
        "target_pct": 85,
        "common_mistakes": ["Zarówno krok jak i odbicie są z tej samej strony", "Zbyt wysoki krok", "Szybkie tempo kosztem trafienia"],
        "variants": ["Latwiej wolno i bez licznik czasu.", "Trudniej po odbiciu lub zbiórce."],
        "progression": "Po 34/40 trafień dodaj odbiór, zbiórkę i naprzemienny start.",
    },
    {
        "id": "bball_eurostep_finish",
        "name": "Euro step z wykończeniem",
        "sport": "koszykówka",
        "category": "Wykończenia kontaktowe",
        "skills": ["protect ball", "Euro step", "work of feet"],
        "goal": "Skutecznie zmienić kierunek i ochronić piłkę przy wykończeniu.",
        "execution": [
            "Rozpocznij kozioł po prawej stronie i prowadź prędkość do kosza.",
            "Zrób pierwszy krok w stronę obrońcy, drugi w przeciwną stronę.",
            "Przytrzymaj piłkę przy biodrze i użyj tablicy.",
            "Powtórz z lewej strony.",
        ],
        "equipment": ["Piłka do koszykówki", "Kosz"],
        "location": "Korytarz ataku",
        "level": LEVEL_ADVANCED,
        "duration": "15 min",
        "sets": "4 serie",
        "repetitions": "4 powtórzenia na stronę",
        "measurement": "trafienia / próby",
        "target_pct": 72,
        "common_mistakes": ["Zbyt duże kroki bez kontroli", "Prawa ręka zbyt daleko od ciała", "Opóźniony drugi krok"],
        "variants": ["Łatwiej: ćwicz bez obrońcy i z wolnym tempem.", "Trudniej: dodaj pasywny kontakt i ogranicz liczbę kroków."],
        "progression": "Po 8/10 czystych powtórzeń dodaj pasywny kontakt i szybkie wejście po koźle.",
    },
    {
        "id": "bball_outlet_pass_decision",
        "name": "Outlet pass i szybka decyzja",
        "sport": "koszykówka",
        "category": "Podania i podejmowanie decyzji",
        "skills": ["podanie", "odczyt obrońcy", "quick decision"],
        "goal": "Oddać dokładne podanie po zbiórce i podjąć prawidłową decyzję.",
        "execution": [
            "Partner symuluje zbiórkę i przekazuje piłkę do outletu.",
            "Widzisz jednego obrońcę po lewej i jednego po prawej stronie.",
            "Oddaj bounce lub chest pass do wolnej strony bez patrzenia na piłkę.",
            "Powtórz serię ze zmianą stron i ustaw obrońcę w centralnym położeniu.",
        ],
        "equipment": ["Piłka do koszykówki", "Znaczniki", "Partner"],
        "location": "Połowa lub cala boisko",
        "level": LEVEL_INTERMEDIATE,
        "duration": "12 min",
        "sets": "4 serie",
        "repetitions": "8 podan",
        "measurement": "trafne podania / próby",
        "target_pct": 75,
        "common_mistakes": ["Podanie bez odczytu obrońcy", "Zbyt wysoka piłka", "Patrzenie tylko na partnera"],
        "variants": ["Latwiej bez obrońcy.", "Trudniej z szybkim obrońcą i limitem 2 sekund."],
        "progression": "Po 30/40 trafnych podan dodaj kozioł po odbiorze i szybką kontynuację.",
    },
    {
        "id": "bball_closeout_slide",
        "name": "Defensive closeout i slide",
        "sport": "koszykówka",
        "category": "Obrona",
        "skills": ["closeout", "pozycja obronna", "praca nóg"],
        "goal": "Zamykać rzut bez utraty równowagi i bez ataku na blefa.",
        "execution": [
            "Startuj z pozycji obronnej wewnątrz pola.",
            "Sprinterskim krokiem szybko dojdź do znacznika.",
            "Ostatnie kroki wykonaj skrócone i rozluźnij ciało.",
            "Przejdz w defensive slide w lewo i prawo bez krzyzowania nóg.",
        ],
        "equipment": ["Pachołki", "Stopka startowa"],
        "location": "Boisko koszykarskie",
        "level": LEVEL_BEGINNER,
        "duration": "12 min",
        "sets": "5 serii",
        "repetitions": "2 przesunięcia na stronę",
        "measurement": "czas serii + poprawne powtórzenia",
        "target_pct": 85,
        "common_mistakes": ["Krzyżowanie nóg", "Stopy za szeroko", "Podnoszenie się w chwili closeoutu"],
        "variants": ["Latwiej bez sprintu.", "Trudniej po podaniu i zmianie kierunku."],
        "progression": "Po czystej technice skróć dystans reakcji i dodaj partnera.",
    },
    {
        "id": "bball_jump_stop_pivot",
        "name": "Footwork - jump stop i pivot",
        "sport": "koszykówka",
        "category": "Footwork",
        "skills": ["jump stop", "pivot", "równowaga"],
        "goal": "Zatrzymać ruch w równowadze i zmienić kierunek bez utraty piłki.",
        "execution": [
            "Biegnij do znacznika z kontrolowanym rytmem.",
            "Wykonaj jump stop tak, aby obie stopy dotknęły podłoża jednocześnie.",
            "Wybierz pivot i zmień kierunek bez oderwania osi.",
            "Powtórz z prawej i lewej strony.",
        ],
        "equipment": ["Piłka do koszykówki", "Pachołki"],
        "location": "Boisko koszykarskie",
        "level": LEVEL_BEGINNER,
        "duration": "10 min",
        "sets": "4 serie",
        "repetitions": "6 powtórzeń",
        "measurement": "czyste powtórzenia / próby",
        "target_pct": 85,
        "common_mistakes": ["Jedna stopa ląduje przed drugą", "Odbieranie osi pivotu", "Zbyt szybkie skręty bez równowagi"],
        "variants": ["Łatwiej: ćwicz bez piłki.", "Trudniej: dodaj kozłoowanie i presję czasową."],
        "progression": "Po 20 czystych powtórzeń dodaj podanie i rzut po stop.",
    },
    {
        "id": "bball_lane_agility",
        "name": "Lane agility - zmiany kierunku",
        "sport": "koszykówka",
        "category": "Szybkość i zwinność",
        "skills": ["zwinność", "przyspieszenie", "hamowanie"],
        "goal": "Poprawić szybkość zmian kierunku i wytrzymac czyste tempo.",
        "execution": [
            "Ustaw znaczniki na linii rzutów i bocznych liniach.",
            "Przemieszczaj się z obrotem i defensivnym śladem.",
            "Dotykaj każdego znacznika i zachowaj niska pozycje.",
            "Po serii zrób pełny odpoczynek.",
        ],
        "equipment": ["Pachołki", "Stoper"],
        "location": "Boisko koszykarskie",
        "level": LEVEL_INTERMEDIATE,
        "duration": "10 min",
        "sets": "4 serie",
        "repetitions": "1 przebieg",
        "measurement": "czas w sekundach + błędy",
        "target_pct": None,
        "common_mistakes": ["Krzyżowanie stóp", "Brak hamowania przed zmianą kierunku", "Ruch głową i ciała bez kontroli"],
        "variants": ["Latwiej bez stopera i z wolniejszym tempem.", "Trudniej po pełnym sprincie i z liczbą powtórzeń."],
        "progression": "Porównuj czas przy tej samej technice, tylko po stabilnym 3-seryjnym pomiarze.",
    },
    {
        "id": "bball_vertical_reach",
        "name": "Wyskok dosiężny z miejsca",
        "sport": "koszykówka",
        "category": "Wyskok i przygotowanie atletyczne",
        "skills": ["wyskok", "koordynacja", "wykończenie"],
        "goal": "Zmierz maksymalny wyskok i utrwalać czystą mechanikę skoku.",
        "execution": [
            "Zaznacz zasięg stojący i ustaw jeden rytmiczny dotyk do testu.",
            "Stań stabilnie, zegnij kolana i wykonaj maksymalny wyskok.",
            "Dotknij znacznika najwyżej i wyląduj bez utraty kontroli.",
            "Zrób 3 próby po pełnym odpoczynku.",
        ],
        "equipment": ["Vertec lub taśma z ruchomymi znacznikiem"],
        "location": "Hala",
        "level": LEVEL_BEGINNER,
        "duration": "8 min",
        "sets": "3 próby",
        "repetitions": "1 wyskok",
        "measurement": "wysokość wyskoku w cm",
        "target_pct": None,
        "common_mistakes": ["Kąt skoku zamiast pionowego odbicia", "Przerwanie serii przy zmęczeniu", "Brak pełnego odpoczynku"],
        "variants": ["Latwiej bez miernika.", "Trudniej z podjazdem i rozbiegowym wyskokiem."],
        "progression": "Mierz co 2-4 tygodnie; nie powtarzaj maksymalnych wyskoków codziennie.",
    },
    {
        "id": "bball_live_finishing_read",
        "name": "Wykończenie z czytaniem obrońcy",
        "sport": "koszykówka",
        "category": "Sytuacje meczowe",
        "skills": ["reading defender", "finishing", "decision making"],
        "goal": "Wybrać layup, floater lub rzut po realnej reakcji obrońcy.",
        "execution": [
            "Partner zaczyna z obrońcą i poda piłkę do wejścia.",
            "Po pierwszym kroku odczytaj pozycję obrońcy i wybierz końcówkę.",
            "Użyj jednego z trzech wariantów: layup, Euro step lub floater.",
            "Zapisz trafienie i wskazaną decyzję.",
        ],
        "equipment": ["Piłka do koszykówki", "Kosz", "Partner i obrońca"],
        "location": "Hala lub boisko",
        "level": LEVEL_ADVANCED,
        "duration": "20 min",
        "sets": "5 serii",
        "repetitions": "4 wejścia",
        "measurement": "trafienia / próby i trafna decyzja",
        "target_pct": 65,
        "common_mistakes": ["Nie zmienianie decyzji po ruchu obrońcy", "Wybór kontaktu przy słabym wykończeniu", "Brak ochrony piłki"],
        "variants": ["Latwiej z obrońcą pasywnym.", "Trudniej z obrońcą aktywnym i ograniczeniem czasu."],
        "progression": "Po 70% trafień i trafnych decyzjach przejdź do 2v2 lub live sparing.",
    },
    _drill(drill_id="bball_three_spot_form", name="Mechanika rzutu - trzy punkty formy", category="Mechanika i powtarzalność rzutu", skills=["wyprost nóg", "równowaga", "nadgarstek"], goal="Wyćwiczyć ten sam tor rzutu z bliskiej i średniej odległości.", execution=["Ustaw piłkę na liniowej wysokości klatki.", "Wykonaj przysiad i wyrzut bez odrywania oczu od obręczy.", "Zatrzymaj rękę w pozycji follow-through.", "Oddaj 3 serie po 8 rzutów i oceniaj tylko powtarzalność toru."], equipment=["Piłka do koszykówki", "Kosz"], location="Boisko pod koszem", level=LEVEL_BEGINNER, duration="12 min", sets="3 serie", repetitions="8 rzutów", measurement="trafienia / próby", target_pct=None, common_mistakes=["Wyrzut samymi ramionami", "Nierówne stopy", "Szybkie opuszczanie ręki po oddaniu"], easier_variant="Zacznij z dystansu 2-3 m.", harder_variant="Przenieś serię na linię rzutów wolnych.", progression="Najpierw utrwal spokojny tor przez 24 czyste powtórzenia, następnie zwiększaj dystans pojedynczym krokiem."),
    _drill(drill_id="bball_shootoff_backboard", name="Rzuty z lewego i prawego boku tablicy", category="Mechanika i powtarzalność rzutu", skills=["kąt rzutu", "tablica", "powtarzalność"], goal="Rozwinąć kontrolę kątów i odbicia od tablicy.", execution=["Wybierz punkt pod lewym i prawym koszem.", "Oddaj po 5 rzutów z podobnego kąta.", "Próbuj trafiać ten sam kwadrat tablicy.", "Zapisz trafienia osobno dla każdej strony."], equipment=["Piłka do koszykówki", "Kosz"], location="Strefa kolorowana", level=LEVEL_INTERMEDIATE, duration="15 min", sets="4 serie", repetitions="5 rzutów na stronę", measurement="trafienia / próby osobno dla stron", target_pct=None, common_mistakes=["Zły punkt odbicia", "Zbyt mocna piłka", "Inna mechanika po zmianie strony"], easier_variant="Stań blisko kosza.", harder_variant="Odsuń się o jeden krok i dodaj ruch po kozle.", progression="Celuj w lepszą stabilność obu stron; porównuj wyniki dopiero po co najmniej 20 próbach na stronę."),
    _drill(drill_id="bball_three_corner_continuous", name="Szereg rzutów za 3 z narożnika", category="Rzuty za 3 punkty", skills=["catch and shoot", "rytmu", "skuteczność"], goal="Zbudować skuteczność i płynność z obu narożników.", execution=["Startuj z piłką przy linii bocznej.", "Podaj partnerowi i natychmiast odbierz zwrotny podanie.", "Oddaj rzut z narożnika, złap piłkę i przejdź na drugi narożnik.", "Wykonaj serię bez zatrzymywania biegu."], equipment=["Piłka do koszykówki", "Kosz", "Partner"], location="Boisko koszykarskie", level=LEVEL_INTERMEDIATE, duration="15 min", sets="3 serie", repetitions="8 rzutów na serię", measurement="trafienia / próby", target_pct=None, common_mistakes=["Zbyt wolne przygotowanie stóp", "Strata tempa podczas zmiany strony", "Brak komunikacji z podającym"], easier_variant="Długie podanie zastąp podaniem od ściany.", harder_variant="Połóż maksymalnie 12 sekund na jedną stronę.", progression="Kontynuuj serię, aż ruch i rytm będą stabilne; dodaj dystans dopiero po utrzymaniu jakości."),
    _drill(drill_id="bball_three_shoot_move", name="Rzuty za 3 po ruchu bez piłki", category="Rzuty za 3 punkty", skills=["ruch bez piłki", "catch and shoot", "timing"], goal="Dopracować odbiór piłki i rzut po ścinaniu.", execution=["Startuj za linią trzech punktów.", "Zrób mocne ścinanie pod skrzydłem.", "Wyjdź na piłkę i ustaw stopy przed wyrzutem.", "Powtórz z każdej strony po 6 rzutów."], equipment=["Piłka do koszykówki", "Kosz", "Partner lub ściana"], location="Boisko koszykarskie", level=LEVEL_INTERMEDIATE, duration="18 min", sets="4 serie", repetitions="6 rzutów", measurement="trafienia / próby", target_pct=None, common_mistakes=["Ścinanie bez kontroli kierunku", "Rzut z lekkiego opóźnienia", "Podnoszenie stóp po przyjęciu"], easier_variant="Najpierw ćwicz sam odbiór bez rzutów.", harder_variant="Dodaj ograniczony czas i pasywnego obrońcę.", progression="Porównuj trafienia z obu stron i przejdź do pełnego tempa dopiero po stabilnej mechanice."),
    _drill(drill_id="bball_three_make_ten", name="Dziesięć trafień za 3 z jednego miejsca", category="Rzuty za 3 punkty", skills=["koncentracja", "powtarzalność", "precyzja"], goal="Wyciszyć wynik i utrzymać technikę do 10 trafień.", execution=["Wybierz jedno miejsce za łukiem.", "Nie zmieniaj pozycji dopóki nie zaliczysz 10 trafień.", "Zapisuj liczbę prób potrzebnych do dziesięciu trafień.", "Powtórz z innego miejsca dopiero po pełnej serii."], equipment=["Piłka do koszykówki", "Kosz"], location="Boisko koszykarskie", level=LEVEL_BEGINNER, duration="15 min", sets="1-3 serie", repetitions="10 trafień na miejsce", measurement="liczba prób do 10 trafień", target_pct=None, common_mistakes=["Zbyt szybkie tempo po stracie kolejki", "Zmiana rytmu po pudle", "Porzucanie techniki dla szybkości"], easier_variant="Wykonaj z półdystansu.", harder_variant="Dodaj ruch przed rzutem i ogranicz czas serii.", progression="Porównuj liczbę prób z tej samej pozycji z sesji do sesji."),
    _drill(drill_id="bball_three_spot_stepback", name="Step-back za trzy z obu stron", category="Rzuty za 3 punkty", skills=["step-back", "balans", "rzut po koźle"], goal="Oddać skuteczny rzut po odłożeniu się od obrońcy.", execution=["Zrób jeden mocny kozioł i krok w tył.", "Zatrzymaj się z równą wagą na obu stopach.", "Wyrzuć piłkę bez cofania tułowia do tyłu.", "Powtórz z lewej i prawej strony."], equipment=["Piłka do koszykówki", "Kosz"], location="Linia trzech punktów", level=LEVEL_ADVANCED, duration="18 min", sets="4 serie", repetitions="5 rzutów na stronę", measurement="trafienia / próby", target_pct=None, common_mistakes=["Za duży krok bez równowagi", "Przenoszenie tułowia zbyt mocno do tyłu", "Rzut przed ustawieniem stóp"], easier_variant="Najpierw ćwicz zatrzymanie bez kozła.", harder_variant="Dodaj pasywnego obrońcę i 5-sekundowy limit decyzji.", progression="Zwiększaj tempo dopiero po zachowaniu równowagi i stabilnego lądowania."),
    _drill(drill_id="bball_free_two_sets", name="Rzuty wolne po wysiłku", category="Rzuty wolne", skills=["koncentracja", "mechanika", "gotowość"], goal="Zachować stabilny rytm rzutu po krótkim wysiłku.", execution=["Wykonaj 20 sekund szybkiego biegu między liniami.", "Natychmiast oddaj 5 rzutów wolnych.", "Oddychaj spokojnie przed każdym rzutem.", "Powtórz serię po pełnym odpoczynku."], equipment=["Piłka do koszykówki", "Kosz"], location="Boisko i linia rzutów wolnych", level=LEVEL_ADVANCED, duration="12 min", sets="3 serie", repetitions="5 rzutów", measurement="trafienia / próby po wysiłku", target_pct=None, common_mistakes=["Wyścig z oddechem", "Zmiana mechaniki przy zmęczeniu", "Za szybkie tempo serii"], easier_variant="Zastąp bieg marszem po boisku.", harder_variant="Dodaj 30 sekund footworku przed linią.", progression="Porównuj skuteczność po wysiłku i po powrocie do spokoju, bez forsowania kolejnych serii."),
    _drill(drill_id="bball_free_makes_before_miss", name="Rzuty wolne - seriowany bieg trafień", category="Rzuty wolne", skills=["skupienie", "powtarzalność"], goal="Budować długość serii trafionych rzutów wolnych.", execution=["Ustaw licznik trafień i prób.", "Oddawaj ruty aż do pierwszego pudła.", "Zapisz długość serii i wykonaj kolejną próbę od nowa.", "Wykonaj łącznie 3 series."], equipment=["Piłka do koszykówki", "Kosz"], location="Linia rzutów wolnych", level=LEVEL_INTERMEDIATE, duration="10 min", sets="3 serie", repetitions="do pierwszego pudła", measurement="najdłuższa seria trafień", target_pct=None, common_mistakes=["Zmiana rytuału po niskiej serii", "Śpieszenie kolejnych rzutów", "Testowanie zamiast powtarzania mechaniki"], easier_variant="Zwiększ odległość dopiero po serii spokoju.", harder_variant="Dodaj jedną rozproszającą uwagę przed rzutem.", progression="Porównuj średnią długość serii z kilku treningów."),
    _drill(drill_id="bball_midrange_chair", name="Półdystans z jednego kozła", category="Półdystans", skills=["zatrzymanie", "pull-up", "równowaga"], goal="Wyćwiczyć rzut po jednym kontrolowanym kozle.", execution=["Startuj z kozła prosto do kosza.", "Po jednym mocnym kozle wykonaj krótkie zatrzymanie.", "Podnieś piłkę i oddaj rzut bez dodatkowego kroku.", "Powtórz po każdym boku."], equipment=["Piłka do koszykówki", "Kosz", "Znacznik"], location="Półdystansowa strefa", level=LEVEL_BEGINNER, duration="12 min", sets="4 serie", repetitions="5 rzutów na stronę", measurement="trafienia / próby", target_pct=None, common_mistakes=["Dodatkowy kozioł po zatrzymaniu", "Niepełne oddanie ciała", "Opóźniona decyzja o rzucie"], easier_variant="Stań bliżej kosza i kozłuj wolno.", harder_variant="Dodaj obrońcę i skróć czas pierwszego kozła.", progression="Dodaj dystans dopiero po stabilnym odtworzeniu mechaniki i wyniku z obu stron."),
    _drill(drill_id="bball_midrange_elbow", name="Rzut z łokcia po ścinaniu", category="Półdystans", skills=["ruch bez piłki", "closeout", "rzut"], goal="Oddać rzut z obu łokci boiska po ścinaniu.", execution=["Ustaw partnera lub tarczę po stronie ścinania.", "Wykonaj mocne ścinanie do łokcia.", "Oddaj rzut po odbiorze podania.", "Zmień stronę i powtórz serię."], equipment=["Piłka do koszykówki", "Kosz", "Partner"], location="Boisko koszykarskie", level=LEVEL_INTERMEDIATE, duration="15 min", sets="4 serie", repetitions="5 rzutów na stronę", measurement="trafienia / próby", target_pct=None, common_mistakes=["Późne ścinanie", "Brak wyprostowanych rąk po odbiorze", "Rzut poza równowagą"], easier_variant="Podanie zastąp ustawieniem piłki na ławce.", harder_variant="Wprowadź pasywnego obrońcę i skróć czas odbioru.", progression="Celuj w powtarzalny timing, nie wyłącznie w procent trafień."),
    _drill(drill_id="bball_midrange_turn", name="Rzut po obrocie w półdystansie", category="Półdystans", skills=["pivot", "zatrzymanie", "wykończenie"], goal="Zbudować stabilny rzut po obrocie i podbiciu pozycji.", execution=["Chwyć piłkę w słabszej pozycji w półdystansie.", "Wykonaj jeden pivot i wyprostuj podstawę.", "Wykonaj szybki rzut bez dodatkowego kozła.", "Zapisz trafienia po obrocie w lewo i prawo."], equipment=["Piłka do koszykówki", "Kosz"], location="Półdystansowa strefa", level=LEVEL_ADVANCED, duration="15 min", sets="4 serie", repetitions="5 rzutów na stronę", measurement="trafienia / próby", target_pct=None, common_mistakes=["Odbieranie osi pivotu", "Zbyt niski środek ciężkości", "Rzut z nierównych stóp"], easier_variant="Ćwicz pivot bez rzutu.", harder_variant="Dodaj obrońcę i presję ograniczenia czasu.", progression="Najpierw utrwal czysty pivot i równowagę, potem zwiększ tempo."),
    _drill(drill_id="bball_catch_shoot_left_right", name="Catch and shoot naprzemienny", category="Catch and shoot", skills=["szybki odbiór", "końcowe ustawienie", "skuteczność"], goal="Oddać rzut po naprzemiennym podaniu z obu stron.", execution=["Ustaw dwa pachołki przy skrzydłach.", "Startuj bez piłki i odbieraj naprzemiennie lewe i prawe podanie.", "Oddaj rzut natychmiast po znalezieniu równowagi.", "Powtórz serię bez zbędnych kroków."], equipment=["Piłka do koszykówki", "Kosz", "Pachołki", "Partner"], location="Boisko koszykarskie", level=LEVEL_INTERMEDIATE, duration="15 min", sets="4 serie", repetitions="5 rzutów na stronę", measurement="trafienia / próby", target_pct=None, common_mistakes=["Niegotowe stopy podczas odbioru", "Zbyt późne podniesienie piłki", "Brak rytmu przy zmianie strony"], easier_variant="Wykonaj spokojny odbiór ze stacją partnera.", harder_variant="Wprowadź ruch ścinania i skrócony czas.", progression="Porównuj wynik z obu stron i dodaj presję tylko po utrwalonym rytmie."),
    _drill(drill_id="bball_catch_shoot_closeout", name="Catch and shoot po closeoucie", category="Catch and shoot", skills=["deklaracja przestrzeni", "rzut po ruchu", "osłona"], goal="Oddać rzut po szybkim wyjściu obrońcy i closeoucie.", execution=["Partner lub partner z obrońcą wykonuje closeout.", "Przesuń stopy i równaj się do kosza.", "Oddaj rzut po szybkim odbiorze.", "Powtórz po zmianie strony."], equipment=["Piłka do koszykówki", "Kosz", "Partner"], location="Boisko koszykarskie", level=LEVEL_ADVANCED, duration="18 min", sets="4 serie", repetitions="5 rzutów na stronę", measurement="trafienia / próby", target_pct=None, common_mistakes=["Dłuższe patrzenie na obrońcę", "Zachwianie po closeoucie", "Rzut z wysokich stóp"], easier_variant="Obrońca wykonuje pasywne zbliżenie.", harder_variant="Dodaj fake i dribble bez spowalniania rzutów.", progression="Najpierw zachowaj równowagę, potem skracaj czas odpowiedzi."),
    _drill(drill_id="bball_ball_handler_oneball", name="Prowadzenie jednej piłki bez patrzenia", category="Ball handling", skills=["contactless dribble", "głowa", "kontrola"], goal="Utrzymać prowadzenie i orientację bez patrzenia na piłkę.", execution=["Wyznacz prostą trasę 10 metrów.", "Prowadź piłkę nisko i podnoś głowę.", "Zmieniaj kierunek na sygnał partnera lub znacznika.", "Powtarzaj w obie strony."], equipment=["Piłka do koszykówki", "Pachołki"], location="Hala lub boisko", level=LEVEL_BEGINNER, duration="10 min", sets="5 serii", repetitions="10 m w jedną stronę", measurement="czysty dystans + utraty kontroli", target_pct=None, common_mistakes=["Patrzenie na piłkę", "Wysokie odbicia", "Brak reakcji na znaczniki"], easier_variant="Użyj niskiego tempa i jednego kierunku.", harder_variant="Dodaj sygnały głosowe i zmiany kierunku co 2-3 kroki.", progression="Wydłużaj dystans dopiero po pełnej kontroli i braku utraty piłki."),
    _drill(drill_id="bball_betweenlegs_alternating", name="Between the legs naprzemienne", category="Ball handling", skills=["between legs", "koordynacja", "niskie prowadzenie"], goal="Wyrównać kontrolę obu rąk w przerzucie między nogami.", execution=["Stań z szeroką, niską bazą.", "Przerzuć piłkę z prawej do lewej ręki naprzemiennie.", "Nie podnoś piłki wyżej niż górna część łydki.", "Wykonaj serię w miejscu i po spacerze."], equipment=["Piłka do koszykówki"], location="Hala lub boisko", level=LEVEL_BEGINNER, duration="10 min", sets="4 serie", repetitions="15 przerzutów", measurement="poprawne przerzuty / próby", target_pct=None, common_mistakes=["Ruch wokół nóg zamiast przez środek", "Pionowe odbicie", "Szeroki rozstaw bez kontroli"], easier_variant="Ćwicz wolno, zatrzymując piłkę przed każdym przerzutem.", harder_variant="Dodaj marsz i szybki crossover po serii.", progression="Najpierw 30 czystych powtórzeń, potem stopniowo zwiększaj tempo."),
    _drill(drill_id="bball_betweenlegs_walk", name="Between the legs w marszu i biegu", category="Ball handling", skills=["ruch z piłką", "zmiana kierunku", "koordynacja"], goal="Zachować kontrolę przerzutu podczas przemieszczania.", execution=["Startuj marszem z niską piłką.", "Przerzuć piłkę przy każdym kroku naprzemiennie.", "Po 10 krokach przyspiesz o 1 krok tempa.", "Zawróć i powtórz."], equipment=["Piłka do koszykówki"], location="Boisko koszykarskie", level=LEVEL_INTERMEDIATE, duration="12 min", sets="4 serie", repetitions="20 m", measurement="czysty dystans + błędy", target_pct=None, common_mistakes=["Opóźnienie przerzutu", "Za szybkie tempo stóp", "Patrzenie na piłkę"], easier_variant="Marsz bez przyspieszania.", harder_variant="Dodaj slalom i zmianę kierunku co 5 m.", progression="Zwiększaj tempo dopiero po braku utrat piłki przez cały dystans."),
    _drill(drill_id="bball_behindback_stationary", name="Behind the back w miejscu", category="Ball handling", skills=["behind the back", "ochrona piłki", "nadgarstek"], goal="Utrwalić niskie prowadzenie za plecami.", execution=["Ustaw niską pozycję i prowadź piłkę z jednej strony.", "Przenieś piłkę za plecami nisko i płynnie.", "Złap piłkę po przeciwnej stronie bez skrętu tułowia.", "Powtarzaj naprzemiennie."], equipment=["Piłka do koszykówki"], location="Hala lub boisko", level=LEVEL_BEGINNER, duration="10 min", sets="4 serie", repetitions="15 przerzutów", measurement="poprawne przerzuty / próby", target_pct=None, common_mistakes=["Wysoka piłka", "Zbyt duży obrót bioder", "Odbicie za daleko od ciała"], easier_variant="Wolne tempo i krótkie przerwy.", harder_variant="Przejdź do marszu i zmian kierunku.", progression="Opanuj 30 czystych przerzutów, potem zwiększ tempo."),
    _drill(drill_id="bball_behindback_fullcourt", name="Behind the back po całym boisku", category="Ball handling", skills=["behind the back", "życie pod presją", "kontrola"], goal="Kontrolować przerzuty za plecami podczas biegu.", execution=["Ustaw trasę po prostej i slalomie.", "Prowadź piłkę z równym rytmem i wykonaj behind the back przy każdym znaczniku.", "Nie podnoś ciała i nie patrz na piłkę.", "Powtórz obie strony."], equipment=["Piłka do koszykówki", "Pachołki"], location="Boisko koszykarskie", level=LEVEL_ADVANCED, duration="14 min", sets="4 serie", repetitions="20-25 m", measurement="czas + utraty kontroli", target_pct=None, common_mistakes=["Zbyt szybkie przeniesienie przy utracie kontroli", "Piłka odbija się z boku", "Prostsowanie stóp"], easier_variant="Przejazd bez pachołków i z marszem.", harder_variant="Dodaj pasywnego obrońcę i zmianę kierunku.", progression="Porównuj czas przy pełnej kontroli, nie kosztem jakości."),
    _drill(drill_id="bball_combo_one_hand", name="Seria combo: crossover - between - behind", category="Zmiany kierunku i tempa", skills=["ciągłe zmiany", "koordynacja", "decyzja"], goal="Połączyć trzy podstawowe przerzuty w płynny ciąg.", execution=["Wykonaj 5 crossoverów w miejscu.", "Przejdź do 5 przerzutów między nogami.", "Zakończ 5 przerzutami za plecami.", "Powtórz od początku bez patrzenia na piłkę."], equipment=["Piłka do koszykówki"], location="Hala lub boisko", level=LEVEL_INTERMEDIATE, duration="12 min", sets="4 serie", repetitions="15 przerzutów", measurement="czas + liczba utraconych piłek", target_pct=None, common_mistakes=["Zmiana tempa bez kontroli", "Pionowe kozły", "Brak płynności między ruchami"], easier_variant="Wykonaj wolno i po 3 powtórzenia każdej kombinacji.", harder_variant="Dodaj marsz, slalom i obrońcę bez dotyku.", progression="Najpierw utrzymuj pełną kontrolę 3 cykle z rzędu, potem skracaj czas."),
    _drill(drill_id="bball_attack_closeout", name="Atakowanie closeoutu po catch", category="Atakowanie obrońcy i pierwszy krok", skills=["first step", "rim pressure", "decyzja"], goal="Po odbiorze piłki wybrać atak albo rzut zależnie od obrońcy.", execution=["Obrońca domknie się do pierwszej pozycji.", "Przy odbiorze wykonaj dribble bez patrzenia na obrońcę.", "Jeśli obrońca jest wysoko, atakuj pierwszym krokiem.", "Jeśli jest blisko, zatrzymaj i wykonaj rzut."], equipment=["Piłka do koszykówki", "Kosz", "Partner"], location="Obszar skrzydła i półdystans", level=LEVEL_ADVANCED, duration="15 min", sets="5 serii", repetitions="4 powtórzenia", measurement="trafna decyzja + trafienia / próby", target_pct=None, common_mistakes=["Automatyczny rzut lub atak", "Patrzenie tylko na piłkę", "Brak przewagi pierwszego kroku"], easier_variant="Obrońca trzyma stałą pozycję.", harder_variant="Obrońca zmienia closeout i fake.", progression="Po pełnym rozpoznaniu decyzyjnym przejdź do live 1v1."),
    _drill(drill_id="bball_firststep_cones", name="Pierwszy krok slalomem", category="Atakowanie obrońcy i pierwszy krok", skills=["pierwszy krok", "hamowanie", "zmiana kierunku"], goal="Wyćwiczyć gwałtowny pierwszy krok i kontrolę po zmianie kierunku.", execution=["Ustaw pachołki po przekątnej.", "Startuj z piłką i przy każdym znaczniku wykonaj mocny pierwszy krok.", "Zmieniaj kierunek bez utraty równowagi.", "Zakończ prostą końcówką pod koszem."], equipment=["Piłka do koszykówki", "Pachołki", "Kosz"], location="Boisko koszykarskie", level=LEVEL_INTERMEDIATE, duration="14 min", sets="4 serie", repetitions="1 przebieg", measurement="czas przebiegu + błędy kierunku", target_pct=None, common_mistakes=["Pierwszy krok za mało gwałtowny", "Krzyżowanie stóp", "Za szybkie podnoszenie tułowia"], easier_variant="Ćwicz słabym tempem bez finalnego rzut.", harder_variant="Dodaj pasywnego obrońcę i reakcję na sygnał.", progression="Porównuj czas dopiero po zachowaniu czystej techniki."),
    _drill(drill_id="bball_live_oneonone", name="1v1 z limitowanym obszarem", category="Atakowanie obrońcy i pierwszy krok", skills=["reading defense", "first step", "finishing"], goal="Stworzyć skuteczne wejście i końcówkę w ograniczonej strefie.", execution=["Wybierz obszar półdystansowy i kosz.", "Obrońca startuje przed zawodnikiem.", "Rozegraj atak bez przekraczania strefy.", "Po zakończeniu zmień strony i role."], equipment=["Piłka do koszykówki", "Kosz", "Partner"], location="Półkula ataku", level=LEVEL_ADVANCED, duration="20 min", sets="6 serii", repetitions="2-3 akcje", measurement="trafienia / próby i trafne decyzje", target_pct=None, common_mistakes=["Brak zmiany rytmu", "Atak głową w obrońcę", "Opuszczenie ochrony piłki"], easier_variant="Obrońca pasywny i bez ograniczenia strefy.", harder_variant="Dodaj obrońcę stopującego i limit czasu.", progression="Zwiększaj presję dopiero po zorganizowanym wykończeniu i decyzji."),
    _drill(drill_id="bball_layup_right", name="Layup prawą ręką z pełnego rytmu", category="Layupy prawą i lewą ręką", skills=["ręka prawa", "krok", "tablica"], goal="Wykonać stabilny layup prawą ręką z prawej strony kosza.", execution=["Startuj z kozła z prawej strony i ustaw ostatnie kroki.", "Wybierz rękę oddaloną od obrońcy.", "Wypchni palcami do kwadratu tablicy.", "Powtórz bez biegu po nadmiernym wykończeniu."], equipment=["Piłka do koszykówki", "Kosz"], location="Boisko koszykarskie", level=LEVEL_BEGINNER, duration="10 min", sets="4 serie", repetitions="5 layupów", measurement="trafienia / próby", target_pct=None, common_mistakes=["Odbicie tej samej ręki co stopa", "Za wysoka piłka", "Rzut z dużym poślizgiem"], easier_variant="Ćwicz krok po spacerze.", harder_variant="Dodaj kozioł z pełnego biegu i bliższy obrońcę.", progression="Powtórz serię po utrzymaniu rytmu i trafności; nie zwiększaj dystansu przy niestabilnym kroku."),
    _drill(drill_id="bball_layup_left", name="Layup lewą ręką z pełnego rytmu", category="Layupy prawą i lewą ręką", skills=["ręka lewa", "krok", "tablica"], goal="Wykonać stabilny layup lewą ręką z lewej strony kosza.", execution=["Startuj z kozła z lewej strony.", "Zachowaj ostatnie kroki i równowagę.", "Wykonaj layup palcami lewej ręki do tablicy.", "Powtórz po zatrzymaniu i wyprostowaniu."], equipment=["Piłka do koszykówki", "Kosz"], location="Boisko koszykarskie", level=LEVEL_BEGINNER, duration="10 min", sets="4 serie", repetitions="5 layupów", measurement="trafienia / próby", target_pct=None, common_mistakes=["Niekoordynowane nogi i ręka", "Zbyt szybkie tempo", "Brak ochrony piłki"], easier_variant="Startuj z miejsca i przechodź do pełnego kroku.", harder_variant="Dodaj jeden obrońcę i zmianę kierunku.", progression="Porównuj prawą i lewą stronę po co najmniej 20 próbach."),
    _drill(drill_id="bball_reverse_layup", name="Reverse layup pod koszem", category="Wykończenia spod kosza", skills=["reverse", "ochrona piłki", "tablica"], goal="Wykończyć po drugiej stronie kosza bez utraty kontroli.", execution=["Wejdź pod kosz z jednej strony.", "Zmień kierunek ruchu pod obręcz.", "Wypuść piłkę drugą stroną tablicy.", "Powtórz po obu stronach."], equipment=["Piłka do koszykówki", "Kosz"], location="Obszar pod koszem", level=LEVEL_INTERMEDIATE, duration="12 min", sets="4 serie", repetitions="5 powtórzeń na stronę", measurement="trafienia / próby", target_pct=None, common_mistakes=["Zbyt duży obrót piłki", "Opóźniony chwyt", "Brak ochrony przed obrońcą"], easier_variant="Wolny spacer i kontrola pierwszego kroku.", harder_variant="Dodaj pełne wejście z kozłem i pasywnego obrońcę.", progression="Po 10 czystych powtórzeń z każdej strony zwiększ tempo."),
    _drill(drill_id="bball_reverse_contact", name="Reverse layup po kontakcie", category="Wykończenia kontaktowe", skills=["balance", "protect ball", "reverse finish"], goal="Zachować kontrolę i wykończenie przy lekkim kontakcie.", execution=["Wejdź pod kosz z partnerem prowadzącym pasywny kontakt.", "Zmień oś ciała i ochronę piłki.", "Wykończ reverse lub floater, bez szarżowania.", "Powtórz z obu stron."], equipment=["Piłka do koszykówki", "Kosz", "Partner"], location="Obszar pod koszem", level=LEVEL_ADVANCED, duration="14 min", sets="4 serie", repetitions="5 powtórzeń", measurement="trafienia / próby i utrata piłki", target_pct=None, common_mistakes=["Kontakt zamiast kontrolowanej równowagi", "Trzymanie piłki zbyt daleko", "Brak tablicy"], easier_variant="Bez partnera i tylko pod własną oś.", harder_variant="Dodaj lekką presję obrońcy i ograniczenie kroku.", progression="Najpierw zachowaj bezpieczeństwo i kontrolę, potem zwiększ kontakt."),
    _drill(drill_id="bball_two_hand_finish", name="Wykończenie oburącz po odbiciu", category="Wykończenia spod kosza", skills=["odbiór", "wykończenie", "równowaga"], goal="Pobrać piłkę i wykończyć oburącz bez dodatkowego kozła.", execution=["Stań pod koszem i odbieraj piłkę z partnera.", "Wykonaj prosty krok i utrzymuj piłkę wysoko przy klatce.", "Zakończ oburącz przy koszu bez szarżowania.", "Powtórz po odbiorze z obu boków."], equipment=["Piłka do koszykówki", "Kosz", "Partner"], location="Obszar pod koszem", level=LEVEL_BEGINNER, duration="10 min", sets="3 serie", repetitions="8 wykończeń", measurement="trafienia / próby", target_pct=None, common_mistakes=["Za wcześnie podnoszenie piłki", "Odbiór bez stabilnego kroku", "Szarpnięcie ruchu"], easier_variant="Wykonaj bez odbicia z partnera.", harder_variant="Dodaj krótki kozioł i lekką zmianę kierunku.", progression="Stopniowo zwiększaj tempo odbioru i wykończenia."),
    _drill(drill_id="bball_contact_layup", name="Layup z kontaktem i ochroną piłki", category="Wykończenia kontaktowe", skills=["contact balance", "piłka", "wykończenie"], goal="Wykończać mimo lekkiego kontaktu i ochronić piłkę.", execution=["Partner lekko stara się przesunąć ciało podczas wejścia.", "Zachowaj piłkę przy biodrze i oddaloną od obrońcy.", "Wykonaj layup lub floater z pełną równowagą.", "Powtórz z obu stron."], equipment=["Piłka do koszykówki", "Kosz", "Partner"], location="Obszar pod koszem", level=LEVEL_ADVANCED, duration="15 min", sets="4 serie", repetitions="5 wejść", measurement="trafienia / próby i utraty piłki", target_pct=None, common_mistakes=["Odrywanie się od równowagi", "Za mocny kontakt", "Zbyt duża praca ramion"], easier_variant="Kontakt zastąp pasywną pozycją obrońcy.", harder_variant="Dodaj rzeczywisty, ale kontrolowany obrońcę i limit czasu.", progression="Zachowaj kontrolowany poziom kontaktu i oceniaj technikę przed ilością."),
    _drill(drill_id="bball_chest_pass_wall", name="Chest pass o ścianę z szybkim odbiorem", category="Podania i podejmowanie decyzji", skills=["podanie", "ręce", "timing"], goal="Poprawić tempo i dokładność prostego podania.", execution=["Stań 3-5 m od ściany.", "Wykonaj chest pass do celu i złap piłkę.", "Podawaj serią bez zmiany ustawienia stóp.", "Po każdej serii zmień cel i dystans."], equipment=["Piłka do koszykówki", "Oznaczenie na ścianie"], location="Ściana lub boisko", level=LEVEL_BEGINNER, duration="8 min", sets="4 serie", repetitions="12 podań", measurement="trafne podania / próby", target_pct=None, common_mistakes=["Wysokie lub niskie trafienie ściany", "Unieruchomione stopy", "Brak follow-through"], easier_variant="Zmniejsz dystans.", harder_variant="Dodaj szybki kozioł i zmień stację przed podaniem.", progression="Wydłużaj dystans dopiero po 20 trafnych podaniach z rzędu."),
    _drill(drill_id="bball_bounce_read", name="Bounce pass z odczytem dwóch celów", category="Podania i podejmowanie decyzji", skills=["bounce pass", "decyzja", "precyzja"], goal="Wybrać właściwy odbiorcę i podać przez uderzenie o podłogę.", execution=["Ustaw dwa znaczniki po obu stronach.", "Partner daje jeden sygnał przed każdym podaniem.", "Wyślij bounce pass do właściwego celu.", "Zapisz trafne podania i błędne decyzje osobno."], equipment=["Piłka do koszykówki", "Partner", "2 znaczniki"], location="Boisko koszykarskie", level=LEVEL_INTERMEDIATE, duration="12 min", sets="4 serie", repetitions="8 podań", measurement="trafne podania / próby i trafna decyzja", target_pct=None, common_mistakes=["Podanie po niewłaściwym kierunku", "Odbicie zbyt daleko od partnera", "Brak szybkiego podniesienia głowy"], easier_variant="Partner nie zmienia sygnału.", harder_variant="Dodaj obrońcę i skróć czas do 2 sekund.", progression="Najpierw zachowaj trafność decyzji, potem skracaj czas."),
    _drill(drill_id="bball_skip_pass", name="Skip pass na skrzydło", category="Podania i podejmowanie decyzji", skills=["long pass", "widok boiska", "timing"], goal="Podać piłkę przez całą szerokość boiska do wolnego skrzydła.", execution=["Partner startuje po jednej stronie i reaguje na sygnał.", "Wykonaj skip pass płasko i nie za wysoko.", "Przesuń stopy i patrz na drugą stronę.", "Zmień kierunek i powtórz."], equipment=["Piłka do koszykówki", "Partner", "Znaczniki"], location="Boisko koszykarskie", level=LEVEL_ADVANCED, duration="12 min", sets="4 serie", repetitions="6 podań na stronę", measurement="trafne podania / próby", target_pct=None, common_mistakes=["Zbyt wysoko ponad partnerem", "Brak rotacji bioder", "Patrzenie dopiero po podaniu"], easier_variant="Zacznij z krótkiego połowicznego dystansu.", harder_variant="Dodaj ograniczony czas i pasywnego obrońcę.", progression="Wydłużaj dystans dopiero po stabilnej precyzji i równowadze."),
    _drill(drill_id="bball_decision_three", name="Trzy opcje po zatrzymaniu", category="Podania i podejmowanie decyzji", skills=["rzut", "podanie", "atak"], goal="Rozpoznać jedną z trzech opcji po zatrzymaniu i kozle.", execution=["Po kozle zatrzymaj się i obejrzyj trzech partnerów.", "Wybierz rzut, podanie albo pierwszy krok po sygnale obrońcy.", "Nie wykonuj dwóch decyzji jednocześnie.", "Zapisz trafność decyzji i wykonania osobno."], equipment=["Piłka do koszykówki", "Partnerzy", "Znaczniki"], location="Strefa ataku", level=LEVEL_ADVANCED, duration="18 min", sets="5 serii", repetitions="4 powtórzenia", measurement="trafne decyzje / próby i wykonania", target_pct=None, common_mistakes=["Niejasny sygnał obrońcy", "Opóźniona decyzja", "Zła równowaga"], easier_variant="Przeprowadź ćwiczenie z jednym partnerem i stałą opcją.", harder_variant="Dodaj live obrońcę i skrócenie czasu.", progression="Najpierw oceniaj decyzję i technikę, potem czas reakcji."),
    _drill(drill_id="bball_jump_stop_outlet", name="Jump stop i podanie outlet", category="Footwork", skills=["jump stop", "pivot", "podanie"], goal="Zatrzymać bieg i szybko podać piłkę do outletu.", execution=["Startuj biegiem z kozłem.", "Wykonaj jump stop bez dodatkowego kroku.", "Wybierz stopę osi i pivot.", "Oddaj szybkie podanie przed zmianą kierunku."], equipment=["Piłka do koszykówki", "Partner"], location="Boisko koszykarskie", level=LEVEL_INTERMEDIATE, duration="12 min", sets="4 serie", repetitions="6 powtórzeń", measurement="czyste powtórzenia / próby", target_pct=None, common_mistakes=["Jednoczesne odbicie i zatrzymanie", "Zmiana osi pivotu", "Za późne podniesienie głowy"], easier_variant="Ćwicz jump stop bez podania.", harder_variant="Dodaj obrońcę i reakcję na jego pozycję.", progression="Zachowaj czysty krok i równowagę przez 20 powtórzeń, potem zwiększ tempo."),
    _drill(drill_id="bball_pivot_frontback", name="Pivot przód - tył po dwóch stronach", category="Footwork", skills=["pivot", "balance", "protect ball"], goal="Zmieniać kierunek bez dribblingu i utraty osi.", execution=["Stań z piłką w triple threat.", "Wybierz stopę osi i wykonaj pivot do przodu.", "Wróć na płaskie stopy i wykonaj pivot do tyłu.", "Powtórz z drugą stopą osi."], equipment=["Piłka do koszykówki"], location="Hala lub boisko", level=LEVEL_BEGINNER, duration="10 min", sets="4 serie", repetitions="8 powtórzeń", measurement="czyste powtórzenia / próby", target_pct=None, common_mistakes=["Unoszenie stopy osi", "Zbyt duże ruchy bioder", "Utrata podstawy"], easier_variant="Wolne tempo i bez piłki.", harder_variant="Dodaj reakcję na sygnał i podanie po pivot.", progression="Najpierw utrzymuj stopę osi przez pełny cykl, potem zwiększaj tempo."),
    _drill(drill_id="bball_defense_stance", name="Pozycja obronna i ślizgi w linii", category="Obrona", skills=["stance", "lateral speed", "balance"], goal="Utrzymać niski, stabilny ślizg obronny.", execution=["Stań z szeroką podstawą i lekko ugiętymi kolanami.", "Przesuń się w bok bez krzyżowania stóp.", "Dotknij znacznika i wróć bez zatrzymania.", "Powtórz obie strony."], equipment=["Pachołki"], location="Boisko koszykarskie", level=LEVEL_BEGINNER, duration="8 min", sets="5 serii", repetitions="6 przesunięć", measurement="czyste powtórzenia / próby i czas", target_pct=None, common_mistakes=["Krzyżowanie stóp", "Podnoszenie środka ciężkości", "Za szerokie kroki"], easier_variant="Wolne tempo i krótszy dystans.", harder_variant="Dodaj sygnał zmiany kierunku i sprint.", progression="Porównuj stabilność i czas dopiero po zachowaniu pełnej pozycji."),
    _drill(drill_id="bball_defense_slide_reaction", name="Defensive slides z sygnałem", category="Obrona", skills=["reakcja", "ślizg", "zmiana kierunku"], goal="Reagować na sygnał i szybko zmieniać kierunek obronny.", execution=["Partner pokazuje strzałkę lub gest.", "Wykonaj defensive slide w wskazaną stronę.", "Zatrzymaj się z równowagą i przygotuj do kolejnego sygnału.", "Powtórz serię z losowymi kierunkami."], equipment=["Pachołki", "Partner"], location="Boisko koszykarskie", level=LEVEL_INTERMEDIATE, duration="12 min", sets="5 serii", repetitions="8 reakcji", measurement="czystość reakcji + błędy", target_pct=None, common_mistakes=["Odpalenie w złą stronę", "Krzyżowanie stóp", "Opóźniona reakcja"], easier_variant="Stałe kierunki i wolne sygnały.", harder_variant="Losowe sygnały i krótszy czas reakcji.", progression="Nie skracaj czasu kosztem techniki i pozycji."),
    _drill(drill_id="bball_defense_closeout_drive", name="Closeout i zabranie drogi do kosza", category="Obrona", skills=["closeout", "balance", "defensive decision"], goal="Zamykać rzut i nie dopuścić do prostego ataku.", execution=["Obrońca startuje w środku strefy.", "Po sygnale zawodnik przechodzi do bliskiego zbliżenia.", "Obrońca wykonuje closeout i utrzymuje aktywne ręce.", "Po fake atakuj z boku i reaguj ponownie."], equipment=["Pachołki", "Piłka do koszykówki"], location="Boisko koszykarskie", level=LEVEL_ADVANCED, duration="15 min", sets="4 serie", repetitions="6 powtórzeń", measurement="czyste powtórzenia / próby", target_pct=None, common_mistakes=["Przechodzenie na piłkę bez kontroli", "Zbyt długa pozycja", "Brak reakcji na fake"], easier_variant="Bez fake i ze stałą pozycją.", harder_variant="Dodaj fake, dribble i czas reakcji.", progression="Najpierw utrwal closeout i pozycję, potem dodaj wariant ataku."),
    _drill(drill_id="bball_defense_shell", name="Shell defense - zasłony i pomoc", category="Obrona", skills=["communication", "rotation", "team defense"], goal="Ćwiczyć podstawowe przesunięcia obronne i komunikację.", execution=["Ustaw cztery zawodników w podstawowej pozycji obronnej.", "Partnerzy przesuwają piłkę i wykonują prostą reakcję.", "Obrońcy doganiają pomoc i wracają do swoich stref.", "Powtarzaj bez intensywnego biegu."], equipment=["Piłka do koszykówki", "Pachołki", "3-4 partnerów"], location="Boisko koszykarskie", level=LEVEL_ADVANCED, duration="20 min", sets="5 serii", repetitions="3-4 minuty", measurement="poprawne obroty i komunikacja", target_pct=None, common_mistakes=["Brak komunikacji", "Za duży ruch bez piłki", "Niepowrót do strefy"], easier_variant="Ćwicz 2 osoby bez piłki i z instrukcją.", harder_variant="Dodaj szybkie podanie i prawdziwy atak.", progression="Porównuj liczbę poprawnych obrotów i powtarzaj wolniej przed zwiększeniem tempa."),
    _drill(drill_id="bball_agility_t_drill", name="T-drill z obrótką i hamowaniem", category="Szybkość i zwinność", skills=["zwinność", "hamowanie", "zmiana kierunku"], goal="Poprawić czas i technikę zmian kierunku w teście T.", execution=["Ustaw znaczniki w kształcie litery T.", "Dotykaj każdego znacznika i wracaj do środka.", "Przed zmianą kierunku wykonaj wyraźne hamowanie.", "Wykonaj próbę po pełnym odpoczynku."], equipment=["Pachołki", "Stoper"], location="Boisko koszykarskie", level=LEVEL_INTERMEDIATE, duration="10 min", sets="3-4 próby", repetitions="1 przebieg", measurement="czas przebiegu + błędy", target_pct=None, common_mistakes=["Brak hamowania", "Krzyżowanie stóp", "Utrata równowagi przed zmianą"], easier_variant="Wolny marsz i zmiana kierunku bez biegu.", harder_variant="Dodaj sprint i maksimum dwóch odbić.", progression="Porównuj czas z zachowaną techniką, nie przyspieszaj po kosztem jakości."),
    _drill(drill_id="bball_rebound_agility", name="Rebound reaction pod dwoma koszami", category="Szybkość i zwinność", skills=["reakcja", "wybieg", "zbiórka"], goal="Reagować na odbicie piłki i wykonać szybki reset.", execution=["Obróć się plecami do partnera przy średniej linii.", "Po sygnale wykonaj sprint pod kosz i dotknij znacznika.", "Złap odbitą piłkę i wróć do pozycji.", "Zmień stronę po każdej serii."], equipment=["Piłka do koszykówki", "Kosz", "Partner"], location="Boisko koszykarskie", level=LEVEL_INTERMEDIATE, duration="12 min", sets="4 serie", repetitions="6 reakcji", measurement="reakcje poprawne / próby + czas", target_pct=None, common_mistakes=["Odwrócenie po późnym sygnale", "Niepełna ochrona piłki", "Brak pełnego hamowania"], easier_variant="Stałe kierunki i wolna reakcja.", harder_variant="Losowe sygnały i szybki outlet po odbiorze.", progression="Dodaj presję dopiero po poprawnym i stabilnym odbiorze."),
    _drill(drill_id="bball_jump_range", name="Jump range - wyskok z miejsca i landing", category="Wyskok i przygotowanie atletyczne", skills=["wyskok", "lądowanie", "stabilność"], goal="Wykonać kontrolowane wyskoki i lądowania z pełną stabilnością.", execution=["Wykonaj przygotowanie z niskiej pozycji.", "Wyskoć pionowo i dotknij wyznaczonego miejsca.", "Wyląduj miękko z kolanami prowadzącymi ruch.", "Zrób pełną przerwę przed kolejnym wyskokiem."], equipment=["Miernik wyskoku lub taśma", "Stoper"], location="Hala z miękką podłoża", level=LEVEL_BEGINNER, duration="8 min", sets="3 serie", repetitions="5 wyskoków", measurement="wysokość wyskoku w cm + stabilność lądowania", target_pct=None, common_mistakes=["Utrata kontroli w lądowaniu", "Zbyt szybkie serie", "Obrót ciała zamiast pionowego wyskoku"], easier_variant="Wykonaj 3 ruchy bez miernika.", harder_variant="Dodaj jeden krok rozbiegu i kontrolę lądowania.", progression="Mierz co 2-4 tygodnie i unikaj codziennego maksymalnego wysiłku."),
    _drill(drill_id="bball_box_jump_soft", name="Box jump z miękkim lądowaniem", category="Wyskok i przygotowanie atletyczne", skills=["power", "landing", "koordynacja"], goal="Rozwinąć siłę eksplozywną i kontrolę lądowania.", execution=["Ustaw niski stabilny podwyższenie.", "Wyskocz obiema nogami na platformę.", "Wyląduj na całych stopach i zatrzymaj się.", "Zejdź bez skoku i powtórz."], equipment=["Niski stabilny box", "Piłka opcjonalnie"], location="Hala z matą i boxem", level=LEVEL_INTERMEDIATE, duration="10 min", sets="3 serie", repetitions="5 skoków", measurement="wysokość / próba i stabilność", target_pct=None, common_mistakes=["Za wysoka platforma", "Twarde lądowanie", "Przyspieszenie między powtórzeniami"], easier_variant="Zmniejsz wysokość boxa.", harder_variant="Dodaj krok rozbiegu i mierny czas.", progression="Zwiększaj wysokość dopiero po stabilnym lądowaniu i pełnym odpoczynku."),
    _drill(drill_id="bball_shuttle_reaction", name="Shuttle 5-10-5 z reakcją", category="Szybkość i zwinność", skills=["zwinność", "hamowanie", "reakcja"], goal="Sprawdzić zmianę kierunku i reakcję w krótkim shuttle.", execution=["Ustaw linię startową i trzy punkty.", "Na sygnał biegnij w stronę pierwszego punktu.", "Dotknij go, zawróć i pobież do drugiego.", "Zakończ w pełnym kontrolowanym hamowaniu."], equipment=["Znaczniki", "Stoper"], location="Boisko koszykarskie", level=LEVEL_INTERMEDIATE, duration="8 min", sets="4 próby", repetitions="1 przebieg", measurement="czas przebiegu + błędy techniczne", target_pct=None, common_mistakes=["Brak dotknięcia znacznika", "Utrata kontroli hamowania", "Za mocne skręcanie"], easier_variant="Marsz zamiast sprintu i stałe kierunki.", harder_variant="Losowe sygnały i partner blokujący kierunek.", progression="Wprowadź powtórki co 1-2 tygodnie, nie codziennie."),
    _drill(drill_id="bball_situational_outlet", name="Po zbiórce outlet i atak 2v1", category="Sytuacje meczowe", skills=["zbiórka", "podanie", "atak"], goal="Przejść od zbiórki do szybkiego ataku 2v1.", execution=["Zawodnik odbiera piłkę po rzucie partnera.", "Podaje outlet do partnera na skrzydle.", "Obaj atakują jednego obrońcę pod koszem.", "Zakończ rzutem lub podaniem."], equipment=["Piłka do koszykówki", "Kosz", "Partnerzy"], location="Boisko koszykarskie", level=LEVEL_ADVANCED, duration="18 min", sets="5 serii", repetitions="4 akcje", measurement="trafne akcje / próby i trafna decyzja", target_pct=None, common_mistakes=["Outlet bez ochrony piłki", "Atak bez sprawdzenia obrońcy", "Przedwczesna decyzja"], easier_variant="Ćwicz bez obrońcy i z powolnym outletem.", harder_variant="Dodaj jednego obrońcę i krótką presję.", progression="Najpierw ustal czystą technikę i decyzję, potem tempo."),
    _drill(drill_id="bball_situational_drivekick", name="Drive and kick po półdystansie", category="Sytuacje meczowe", skills=["atak", "podanie", "decyzja"], goal="Atakować obrońcę i oddać podanie do wolnego partnera.", execution=["Startuj z piłką przy łuku.", "Wykonaj mocny pierwszy krok do kosza.", "Zatrzymaj się na stopie i obserwuj obrońcę pomocnika.", "Oddaj rzut lub podanie do partnera."], equipment=["Piłka do koszykówki", "Kosz", "Partner"], location="Strefa ataku", level=LEVEL_ADVANCED, duration="18 min", sets="5 serii", repetitions="4 akcje", measurement="trafne decyzje / próby i trafienia / próby", target_pct=None, common_mistakes=["Oczy zamknięte na partnerze", "Nierówny pierwszy krok", "Podanie po utracie równowagi"], easier_variant="Obrońca pasywny i jeden partner.", harder_variant="Dodaj obrońcę pomocnika i limit 3 sekund.", progression="Ocena decyzji i wykonania razem; zwiększaj presję dopiero po stabilnych wynikach."),
    _drill(drill_id="bball_situational_sidepick", name="Mini-situacja po szybie (pick read)", category="Sytuacje meczowe", skills=["pick and roll", "screen reading", "podanie"], goal="Przećwiczyć podstawową decyzję po wyselekcjonowanej sytuacji.", execution=["Partner ustawia spokojny ekran bez kontaktu.", "Zawodnik z piłką najpierw czyta obrońców.", "Wybiera rzut, atak, podanie do partnera lub reset.", "Zmień stronę ekranu i powtórz."], equipment=["Piłka do koszykówki", "Kosz", "2 partnerów"], location="Boisko koszykarskie", level=LEVEL_ADVANCED, duration="20 min", sets="6 serii", repetitions="3 akcje", measurement="trafne decyzje / próby i trafienia / próby", target_pct=None, common_mistakes=["Dotknięcie ekranu ręką", "Za szybkie odbicie", "Brak komunikacji"], easier_variant="Obrońcy bez agresywnego kontaktu.", harder_variant="Dodaj podwójną zmianę obrońców i presję czasu.", progression="Najpierw poprawna decyzja i zabezpieczenie piłki, potem tempo."),
)

_BASKETBALL_DRILLS = tuple(_catalog_copy(drill) for drill in _BASKETBALL_DRILLS)


def list_basketball_drills(
    *,
    q: Optional[str] = None,
    category: Optional[str] = None,
    level: Optional[str] = None,
) -> list[dict]:
    """Return a filtered copy of the canonical basketball catalog."""
    q_norm = (q or "").strip().lower()
    category_norm = (category or "").strip().lower()
    level_norm = (level or "").strip().lower()

    result: list[dict] = []
    for drill in _BASKETBALL_DRILLS:
        searchable = " ".join([
            drill["name"],
            drill["category"],
            " ".join(drill["skills"]),
            drill["goal"],
        ]).lower()
        if q_norm and q_norm not in searchable:
            continue
        if category_norm and category_norm not in drill["category"].lower():
            continue
        if level_norm and level_norm != drill["level"]:
            continue
        result.append(_catalog_copy(drill))
    return result


def get_basketball_drill(drill_id: str) -> Optional[dict]:
    """Return the canonical drill by stable ID."""
    for drill in _BASKETBALL_DRILLS:
        if drill["id"] == drill_id:
            return _catalog_copy(drill)
    return None


def basketball_categories() -> list[str]:
    """Return categories in catalog order."""
    categories: list[str] = []
    for drill in _BASKETBALL_DRILLS:
        if drill["category"] not in categories:
            categories.append(drill["category"])
    return categories
