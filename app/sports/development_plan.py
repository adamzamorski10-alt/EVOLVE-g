"""Deterministic 4-8 week Basketball Development Plan & Weekly Adaptation engine.

Reads canonical user profile, analytics, games, drill history, availability,
team schedule, locations, goals, and recovery without inventing missing data.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, timedelta
from typing import Any, Optional
from zoneinfo import ZoneInfo

from sqlmodel import Session, select

_TZ_WARSAW = ZoneInfo("Europe/Warsaw")


def _today_warsaw() -> date:
    """Return the current date in Europe/Warsaw timezone (matches app/training/routes.py)."""
    return datetime.now(_TZ_WARSAW).date()

from app.models import (
    AssessmentDB,
    BasketballDevelopmentPlanDB,
    BasketballGameDB,
    DailyLogDB,
    DrillResultDB,
    GoalDB,
    SportAttemptDB,
    TrainingSessionDB,
    UserDB,
)
from app.recovery.routes import evaluate_recovery, recovery_for_date
from app.sports.basketball_analytics import build_basketball_analytics
from app.sports.drills import (
    LEVEL_ADVANCED,
    LEVEL_BEGINNER,
    LEVEL_INTERMEDIATE,
    get_basketball_drill,
    list_basketball_drills,
)

WEEKDAYS_PL = [
    "Poniedziałek",
    "Wtorek",
    "Środa",
    "Czwartek",
    "Piątek",
    "Sobota",
    "Niedziela",
]

_SKILL_META: dict[str, dict[str, Any]] = {
    "free_throw": {
        "label": "Rzuty wolne",
        "description": "Powtarzalna rutyna, mechanika i skuteczność z linii rzutów wolnych również na zmęczeniu.",
        "categories": ("Rzuty wolne",),
        "metrics": "Skuteczność % (trafienia / próby), serie bez pudła.",
        "default_goal": "Ustabilizować rutynę rzutu wolnego i skuteczność na zmęczeniu.",
        "evaluation": "Procent trafień z linii rzutów wolnych (cel >= 75-80% w seriach po 20 prób).",
    },
    "three_point": {
        "label": "Catch & Shoot i rzut za trzy",
        "description": "Rzut po podaniu, przygotowanie stóp przed chwytem i powtarzalność rzutu za 3 punkty.",
        "categories": ("Rzuty za 3 punkty", "Catch and shoot", "Mechanika i powtarzalność rzutu"),
        "metrics": "Skuteczność % (trafienia / próby), transfer trening vs mecz.",
        "default_goal": "Podnieść powtarzalność i skuteczność rzutu za 3 punkty po podaniu i w ruchu.",
        "evaluation": "Skuteczność % w drillach rzutowych za 3 pkt (cel wg drilla) oraz transfer na próby meczowe.",
    },
    "midrange": {
        "label": "Rzut z półdystansu",
        "description": "Rzut z półdystansu z wyskoku, z łokcia, po zejściu bez piłki i z wyjścia z zasłon.",
        "categories": ("Półdystans",),
        "metrics": "Skuteczność % z półdystansu (trafienia / próby), balans lewa/prawa strona.",
        "default_goal": "Zwiększyć skuteczność i pewność rzutów z półdystansu z obu stron boiska.",
        "evaluation": "Skuteczność rzutów z półdystansu w seriach kontrolnych oraz w meczach.",
    },
    "pullup": {
        "label": "Rzut po koźle",
        "description": "Zatrzymanie na 1–2 tempa, separacja po koźle, floater i rzut po wyprowadzeniu piłki.",
        "categories": ("Rzuty po koźle",),
        "metrics": "Skuteczność % po koźle (trafienia / próby), stabilność zatrzymania.",
        "default_goal": "Zbudować szybkie zatrzymanie i pewny rzut po koźle przeciwko cofającej się obronie.",
        "evaluation": "Skuteczność rzutów po koźle w obu kierunkach przy zachowaniu równowagi.",
    },
    "finishing": {
        "label": "Finishing — wykończenie spod kosza",
        "description": "Dwutakty prawą i lewą ręką, wykończenia w kontakcie, eurostep i ochrona piłki przy obręczy.",
        "categories": ("Wykończenia spod kosza", "Wykończenia kontaktowe", "Layupy prawą i lewą ręką"),
        "metrics": "Skuteczność % wykończeń obiema rękami, jakość kontroli w kontakcie.",
        "default_goal": "Poprawić wykończenia lewą i prawą ręką oraz kontrolę piłki przy kontakcie.",
        "evaluation": "Skuteczność wykończeń obiema rękami oraz ograniczenie strat przy wejściach pod kosz.",
    },
    "ball_handling": {
        "label": "Ball handling — kontrola piłki",
        "description": "Prowadzenie piłki obiema rękami, zmiany tempa, zmiany kierunku i pierwszy krok w ataku.",
        "categories": ("Ball handling", "Zmiany kierunku i tempa", "Atakowanie obrońcy i pierwszy krok"),
        "metrics": "Czas wykonania (s), liczba błędów kontroli na serię.",
        "default_goal": "Zwiększyć pewność prowadzenia piłki słabszą ręką i szybkość zmian kierunku.",
        "evaluation": "Czas wykonania drillów kozłowania przy <= 1-2 błędach kontroli na serię.",
    },
    "passing_playmaking": {
        "label": "Passing & Playmaking — podania i kreowanie gry",
        "description": "Precyzja i timing podań po kozle, outlet pass, drive-and-kick oraz kreowanie przewag.",
        "categories": ("Podania i podejmowanie decyzji",),
        "metrics": "Celność podań %, asysty i straty w meczach (AST/TO).",
        "default_goal": "Poprawić dokładność podań i kreowanie czystych pozycji dla partnerów.",
        "evaluation": "Procent celnych podań w drillach oraz stosunek asyst do strat w meczach.",
    },
    "defense": {
        "label": "Obrona indywidualna",
        "description": "Praca na nogach, pozycja obronna, poślizgi boczne, closeouty i obrona 1 na 1.",
        "categories": ("Obrona", "Footwork"),
        "metrics": "Czas reakcji/pracy (s), czyste zatrzymania, przechwyty i faule w meczach.",
        "default_goal": "Poprawić pracę stóp w closeoutach, poślizgach obronnych i zatrzymaniach.",
        "evaluation": "Liczba czystych reakcji/powtórzeń oraz czas pracy obronnej bez utraty balansu.",
    },
    "athleticism": {
        "label": "Atletyka — szybkość, dynamika, wyskok i zmiana kierunku",
        "description": "Przyspieszenie, zwinność boiskowa, wyskok dosiężny oraz bezpieczna mechanika lądowania.",
        "categories": ("Szybkość i zwinność", "Wyskok i przygotowanie atletyczne"),
        "metrics": "Czas testów szybkości/zwinności (s), wyskok dosiężny (cm), zasięg.",
        "default_goal": "Rozwijać zwinność na boisku i bezpieczną dynamikę wyskoku bez przeciążania.",
        "evaluation": "Czas testów zwinności (lane agility) oraz powtarzalna jakość lądowania i wyskoku.",
    },
    "decision_pressure": {
        "label": "Decyzyjność i gra pod presją",
        "description": "Czytanie obrony na żywo, decyzje w sytuacjach meczowych i utrzymanie jakości pod presją czasu.",
        "categories": ("Sytuacje meczowe",),
        "metrics": "Trafność decyzji %, skuteczność pod presją vs na treningu, straty pod presją.",
        "default_goal": "Poprawić szybkość i trafność decyzji w sytuacjach meczowych oraz pod presją obrońcy.",
        "evaluation": "Skuteczność i liczba błędów w drillach sytuacyjnych oraz redukcja strat w meczach.",
    },
}

_LEGACY_SKILL_ALIASES: dict[str, str] = {
    "midrange_pullup": "midrange",
    "passing_decisions": "passing_playmaking",
    "defense_footwork": "defense",
}


def _normalize_skill_key(raw: Any) -> Optional[str]:
    if not isinstance(raw, str):
        return None
    key = raw.strip()
    if key in _SKILL_META:
        return key
    return _LEGACY_SKILL_ALIASES.get(key)


_POSITION_WEIGHTS: dict[str, dict[str, float]] = {
    "PG": {"ball_handling": 1.25, "passing_playmaking": 1.25, "decision_pressure": 1.2, "three_point": 1.1, "pullup": 1.1, "midrange": 1.0, "defense": 1.05, "free_throw": 1.0, "finishing": 1.0, "athleticism": 0.95},
    "SG": {"three_point": 1.25, "pullup": 1.15, "midrange": 1.15, "ball_handling": 1.1, "finishing": 1.05, "defense": 1.05, "free_throw": 1.05, "passing_playmaking": 0.95, "decision_pressure": 1.05, "athleticism": 0.95},
    "SF": {"three_point": 1.15, "finishing": 1.2, "defense": 1.15, "midrange": 1.05, "pullup": 1.0, "ball_handling": 1.0, "athleticism": 1.05, "passing_playmaking": 0.95, "decision_pressure": 1.0, "free_throw": 1.0},
    "PF": {"finishing": 1.25, "defense": 1.2, "athleticism": 1.15, "midrange": 1.05, "pullup": 0.95, "free_throw": 1.05, "three_point": 0.95, "passing_playmaking": 0.9, "decision_pressure": 0.95, "ball_handling": 0.85},
    "C": {"finishing": 1.3, "defense": 1.2, "athleticism": 1.15, "free_throw": 1.1, "passing_playmaking": 0.95, "midrange": 0.95, "pullup": 0.85, "decision_pressure": 0.95, "ball_handling": 0.75, "three_point": 0.75},
}


def _normalize_weekday_pl(raw: Any) -> Optional[str]:
    if not isinstance(raw, str):
        return None
    token = raw.strip().casefold()
    mapping = {
        "poniedziałek": "Poniedziałek", "poniedzialek": "Poniedziałek", "mon": "Poniedziałek", "monday": "Poniedziałek",
        "wtorek": "Wtorek", "tue": "Wtorek", "tuesday": "Wtorek",
        "środa": "Środa", "sroda": "Środa", "wed": "Środa", "wednesday": "Środa",
        "czwartek": "Czwartek", "thu": "Czwartek", "thursday": "Czwartek",
        "piątek": "Piątek", "piatek": "Piątek", "fri": "Piątek", "friday": "Piątek",
        "sobota": "Sobota", "sat": "Sobota", "saturday": "Sobota",
        "niedziela": "Niedziela", "sun": "Niedziela", "sunday": "Niedziela",
    }
    return mapping.get(token)


def _safe_json_loads(raw: Optional[str], fallback: Any) -> Any:
    if not raw:
        return fallback
    try:
        parsed = json.loads(raw)
        return parsed if type(parsed) is type(fallback) else fallback
    except (TypeError, ValueError, json.JSONDecodeError):
        return fallback


def _parse_time_minutes(value: Any) -> Optional[int]:
    if not isinstance(value, str) or ":" not in value:
        return None
    parts = value.strip().split(":", 1)
    try:
        hh, mm = int(parts[0]), int(parts[1])
    except ValueError:
        return None
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        return None
    return hh * 60 + mm


def _windows_overlap(win_a: Optional[dict[str, Any]], win_b: Optional[dict[str, Any]]) -> bool:
    """Return True if two HH:MM time windows overlap (or if either window is missing/incomplete, assume conservative overlap)."""
    if not isinstance(win_a, dict) or not isinstance(win_b, dict):
        return True
    s1 = _parse_time_minutes(win_a.get("start"))
    e1 = _parse_time_minutes(win_a.get("end"))
    s2 = _parse_time_minutes(win_b.get("start"))
    e2 = _parse_time_minutes(win_b.get("end"))
    if s1 is None or e1 is None or s2 is None or e2 is None:
        return True
    return s1 < e2 and s2 < e1


_FIVE_ON_FIVE_INTENTIONS: dict[str, str] = {
    "three_point": "Szukaj rzutów za 3 pkt po szybkim przemieszczeniu bez piłki i utrzymuj gotowość stóp przed podaniem.",
    "midrange": "Szukaj wolnych przestrzeni w półdystansie i stabilnego wyjścia w górę bez wymuszania.",
    "pullup": "Obserwuj zatrzymania na 1–2 tempa i selekcję rzutu po koźle przeciwko cofającej się obronie.",
    "free_throw": "Przy każdym faulu stosuj identyczną rutynę oddechu i ustawienia stóp na linii.",
    "finishing": "Zwróć uwagę na wykorzystanie słabszej ręki i ochronę piłki przy wejściach w kontakt pod koszem.",
    "ball_handling": "Kontroluj tempo kozła pod presją na całym boisku i unikaj zbędnego zatrzymywania piłki w narożnikach.",
    "passing_playmaking": "W sytuacjach pick-and-roll i po minięciu pierwszej linii szukaj najprostszego podania przed wymuszonym rzutem.",
    "defense": "Pilnuj kontroli closeoutów bez faulu i utrzymania pozycji między piłką a koszem.",
    "athleticism": "Utrzymuj szybki powrót do obrony po stracie lub rzucie oraz agresywne zbieranie w ataku.",
    "decision_pressure": "Podejmuj decyzję w pierwszej sekundzie po otrzymaniu piłki i nie zatrzymuj kozła bez planu.",
}


def _five_on_five_intentions(priorities: list[dict[str, Any]]) -> list[str]:
    keys = [
        _normalize_skill_key(p.get("skill_key"))
        for p in priorities
        if _normalize_skill_key(p.get("skill_key")) in _FIVE_ON_FIVE_INTENTIONS
    ]
    intentions = [_FIVE_ON_FIVE_INTENTIONS[k] for k in keys[:3] if k]
    if not intentions:
        intentions = [
            _FIVE_ON_FIVE_INTENTIONS["passing_playmaking"],
            _FIVE_ON_FIVE_INTENTIONS["defense"],
        ]
    return intentions


def _detect_available_conditions(user: UserDB, preferred_locations: Optional[list[str]] = None) -> list[str]:
    """Map user's training_locations & equipment to ['hala', 'boisko', 'dom']."""
    if preferred_locations:
        valid = [loc for loc in preferred_locations if loc in {"hala", "boisko", "dom"}]
        if valid:
            return list(dict.fromkeys(valid))

    detected: list[str] = []
    locations = user.get_list("training_locations_json")
    for loc in locations:
        name = str(loc.get("name") or "").casefold()
        eq = [str(item).casefold() for item in (loc.get("equipment") or [])]
        if "hala" in name or "gym" in name or "klub" in name or "sala" in name:
            detected.append("hala")
        if "boisko" in name or "orlik" in name or "park" in name or "court" in name or "zewn" in name:
            detected.append("boisko")
        if "dom" in name or "home" in name or "pokoj" in name or "podwórk" in name:
            detected.append("dom")
        if any("kosz" in item or "hoop" in item for item in eq) and "boisko" not in detected and "hala" not in detected:
            detected.append("boisko")

    eq_mode = (user.equipment or "").casefold()
    if eq_mode in {"court", "hybrid", "gym_full"} and "hala" not in detected and "boisko" not in detected:
        detected.extend(["hala", "boisko"])
    elif eq_mode == "bodyweight" and "dom" not in detected:
        detected.append("dom")

    if not detected:
        detected = ["boisko", "dom"]
    return list(dict.fromkeys(detected))


def _drill_compatible_with_condition(drill: dict[str, Any], condition: str) -> bool:
    """Return True if the drill can be executed in the given condition ('hala'|'boisko'|'dom')."""
    loc = str(drill.get("location") or "").casefold()
    eq = [str(item).casefold() for item in (drill.get("equipment") or [])]
    cat = str(drill.get("category") or "").casefold()
    if condition == "hala":
        return True
    if condition == "boisko":
        if "matą" in loc or "boxem" in loc or "miękką" in loc:
            return False
        return True
    # condition == "dom": only drills without hoop/court requirement
    needs_hoop = any("kosz" in item for item in eq)
    if needs_hoop:
        return False
    return cat in {
        "ball handling",
        "zmiany kierunku i tempa",
        "footwork",
        "szybkość i zwinność",
        "obrona",
    } or "ściana" in loc or "linia" not in loc


def _extract_plan_team_days(
    day_activities: Optional[dict[str, Any]] = None,
    weekly_schedule: Optional[list[dict[str, Any]]] = None,
    day_modes: Optional[dict[str, str]] = None,
) -> tuple[list[str], dict[str, dict[str, str]]]:
    """Extract team practice days and windows configured directly inside the plan."""
    days: list[str] = []
    windows: dict[str, dict[str, str]] = {}

    def _add(wd: Optional[str], win: Any) -> None:
        if not wd:
            return
        if wd not in days:
            days.append(wd)
        if isinstance(win, dict) and win.get("start") and win.get("end") and wd not in windows:
            windows[wd] = {"start": str(win["start"]), "end": str(win["end"])}

    if isinstance(weekly_schedule, list):
        for act in weekly_schedule:
            if not isinstance(act, dict):
                continue
            if act.get("activity_type") in {"team_practice", "pre_post_practice_micro"}:
                wd = _normalize_weekday_pl(act.get("day"))
                win = act.get("team_practice_window") or (act.get("time_window") if act.get("activity_type") == "team_practice" else None)
                _add(wd, win)

    if isinstance(day_activities, dict):
        for raw_d, items in day_activities.items():
            wd = _normalize_weekday_pl(raw_d)
            if not wd or not isinstance(items, list):
                continue
            for it in items:
                d_it = it.model_dump() if hasattr(it, "model_dump") else (it if isinstance(it, dict) else {})
                mode = d_it.get("mode")
                if mode == "team_practice":
                    win = {"start": d_it["start"], "end": d_it["end"]} if d_it.get("start") and d_it.get("end") else None
                    _add(wd, win)
                elif mode == "pre_post_micro":
                    win = None
                    if d_it.get("start") and d_it.get("end"):
                        s_m = _parse_time_minutes(d_it["start"])
                        e_m = _parse_time_minutes(d_it["end"])
                        if s_m is not None and e_m is not None and (e_m - s_m) > 15:
                            win = {"start": str(d_it["start"]), "end": str(d_it["end"])}
                    _add(wd, win)

    if isinstance(day_modes, dict):
        for raw_d, mode in day_modes.items():
            if mode in {"team_practice", "pre_post_micro"}:
                _add(_normalize_weekday_pl(raw_d), None)

    return days, windows


def _assess_data_credibility(
    *,
    user: UserDB,
    bball_profile: dict[str, Any],
    analytics: dict[str, Any],
    recovery: dict[str, Any],
    upcoming_games: list[BasketballGameDB],
    availability: dict[str, Any],
    team_days: list[str],
    locations_list: list[dict[str, Any]],
    plan_team_days: Optional[list[str]] = None,
) -> tuple[list[dict[str, str]], list[str], str]:
    """Identify missing data (never treated as 0), small samples, and contradictions."""
    data_gaps: list[dict[str, str]] = []
    warnings: list[str] = []

    position = bball_profile.get("primary_position") or user.basketball_position
    if not position:
        data_gaps.append({
            "field": "position",
            "title": "Brak pozycji na boisku",
            "why": "Pozycja (PG/SG/SF/PF/C) pozwala dobrać wagi umiejętności i odpowiednie drille pod Twoją rolę.",
            "where": "Profil → Profil koszykarski",
            "nav_target": "profil",
        })

    if not availability.get("days"):
        data_gaps.append({
            "field": "availability",
            "title": "Brak zadeklarowanej dostępności tygodniowej",
            "why": "Bez dni i godzin dostępności EVOLVE przyjmuje domyślny rozkład, który może nie pasować do Twojego planu dnia.",
            "where": "Plan → Dostępność treningowa",
            "nav_target": "trening_plan",
        })

    if not locations_list:
        data_gaps.append({
            "field": "locations",
            "title": "Brak zdefiniowanych warunków treningowych (hala / boisko / dom)",
            "why": "Znajomość dostępnego miejsca pozwala dobrać drille możliwe do wykonania (np. bez kosza w domu).",
            "where": "Profil → Lokalizacje treningowe",
            "nav_target": "profil",
        })

    summary = analytics.get("summary") or {}
    game_obs = int(summary.get("game_observations") or 0)
    drill_obs = int(summary.get("drill_observations") or 0)
    game_shooting = summary.get("game_shooting") or {}
    training_shooting = summary.get("training_shooting") or {}

    if game_obs == 0:
        data_gaps.append({
            "field": "games",
            "title": "Brak danych meczowych (Box Score)",
            "why": "Mecze są głównym dowodem transferu umiejętności. Bez nich priorytety opierają się wyłącznie na profilu i drillach.",
            "where": "Sport → Mecze",
            "nav_target": "mecze",
        })
    else:
        total_game_shots = sum(
            int((game_shooting.get(k) or {}).get("attempts") or 0)
            for k in ("two", "three", "free_throw")
        )
        if total_game_shots < 20:
            warnings.append(
                f"Mała próba meczowa ({total_game_shots} rzutów w {game_obs} meczach) — wnioski o skuteczności są wstępne i nie powinny prowadzić do gwałtownych zmian."
            )

    if drill_obs < 3:
        data_gaps.append({
            "field": "drills",
            "title": "Mało wyników drillów" if drill_obs > 0 else "Brak historii wykonanych drillów",
            "why": "Wyniki drillów wyznaczają punkt wyjścia do progresji trudności i mierzenia postępów.",
            "where": "Sport → Drille / Trening",
            "nav_target": "drille",
        })

    if recovery.get("status") == "insufficient_data":
        data_gaps.append({
            "field": "recovery",
            "title": "Brak aktualnych danych regeneracji (check-in)",
            "why": "Bez check-inu snu, zmęczenia i stresu EVOLVE nie może bezpiecznie skalować obciążenia przed meczem lub po ciężkim tygodniu.",
            "where": "Regeneracja → Check-in dnia",
            "nav_target": "recovery",
        })

    # Contradiction / transfer gap checks (only when sample is sufficient)
    game_3pa = int(((game_shooting.get("three") or {}).get("attempts")) or 0)
    game_3p_pct = (game_shooting.get("three") or {}).get("pct")
    train_attempts = int(training_shooting.get("attempts") or 0)
    train_pct = training_shooting.get("pct")
    if (
        game_3pa >= 12
        and train_attempts >= 20
        and game_3p_pct is not None
        and train_pct is not None
        and (train_pct - game_3p_pct) >= 18.0
    ):
        warnings.append(
            f"Rozbieżność trening vs mecz: skuteczność treningowa ({train_pct}%) jest wyraźnie wyższa niż meczowa za 3 ({game_3p_pct}% przy {game_3pa} próbach). "
            "To nie musi oznaczać złej mechaniki — priorytetem stają się rzuty po ruchu i pod presją czasu."
        )

    # Self-assessment vs objective data contradiction check
    self_rating = bball_profile.get("self_assessment") or {}
    if isinstance(self_rating, dict) and game_3pa >= 15 and game_3p_pct is not None:
        self_3pt = self_rating.get("three_point")
        if isinstance(self_3pt, (int, float)) and self_3pt >= 8 and game_3p_pct < 25.0:
            warnings.append(
                f"Samoocena rzutu za 3 ({self_3pt}/10) odbiega od aktualnej skuteczności meczowej ({game_3p_pct}% z {game_3pa} prób) — plan traktuje dane meczowe jako bardziej wiarygodne."
            )

    has_plan_team = bool(plan_team_days)
    if not team_days and not has_plan_team and not upcoming_games:
        warnings.append(
            "Brak wpisanych treningów drużynowych i nadchodzących meczów — jeśli trenujesz w klubie, dodaj je w konfiguracji Sportu i Mecze, aby uniknąć nakładania obciążeń."
        )
    elif not team_days and has_plan_team:
        warnings.append(
            f"Treningi drużynowe uwzględniono z harmonogramu planu ({', '.join(plan_team_days or [])}), natomiast zewnętrzny kalendarz klubowy (Sport → Boisko) jest pusty."
        )

    # Overall confidence
    evidence_points = (
        (2 if position else 0)
        + (2 if game_obs >= 2 else (1 if game_obs == 1 else 0))
        + (2 if drill_obs >= 5 else (1 if drill_obs >= 2 else 0))
        + (1 if availability.get("days") else 0)
        + (1 if recovery.get("status") != "insufficient_data" else 0)
    )
    if evidence_points >= 6:
        confidence = "wysoka"
    elif evidence_points >= 3:
        confidence = "średnia"
    else:
        confidence = "niska"

    return data_gaps, warnings, confidence


def _confidence_explanation(
    confidence: str,
    *,
    position: Optional[str],
    game_obs: int,
    drill_obs: int,
    has_availability: bool,
    has_recovery: bool,
) -> str:
    """Return a plain-Polish explanation of why the plan has its confidence level."""
    present: list[str] = []
    missing: list[str] = []
    if position:
        present.append(f"pozycja ({position})")
    else:
        missing.append("pozycja na boisku")
    if game_obs >= 2:
        present.append(f"{game_obs} mecze z Box Score")
    elif game_obs == 1:
        present.append("1 mecz z Box Score")
        missing.append("więcej meczów (min. 2)")
    else:
        missing.append("mecze z Box Score")
    if drill_obs >= 5:
        present.append(f"{drill_obs} zapisów drillów")
    elif drill_obs >= 2:
        present.append(f"{drill_obs} zapisy drillów")
        missing.append("więcej prób drillów (min. 5)")
    else:
        missing.append("zapisy drillów")
    if has_availability:
        present.append("dostępność tygodniowa")
    else:
        missing.append("dostępność tygodniowa")
    if has_recovery:
        present.append("check-in regeneracji")
    else:
        missing.append("check-in regeneracji")

    level_desc = {
        "wysoka": "Wysoka pewność: priorytety i obciążenia są potwierdzone wieloma niezależnymi danymi.",
        "średnia": "Średnia pewność: kierunek jest dobrze ukierunkowany, ale część źródeł wymaga uzupełnienia.",
        "niska": "Niska pewność: plan opiera się głównie na bezpiecznych fundamentach i profilu startowym.",
    }.get(confidence, "")
    parts = [level_desc]
    if present:
        parts.append("Uwzględniono: " + ", ".join(present) + ".")
    if missing:
        parts.append("Brakuje / warto dodać: " + ", ".join(missing) + ".")
    return " ".join(p for p in parts if p)


def _build_data_sources(
    *,
    user: UserDB,
    bball_profile: dict[str, Any],
    analytics: dict[str, Any],
    recovery: dict[str, Any],
    upcoming_games: list[BasketballGameDB],
    availability: dict[str, Any],
    team_days: list[str],
    team_schedule: dict[str, Any],
    locations_list: list[dict[str, Any]],
    conditions: list[str],
    plan_team_days: Optional[list[str]] = None,
    plan_team_windows: Optional[dict[str, dict[str, str]]] = None,
) -> list[dict[str, Any]]:
    """Build explicit provenance items for every input domain used by the plan."""
    position = bball_profile.get("primary_position") or user.basketball_position
    avail_days = [d for d in (_normalize_weekday_pl(x) for x in (availability.get("days") or [])) if d]
    raw_dur = availability.get("session_duration_minutes")
    dur_val = int(raw_dur) if raw_dur else 45
    age_capped = user.age is not None and user.age <= 17 and dur_val > 55
    team_norm = [d for d in (_normalize_weekday_pl(x) for x in team_days) if d]
    team_windows = team_schedule.get("windows") or {}
    summary = analytics.get("summary") or {}
    game_obs = int(summary.get("game_observations") or 0)
    drill_obs = int(summary.get("drill_observations") or 0)

    avail_value = (
        f"{', '.join(avail_days)} · {min(dur_val, 55) if age_capped else dur_val} min/sesję"
        + (" (ograniczone bezpiecznie dla wieku)" if age_capped else "")
        if avail_days
        else f"Automatyczny dobór (do 3 dni, {min(dur_val, 55) if age_capped else dur_val} min domyślnie)"
    )

    plan_t_days = [d for d in (_normalize_weekday_pl(x) for x in (plan_team_days or [])) if d]
    plan_t_wins = plan_team_windows or {}
    if team_norm:
        team_value = ", ".join(
            f"{d}" + (f" ({team_windows[d]['start']}–{team_windows[d]['end']})" if isinstance(team_windows.get(d), dict) and team_windows[d].get("start") else "")
            for d in team_norm
        )
        team_source = "Sport → Boisko (harmonogram drużynowy)"
        team_fallback = False
    elif plan_t_days:
        team_value = "W planie: " + ", ".join(
            f"{d}" + (f" ({plan_t_wins[d]['start']}–{plan_t_wins[d]['end']})" if isinstance(plan_t_wins.get(d), dict) and plan_t_wins[d].get("start") else "")
            for d in plan_t_days
        )
        team_source = "Plan → Plan sportowy (zapisane w harmonogramie planu; kalendarz Sport → Boisko pusty)"
        team_fallback = False
    else:
        team_value = "Brak wpisanych treningów drużynowych"
        team_source = "Brak danych klubowych"
        team_fallback = True

    rec_status = recovery.get("status")
    rec_score = recovery.get("readiness_score")
    rec_value = (
        f"Gotowość {rec_score}/10 ({rec_status})"
        if rec_status and rec_status != "insufficient_data" and rec_score is not None
        else "Brak check-inu na dziś (zastosowano pełną objętość bazową)"
    )

    return [
        {
            "key": "profile",
            "label": "Profil i pozycja",
            "value": f"Pozycja: {position}" if position else "Pozycja nieustawiona (wagi równe dla wszystkich umiejętności)",
            "source": "Profil → Profil koszykarski",
            "is_fallback": not bool(position),
        },
        {
            "key": "availability",
            "label": "Dostępność i czas sesji",
            "value": avail_value,
            "source": "Plan → Dostępność treningowa" if avail_days else "Domyślny harmonogram zastępczy (brak zapisanej dostępności)",
            "is_fallback": not bool(avail_days),
        },
        {
            "key": "team_schedule",
            "label": "Treningi drużynowe",
            "value": team_value,
            "source": team_source,
            "is_fallback": team_fallback,
        },
        {
            "key": "conditions",
            "label": "Warunki i lokalizacje",
            "value": ", ".join(conditions),
            "source": f"Profil → Lokalizacje treningowe ({len(locations_list)} zap.)" if locations_list else "Domyślnie na podstawie sprzętu profilu",
            "is_fallback": not bool(locations_list),
        },
        {
            "key": "activity_evidence",
            "label": "Mecze i drille",
            "value": f"{game_obs} rozegranych meczów z Box Score · {len(upcoming_games)} nadchodzących (7 dni) · {drill_obs} zapisów drillów",
            "source": "Sport → Mecze oraz Sport → Drille / Trening",
            "is_fallback": game_obs == 0 and drill_obs == 0,
        },
        {
            "key": "recovery",
            "label": "Regeneracja",
            "value": rec_value,
            "source": "Regeneracja → Check-in dnia" if rec_status != "insufficient_data" else "Brak dzisiejszego check-inu",
            "is_fallback": rec_status == "insufficient_data",
        },
    ]


def _evaluate_priority_profile(
    *,
    user: UserDB,
    bball_profile: dict[str, Any],
    analytics: dict[str, Any],
    goals: list[GoalDB],
    assessment: Optional[AssessmentDB] = None,
    catalog: Optional[list[dict[str, Any]]] = None,
    conditions: Optional[list[str]] = None,
    priority_overrides: Optional[list[str]] = None,
    priority_ratings: Optional[dict[str, int]] = None,
    saved_manual_ratings: Optional[dict[str, int]] = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Evaluate all 10 canonical basketball categories with recommendations, confidence, and manual overrides."""
    position = (bball_profile.get("primary_position") or user.basketball_position or "").upper()
    weights = _POSITION_WEIGHTS.get(position, {k: 1.0 for k in _SKILL_META})
    summary = analytics.get("summary") or {}
    game_shooting = summary.get("game_shooting") or {}
    training_shooting = summary.get("training_shooting") or {}
    drills_analytics = analytics.get("drills") or {}
    drill_items = drills_analytics.get("items") or drills_analytics.get("drills") or []
    physical_data = analytics.get("physical") or {}

    # Base neutral rating = 5; position is a soft signal (±1), never a rigid template
    raw_ratings: dict[str, float] = {k: 5.0 for k in _SKILL_META}
    reasons: dict[str, list[str]] = {k: [] for k in _SKILL_META}
    sources_map: dict[str, list[str]] = {k: [] for k in _SKILL_META}
    confidences: dict[str, str] = {k: "nieoceniona" for k in _SKILL_META}
    has_evidence: dict[str, bool] = {k: False for k in _SKILL_META}

    if position and position in _POSITION_WEIGHTS:
        for k in _SKILL_META:
            w = weights.get(k, 1.0)
            if w >= 1.2:
                raw_ratings[k] += 1.0
                reasons[k].append(f"Pozycja {position} zwiększa zapotrzebowanie na ten element (sygnał pomocniczy).")
                sources_map[k].append(f"Profil (pozycja {position})")
            elif w <= 0.85:
                raw_ratings[k] -= 0.5
                sources_map[k].append(f"Profil (pozycja {position})")

    # 1. AssessmentDB signals (only when actual numeric fields exist)
    if assessment is not None:
        if assessment.free_throw_pct is not None:
            has_evidence["free_throw"] = True
            confidences["free_throw"] = "średnia"
            sources_map["free_throw"].append(f"Ocena umiejętności (FT {assessment.free_throw_pct:.0f}%)")
            if assessment.free_throw_pct < 70.0:
                raw_ratings["free_throw"] += 2.0
                reasons["free_throw"].append(f"Ocena rzutów wolnych wynosi {assessment.free_throw_pct:.0f}% — wymaga ustabilizowania.")
            elif assessment.free_throw_pct >= 82.0:
                raw_ratings["free_throw"] -= 0.5
                reasons["free_throw"].append(f"Stabilny wynik rzutów wolnych w ocenie ({assessment.free_throw_pct:.0f}%).")
        if assessment.shooting_pct is not None:
            has_evidence["three_point"] = True
            has_evidence["midrange"] = True
            confidences["three_point"] = "średnia"
            confidences["midrange"] = "średnia"
            sources_map["three_point"].append(f"Ocena umiejętności (rzut {assessment.shooting_pct:.0f}%)")
            sources_map["midrange"].append(f"Ocena umiejętności (rzut {assessment.shooting_pct:.0f}%)")
            if assessment.shooting_pct < 45.0:
                raw_ratings["three_point"] += 1.5
                raw_ratings["midrange"] += 1.0
                reasons["three_point"].append(f"Ogólna skuteczność rzutowa w ocenie wynosi {assessment.shooting_pct:.0f}%.")
                reasons["midrange"].append(f"Ogólna skuteczność rzutowa w ocenie wynosi {assessment.shooting_pct:.0f}%.")
        if assessment.vertical_jump_cm is not None or assessment.sprint_30m_seconds is not None:
            has_evidence["athleticism"] = True
            confidences["athleticism"] = "średnia"
            parts = []
            if assessment.vertical_jump_cm is not None:
                parts.append(f"wyskok {assessment.vertical_jump_cm:.0f} cm")
            if assessment.sprint_30m_seconds is not None:
                parts.append(f"sprint 30m {assessment.sprint_30m_seconds:.2f} s")
            sources_map["athleticism"].append(f"Ocena sprawności ({', '.join(parts)})")
            if (assessment.vertical_jump_cm is not None and assessment.vertical_jump_cm < 45.0) or (
                assessment.sprint_30m_seconds is not None and assessment.sprint_30m_seconds > 4.6
            ):
                raw_ratings["athleticism"] += 1.5
                reasons["athleticism"].append(f"Wyniki testu sprawności ({', '.join(parts)}) dają wyraźną rezerwę.")

    # 2. Physical measurements (BasketballMeasurementDB)
    meas_obs = int(physical_data.get("observations") or 0)
    if meas_obs >= 1:
        has_evidence["athleticism"] = True
        confidences["athleticism"] = "wysoka" if meas_obs >= 2 else "średnia"
        sources_map["athleticism"].append(f"Pomiary wyskoku ({meas_obs} zapis.)")

    # 3. Drill results with sample size & measurement type guard
    # Aggregate drill history per canonical category
    cat_to_skill: dict[str, str] = {}
    for sk, meta in _SKILL_META.items():
        for cat in meta["categories"]:
            cat_to_skill[cat] = sk

    drill_stats_by_skill: dict[str, dict[str, Any]] = {
        k: {"obs": 0, "attempts": 0, "pcts": [], "target_pcts": [], "result_types": set()}
        for k in _SKILL_META
    }
    catalog_by_id = {d["id"]: d for d in (catalog or list_basketball_drills())}
    for item in drill_items:
        cat = item.get("category")
        sk = cat_to_skill.get(str(cat or ""))
        if not sk:
            continue
        hist = item.get("history") or []
        d_info = catalog_by_id.get(item.get("drill_id") or "")
        t_pct = d_info.get("target_pct") if d_info else None
        for h in hist:
            drill_stats_by_skill[sk]["obs"] += 1
            att = int(h.get("total_attempts") or 0)
            drill_stats_by_skill[sk]["attempts"] += att
            if h.get("accuracy_pct") is not None:
                drill_stats_by_skill[sk]["pcts"].append(float(h["accuracy_pct"]))
            if t_pct is not None:
                drill_stats_by_skill[sk]["target_pcts"].append(float(t_pct))
            if h.get("result_type"):
                drill_stats_by_skill[sk]["result_types"].add(str(h["result_type"]))

    for sk, st in drill_stats_by_skill.items():
        obs = st["obs"]
        att = st["attempts"]
        if obs == 0:
            continue
        # Guard: do NOT draw conclusions from a single small measurement
        sufficient_sample = obs >= 2 or att >= 20
        if not sufficient_sample:
            confidences[sk] = "niska" if confidences[sk] == "nieoceniona" else confidences[sk]
            sources_map[sk].append(f"Drille (1 mała próbka: {obs} zapis, {att} prób)")
            reasons[sk].append("Pojedynczy, mały pomiar drillu — za mało danych, by wyciągać mocny wniosek.")
            continue

        has_evidence[sk] = True
        confidences[sk] = "wysoka" if (obs >= 4 or att >= 50) else "średnia"
        sources_map[sk].append(f"Drille ({obs} zapisów" + (f", {att} prób" if att else "") + ")")
        if st["pcts"]:
            avg_pct = sum(st["pcts"]) / len(st["pcts"])
            avg_target = (sum(st["target_pcts"]) / len(st["target_pcts"])) if st["target_pcts"] else 65.0
            if avg_pct < avg_target - 10.0:
                raw_ratings[sk] += 2.0
                reasons[sk].append(f"Średnia skuteczność w drillach to {avg_pct:.0f}% (poniżej progu {avg_target:.0f}% na {obs} zapisach).")
            elif avg_pct >= avg_target + 5.0:
                raw_ratings[sk] -= 0.5
                reasons[sk].append(f"Dobra powtarzalność w drillach ({avg_pct:.0f}% vs próg {avg_target:.0f}%).")
            else:
                reasons[sk].append(f"Stabilne wyniki w drillach ({avg_pct:.0f}% na {obs} zapisach).")
        else:
            reasons[sk].append(f"Zarejestrowano {obs} sesji drillów w tej kategorii.")

    # 4. Game Box Score signals (only with sufficient sample)
    three_stats = game_shooting.get("three") or {}
    if int(three_stats.get("attempts") or 0) >= 12 and three_stats.get("pct") is not None:
        pct_3 = float(three_stats["pct"])
        has_evidence["three_point"] = True
        confidences["three_point"] = "wysoka" if int(three_stats["attempts"]) >= 25 else "średnia"
        sources_map["three_point"].append(f"Box Score (3P {three_stats['made']}/{three_stats['attempts']})")
        if pct_3 < 32.0:
            raw_ratings["three_point"] += 2.5
            reasons["three_point"].append(f"Skuteczność meczowa za 3 wynosi {pct_3}% ({three_stats['made']}/{three_stats['attempts']}) — wyraźna przestrzeń do poprawy.")
        elif training_shooting.get("pct") and (float(training_shooting["pct"]) - pct_3) >= 18.0:
            raw_ratings["three_point"] += 1.5
            raw_ratings["decision_pressure"] += 2.0
            has_evidence["decision_pressure"] = True
            confidences["decision_pressure"] = "średnia"
            sources_map["decision_pressure"].append("Porównanie trening vs mecz")
            reasons["three_point"].append(f"Różnica między treningiem ({training_shooting['pct']}%) a meczem ({pct_3}%) wymaga pracy nad rzutem pod presją.")
            reasons["decision_pressure"].append(f"Spadek skuteczności w meczu ({pct_3}% vs {training_shooting['pct']}% na treningu) wskazuje na potrzebę pracy pod presją.")

    ft_stats = game_shooting.get("free_throw") or {}
    if int(ft_stats.get("attempts") or 0) >= 10 and ft_stats.get("pct") is not None:
        pct_ft = float(ft_stats["pct"])
        has_evidence["free_throw"] = True
        confidences["free_throw"] = "wysoka" if int(ft_stats["attempts"]) >= 20 else "średnia"
        sources_map["free_throw"].append(f"Box Score (FT {ft_stats['made']}/{ft_stats['attempts']})")
        if pct_ft < 72.0:
            raw_ratings["free_throw"] += 2.5
            reasons["free_throw"].append(f"Rzuty wolne w meczach na poziomie {pct_ft}% ({ft_stats['made']}/{ft_stats['attempts']}) — łatwe punkty do odzyskania.")

    two_stats = game_shooting.get("two") or {}
    if int(two_stats.get("attempts") or 0) >= 15 and two_stats.get("pct") is not None:
        pct_2 = float(two_stats["pct"])
        has_evidence["finishing"] = True
        has_evidence["midrange"] = True
        confidences["finishing"] = "średnia"
        confidences["midrange"] = "średnia"
        sources_map["finishing"].append(f"Box Score (2P {two_stats['made']}/{two_stats['attempts']})")
        sources_map["midrange"].append(f"Box Score (2P {two_stats['made']}/{two_stats['attempts']})")
        if pct_2 < 46.0:
            raw_ratings["finishing"] += 2.0
            raw_ratings["midrange"] += 1.5
            raw_ratings["pullup"] += 1.0
            reasons["finishing"].append(f"Skuteczność za 2 w meczach wynosi {pct_2}% ({two_stats['made']}/{two_stats['attempts']}).")
            reasons["midrange"].append(f"Skuteczność za 2 w meczach wynosi {pct_2}% — warto ustabilizować rzuty z półdystansu.")

    recent_games = (analytics.get("shooting") or {}).get("games") or []
    user_game_rows = [g.get("user_stats") for g in recent_games if g.get("user_stats")]
    if len(user_game_rows) >= 2:
        n_g = len(user_game_rows)
        avg_to = sum(int(r.get("turnovers") or 0) for r in user_game_rows) / n_g
        avg_ast = sum(int(r.get("assists") or 0) for r in user_game_rows) / n_g
        avg_stl = sum(int(r.get("steals") or 0) for r in user_game_rows) / n_g
        avg_pf = sum(int(r.get("fouls") or 0) for r in user_game_rows) / n_g

        has_evidence["ball_handling"] = True
        has_evidence["passing_playmaking"] = True
        has_evidence["decision_pressure"] = True
        has_evidence["defense"] = True
        for k_g in ("ball_handling", "passing_playmaking", "decision_pressure", "defense"):
            if confidences[k_g] in {"nieoceniona", "niska"}:
                confidences[k_g] = "średnia"
            sources_map[k_g].append(f"Box Score ({n_g} mecze)")

        if avg_to >= 3.0 or (avg_to > avg_ast and avg_to >= 2.0):
            raw_ratings["ball_handling"] += 2.0
            raw_ratings["passing_playmaking"] += 1.5
            raw_ratings["decision_pressure"] += 2.0
            reasons["ball_handling"].append(f"Średnio {avg_to:.1f} strat na mecz w ostatnich {n_g} spotkaniach.")
            reasons["passing_playmaking"].append(f"Stosunek asyst ({avg_ast:.1f}) do strat ({avg_to:.1f}) wskazuje na potrzebę precyzyjniejszych podań.")
            reasons["decision_pressure"].append(f"Średnio {avg_to:.1f} strat w {n_g} meczach — praca nad decyzjami pod presją.")
        if avg_pf >= 3.5 or avg_stl < 0.8:
            raw_ratings["defense"] += 1.5
            reasons["defense"].append(f"Średnio {avg_pf:.1f} fauli i {avg_stl:.1f} przechwytów w ostatnich {n_g} meczach.")

    # 5. Active user goals & profile focus
    goal_text = " ".join(
        f"{g.title} {g.description}".casefold()
        for g in goals
    ) + " " + " ".join(str(x).casefold() for x in (bball_profile.get("focus_areas") or []))
    goal_tokens = {
        "free_throw": ("woln", "osobist", "free throw"),
        "three_point": ("3", "trój", "troj", "catch", "za trzy"),
        "midrange": ("półdystans", "poldystans", "midrange", "łokieć", "lokiec"),
        "pullup": ("po koźle", "po kozle", "pull", "floater", "zatrzyman"),
        "finishing": ("wykończ", "wykoncz", "layup", "dwutakt", "kontakt", "kosz", "finishing"),
        "ball_handling": ("kozł", "kozl", "handling", "dribl", "piłk", "pierwszy krok"),
        "passing_playmaking": ("podani", "asyst", "kreowan", "playmaking"),
        "defense": ("obron", "closeout", "footwork", "stóp", "1 na 1"),
        "athleticism": ("wyskok", "szybk", "zwin", "kondyc", "atlet", "dynamik"),
        "decision_pressure": ("decyzj", "presj", "meczow", "czytani"),
    }
    for k, tokens in goal_tokens.items():
        if any(tok in goal_text for tok in tokens):
            raw_ratings[k] += 1.5
            reasons[k].append("Zgodne z zadeklarowanymi celami zawodnika.")
            sources_map[k].append("Cele / fokus profilu")
            if confidences[k] == "nieoceniona":
                confidences[k] = "niska"

    # Normalize manual ratings (priority_ratings > saved_manual_ratings > legacy priority_overrides)
    effective_manual: dict[str, int] = {}
    if saved_manual_ratings:
        for raw_k, val in saved_manual_ratings.items():
            nk = _normalize_skill_key(raw_k)
            if nk and isinstance(val, (int, float)):
                effective_manual[nk] = max(1, min(10, int(round(val))))

    if priority_ratings is not None:
        for raw_k, val in priority_ratings.items():
            nk = _normalize_skill_key(raw_k)
            if nk is None:
                continue
            try:
                iv = int(val)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Nieprawidłowa wartość priorytetu dla {raw_k}.") from exc
            if iv < 1 or iv > 10:
                raise ValueError(f"Priorytet dla {nk} musi być w zakresie 1–10.")
            effective_manual[nk] = iv

    legacy_override_order: list[str] = []
    if priority_overrides:
        for raw_k in priority_overrides:
            nk = _normalize_skill_key(raw_k)
            if nk and nk not in legacy_override_order:
                legacy_override_order.append(nk)
                if nk not in effective_manual:
                    effective_manual[nk] = max(8, 10 - len(legacy_override_order) + 1)

    cat_list = catalog or list_basketball_drills()
    active_conds = conditions or ["boisko"]

    profile_entries: list[dict[str, Any]] = []
    for key, meta in _SKILL_META.items():
        rec_val = max(1, min(10, int(round(raw_ratings[key]))))
        user_val = effective_manual.get(key, rec_val)
        is_manual = key in effective_manual and (
            key in (priority_ratings or {})
            or key in (saved_manual_ratings or {})
            or key in legacy_override_order
        )
        is_unassessed = not has_evidence[key]
        if is_unassessed and confidences[key] == "nieoceniona":
            base_msg = "Brak wystarczających danych (testów, drillów lub statystyk meczowych) — wartość bazowa, nie oznacza słabego wyniku."
            why = (" ".join(reasons[key]) + " " + base_msg).strip() if reasons[key] else base_msg
        else:
            why = " ".join(reasons[key]) if reasons[key] else "Ocena na podstawie dostępnych danych profilu."
        if is_manual:
            why = f"Ustawiono ręcznie przez zawodnika ({user_val}/10; propozycja systemu: {rec_val}/10). {why}"

        # Count matching drills in catalog for active conditions
        cat_set = set(meta["categories"])
        matching_drills = [d for d in cat_list if d.get("category") in cat_set]
        compat_drills = [
            d for d in matching_drills
            if any(_drill_compatible_with_condition(d, c) for c in active_conds)
        ]

        profile_entries.append({
            "skill_key": key,
            "label": meta["label"],
            "description": meta["description"],
            "metrics": meta["metrics"],
            "categories": list(meta["categories"]),
            "recommended_priority": rec_val,
            "user_priority": user_val,
            "effective_priority": user_val,
            "is_manual_override": is_manual,
            "is_unassessed": is_unassessed,
            "confidence": confidences[key],
            "sources": list(dict.fromkeys(sources_map[key])),
            "rationale": why,
            "expected_outcome": meta["default_goal"],
            "evaluation_criteria": meta["evaluation"],
            "available_drills_count": len(compat_drills) if active_conds else len(matching_drills),
            "total_catalog_drills_count": len(matching_drills),
        })

    # Sort top priorities: explicit legacy order first, then trainable/manually overridden, then highest effective_priority
    override_rank = {k: idx for idx, k in enumerate(legacy_override_order)}
    ranked = sorted(
        profile_entries,
        key=lambda e: (
            override_rank.get(e["skill_key"], 999),
            0 if (e["available_drills_count"] > 0 or e["is_manual_override"]) else 1,
            -int(e["effective_priority"]),
            0 if e["is_manual_override"] else 1,
            -int(e["recommended_priority"]),
            e["skill_key"],
        ),
    )

    top_priorities: list[dict[str, Any]] = []
    for idx, entry in enumerate(ranked[:3], start=1):
        top_priorities.append({
            "rank": idx,
            "skill_key": entry["skill_key"],
            "label": entry["label"],
            "confidence": entry["confidence"],
            "recommended_priority": entry["recommended_priority"],
            "user_priority": entry["user_priority"],
            "effective_priority": entry["effective_priority"],
            "is_manual_override": entry["is_manual_override"],
            "is_unassessed": entry["is_unassessed"],
            "sources": entry["sources"],
            "rationale": entry["rationale"],
            "expected_outcome": entry["expected_outcome"],
            "evaluation_criteria": entry["evaluation_criteria"],
        })
    return profile_entries, top_priorities


def _select_priorities(
    *,
    user: UserDB,
    bball_profile: dict[str, Any],
    analytics: dict[str, Any],
    goals: list[GoalDB],
    priority_overrides: Optional[list[str]] = None,
    priority_ratings: Optional[dict[str, int]] = None,
    saved_manual_ratings: Optional[dict[str, int]] = None,
) -> list[dict[str, Any]]:
    """Return top 3 ranked skill priorities (backward-compatible wrapper around _evaluate_priority_profile)."""
    _, top = _evaluate_priority_profile(
        user=user,
        bball_profile=bball_profile,
        analytics=analytics,
        goals=goals,
        priority_overrides=priority_overrides,
        priority_ratings=priority_ratings,
        saved_manual_ratings=saved_manual_ratings,
    )
    return top


def _choose_horizon_weeks(
    *,
    requested_weeks: Optional[int],
    goals: list[GoalDB],
    user: UserDB,
    priorities: list[dict[str, Any]],
    today: date,
) -> tuple[int, str]:
    if requested_weeks is not None:
        clamped = max(4, min(8, int(requested_weeks)))
        return clamped, f"Horyzont {clamped} tygodni wybrany przez użytkownika."

    for g in goals:
        if g.target_date:
            days_left = (g.target_date - today).days
            if 21 <= days_left <= 35:
                return 4, "Horyzont 4 tygodni dopasowany do krótkoterminowego terminu Twojego celu."
            if 49 <= days_left <= 70:
                return 8, "Horyzont 8 tygodni dopasowany do dłuższego horyzontu Twojego celu."

    exp = (user.training_experience or "intermediate").casefold()
    if exp == "beginner" or len(priorities) >= 3:
        return 6, "Horyzont 6 tygodni pozwala przejść od fundamentów technicznych do pracy w warunkach zbliżonych do meczu."
    return 6, "Optymalny 6-tygodniowy cykl budowy nawyków i weryfikacji transferu na mecze."


def _parse_numeric_or_range(raw: Any) -> Optional[float]:
    """Parse a number or 'a-b' range from a drill sets/repetitions string."""
    if not raw:
        return None
    text = str(raw).replace("–", "-").replace(",", ".")
    range_match = re.search(r"(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)", text)
    if range_match:
        low = float(range_match.group(1))
        high = float(range_match.group(2))
        return (low + high) / 2.0
    num_match = re.search(r"\d+(?:\.\d+)?", text)
    if num_match:
        return float(num_match.group(0))
    return None


def _estimate_drill_duration_minutes(drill: dict[str, Any]) -> tuple[int, bool]:
    """Estimate realistic drill duration in minutes from sets, reps, rest, and drill character.

    Returns (estimated_minutes, used_fallback).
    """
    sets_val = _parse_numeric_or_range(drill.get("sets"))
    reps_raw = str(drill.get("repetitions") or "").casefold()
    reps_val = _parse_numeric_or_range(reps_raw)
    category = str(drill.get("category") or "")
    cat_cf = category.casefold()

    if sets_val is None or sets_val <= 0:
        sets_val = 3.0
        fallback_used = True
    else:
        fallback_used = False

    rest_sec = 30.0
    if cat_cf in {"wyskok i przygotowanie atletyczne", "szybkość i zwinność"}:
        rest_sec = 60.0
    elif cat_cf in {"sytuacje meczowe", "atakowanie obrońcy i pierwszy krok", "obrona"}:
        rest_sec = 45.0
    elif cat_cf in {"rzuty za 3 punkty", "półdystans", "catch and shoot", "rzuty po koźle", "wykończenia kontaktowe"}:
        rest_sec = 35.0
    elif cat_cf in {"rzuty wolne", "ball handling", "zmiany kierunku i tempa", "footwork", "wykończenia spod kosza", "layupy prawą i lewą ręką", "podania i podejmowanie decyzji", "mechanika i powtarzalność rzutu"}:
        rest_sec = 25.0

    side_mult = 2.0 if ("na stronę" in reps_raw or "na strone" in reps_raw) else 1.0
    work_per_set_sec: Optional[float] = None

    if "minut" in reps_raw and reps_val is not None:
        work_per_set_sec = reps_val * 60.0
    elif reps_val is not None:
        if re.search(r"\b\d+(?:\.\d+)?\s*m\b", reps_raw):
            work_per_set_sec = max(20.0, reps_val * 1.5 * side_mult)
        elif "przebieg" in reps_raw or "przejazd" in reps_raw:
            work_per_set_sec = max(15.0, reps_val * 15.0 * side_mult)
        elif "akcj" in reps_raw or "wejści" in reps_raw or "wejsc" in reps_raw:
            work_per_set_sec = max(25.0, reps_val * 14.0 * side_mult)
        elif "wyskok" in reps_raw or "skok" in reps_raw:
            work_per_set_sec = max(12.0, reps_val * 8.0 * side_mult)
        elif "poda" in reps_raw:
            work_per_set_sec = max(20.0, reps_val * 4.0 * side_mult)
        elif "zmian" in reps_raw or "przerzut" in reps_raw:
            work_per_set_sec = max(20.0, reps_val * 1.2 * side_mult)
        elif "przesunię" in reps_raw or "reakcj" in reps_raw or "powtórz" in reps_raw:
            work_per_set_sec = max(20.0, reps_val * 5.0 * side_mult)
        elif "rzut" in reps_raw or "layup" in reps_raw or "wykończ" in reps_raw or "trafie" in reps_raw:
            if cat_cf == "rzuty wolne":
                sec_per_rep = 12.0
            elif cat_cf in {"wykończenia spod kosza", "layupy prawą i lewą ręką"}:
                sec_per_rep = 4.5 if "mikan" in str(drill.get("id") or "").casefold() else 8.0
            elif cat_cf == "wykończenia kontaktowe":
                sec_per_rep = 10.0
            else:
                sec_per_rep = 12.0
            work_per_set_sec = max(25.0, reps_val * sec_per_rep * side_mult)
        else:
            work_per_set_sec = max(20.0, reps_val * 5.0 * side_mult)
            fallback_used = True
    else:
        fallback_used = True
        cat_defaults = {
            "rzuty wolne": 50.0,
            "ball handling": 35.0,
            "szybkość i zwinność": 25.0,
            "wyskok i przygotowanie atletyczne": 20.0,
        }
        work_per_set_sec = cat_defaults.get(cat_cf, 55.0)

    total_sec = sets_val * work_per_set_sec + max(0.0, sets_val - 1.0) * rest_sec
    est_min = int(round(total_sec / 60.0))
    if fallback_used and est_min <= 0:
        est_min = int(_parse_numeric_or_range(drill.get("duration")) or 8)
    est_min = max(3, min(25, est_min))
    return est_min, fallback_used


def _session_time_budget(target_minutes: int, *, is_micro: bool = False) -> dict[str, int]:
    """Split target session duration into warmup, drill budget, and cooldown."""
    target = max(10, int(target_minutes))
    if is_micro:
        warmup = 1 if target >= 12 else 0
        cooldown = 1 if target >= 12 else 0
    elif target <= 20:
        warmup = 2
        cooldown = 1
    elif target <= 35:
        warmup = 4
        cooldown = 3
    elif target <= 50:
        warmup = 5
        cooldown = 4
    else:
        warmup = 7
        cooldown = 4
    drill_budget = max(4, target - warmup - cooldown)
    return {
        "target_minutes": target,
        "warmup_minutes": warmup,
        "cooldown_minutes": cooldown,
        "drill_budget_minutes": drill_budget,
    }


def _compute_session_time_breakdown(
    drills: list[dict[str, Any]],
    *,
    warmup_minutes: int,
    cooldown_minutes: int,
    target_minutes: int,
    hard_cap_minutes: Optional[int] = None,
) -> dict[str, Any]:
    """Single source of truth for session time breakdown and total duration."""
    if not drills:
        return {
            "warmup_minutes": 0,
            "drills_minutes": 0,
            "transitions_minutes": 0,
            "cooldown_minutes": 0,
            "total_estimated_minutes": 0,
            "target_minutes": int(target_minutes),
            "is_estimate": True,
        }
    drills_min = sum(max(1, int(d.get("estimated_duration_minutes") or 5)) for d in drills if isinstance(d, dict))
    trans_unit = 1.0 if int(target_minutes) <= 25 else 1.5
    transitions_min = int(round(max(0, len(drills) - 1) * trans_unit))
    w_min = max(0, int(warmup_minutes))
    c_min = max(0, int(cooldown_minutes))
    if hard_cap_minutes is not None:
        rem = max(0, int(hard_cap_minutes) - drills_min - transitions_min)
        if (w_min + c_min) > rem:
            w_min = min(w_min, max(0, rem - min(c_min, rem // 2)))
            c_min = min(c_min, max(0, rem - w_min))
    total = w_min + drills_min + transitions_min + c_min
    return {
        "warmup_minutes": w_min,
        "drills_minutes": drills_min,
        "transitions_minutes": transitions_min,
        "cooldown_minutes": c_min,
        "total_estimated_minutes": total,
        "target_minutes": int(target_minutes),
        "is_estimate": True,
    }


def _drill_compatible_with_participants(drill: dict[str, Any], participants_count: int) -> bool:
    """Return True if the drill can be executed with the given participant count (1..5+)."""
    count = max(1, int(participants_count or 1))
    mode = str(drill.get("participant_mode") or "unknown").casefold()
    min_req = int(drill.get("min_participants") or 1)
    if mode in {"solo", "solo_or_partner"}:
        return count >= 1
    if mode == "partner":
        return count >= max(2, min_req)
    if mode == "group":
        return count >= max(3, min_req)
    # Unknown / unclassified drill: conservative check on equipment/execution
    eq_text = " ".join(str(x).casefold() for x in (drill.get("equipment") or []))
    if count < 2 and ("partner" in eq_text or "obrońca" in eq_text or "obronca" in eq_text):
        return False
    return count >= min_req


def _normalize_day_participants(day_participants: Optional[dict[str, Any]]) -> dict[str, int]:
    """Normalize per-day participant count map (weekday PL -> 1..5)."""
    if not isinstance(day_participants, dict):
        return {}
    normalized: dict[str, int] = {}
    for raw_day, raw_count in day_participants.items():
        wd = _normalize_weekday_pl(raw_day)
        if not wd or raw_count is None:
            continue
        try:
            cnt = int(raw_count)
        except (TypeError, ValueError):
            continue
        normalized[wd] = max(1, min(5, cnt))
    return normalized


def _format_drill_entry(
    d: dict[str, Any],
    *,
    difficulty_bias: str = "standard",
    participants_count: int = 1,
    selection_reason: str = "",
) -> dict[str, Any]:
    """Format a catalog drill into a plan drill entry with realistic estimated duration."""
    target_pct = d.get("target_pct")
    measurement = str(d.get("measurement") or "wg schematu drilla").strip()
    sets_str = str(d.get("sets") or "").strip()
    reps_str = str(d.get("repetitions") or "").strip()
    if target_pct is not None:
        target_criteria = f"Cel kontrolny: min. {target_pct}% ({measurement})"
    elif sets_str and reps_str:
        target_criteria = f"Warunek ukończenia: {sets_str}, {reps_str} ({measurement})"
    else:
        target_criteria = f"Pomiar: {measurement}"
    variant_notes: list[str] = []
    if difficulty_bias == "easier" and d.get("easier_variant"):
        variant_notes.append(f"Wariant łatwiejszy: {d['easier_variant']}")
    elif difficulty_bias == "harder" and d.get("harder_variant"):
        variant_notes.append(f"Wariant trudniejszy: {d['harder_variant']}")

    p_mode = str(d.get("participant_mode") or "unknown")
    solo_variant = str(d.get("solo_variant") or "").strip()
    participant_variant_applied = "standard"
    if p_mode == "solo_or_partner":
        if participants_count <= 1 and solo_variant:
            participant_variant_applied = "solo"
            variant_notes.insert(0, solo_variant)
        elif participants_count >= 2:
            participant_variant_applied = "partner"
    elif p_mode == "solo":
        participant_variant_applied = "solo"
    elif p_mode == "partner":
        participant_variant_applied = "partner"
    elif p_mode == "group":
        participant_variant_applied = "group"

    est_min, used_fallback = _estimate_drill_duration_minutes(d)
    return {
        "drill_id": d["id"],
        "name": d["name"],
        "category": d["category"],
        "level": d["level"],
        "sets": d["sets"],
        "repetitions": d["repetitions"],
        "duration": f"~{est_min} min (szac.)",
        "estimated_duration_minutes": est_min,
        "duration_is_estimate": True,
        "duration_estimation_basis": "fallback" if used_fallback else "sets_reps_rest",
        "participant_mode": p_mode,
        "min_participants": int(d.get("min_participants") or 1),
        "recommended_participants": d.get("recommended_participants") or "",
        "participant_variant_applied": participant_variant_applied,
        "measurement": d["measurement"],
        "result_type": d["result_type"],
        "target_pct": target_pct,
        "target_criteria": target_criteria,
        "expected_outcome": d["goal"],
        "progression_rule": d["progression"],
        "variant_note": " ".join(variant_notes).strip(),
        "location_hint": d["location"],
        "selection_reason": selection_reason,
    }


def _pick_drills_for_skill(
    *,
    skill_key: str,
    condition: str,
    catalog: list[dict[str, Any]],
    max_drills: int,
    difficulty_bias: str = "standard",
    exclude_ids: Optional[set[str]] = None,
    participants_count: int = 1,
    selection_reason: str = "",
    prefer_longer: bool = False,
) -> list[dict[str, Any]]:
    """Select concrete canonical drills matching skill categories, training condition, and participant count."""
    norm_key = _normalize_skill_key(skill_key) or skill_key
    if norm_key not in _SKILL_META:
        return []
    cats = set(_SKILL_META[norm_key]["categories"])
    excluded = exclude_ids or set()
    candidates = [
        d for d in catalog
        if d.get("category") in cats
        and d.get("id") not in excluded
        and _drill_compatible_with_participants(d, participants_count)
    ]
    compatible = [d for d in candidates if _drill_compatible_with_condition(d, condition)]
    if condition in {"dom", "boisko"}:
        pool = compatible
    else:
        pool = compatible if compatible else candidates

    level_order = {
        "easier": {LEVEL_BEGINNER: 0, LEVEL_INTERMEDIATE: 1, LEVEL_ADVANCED: 2},
        "standard": {LEVEL_INTERMEDIATE: 0, LEVEL_BEGINNER: 1, LEVEL_ADVANCED: 2},
        "harder": {LEVEL_ADVANCED: 0, LEVEL_INTERMEDIATE: 1, LEVEL_BEGINNER: 2},
    }.get(difficulty_bias, {LEVEL_INTERMEDIATE: 0, LEVEL_BEGINNER: 1, LEVEL_ADVANCED: 2})

    if prefer_longer:
        pool.sort(key=lambda d: (
            0 if _estimate_drill_duration_minutes(d)[0] >= 5 else 1,
            level_order.get(d.get("level", LEVEL_INTERMEDIATE), 1),
            -_estimate_drill_duration_minutes(d)[0],
            str(d.get("id") or ""),
        ))
    else:
        pool.sort(key=lambda d: (level_order.get(d.get("level", LEVEL_INTERMEDIATE), 1), str(d.get("id") or "")))
    return [
        _format_drill_entry(
            d,
            difficulty_bias=difficulty_bias,
            participants_count=participants_count,
            selection_reason=selection_reason,
        )
        for d in pool[:max_drills]
    ]


def _build_ranked_skill_pool(
    priorities: list[dict[str, Any]],
    priority_profile: Optional[list[dict[str, Any]]],
) -> list[str]:
    """Build an ordered list of relevant skill keys (top priorities + other >=5 priorities)."""
    ordered: list[str] = []
    for p in priorities:
        sk = _normalize_skill_key(p.get("skill_key"))
        if sk and sk not in ordered:
            ordered.append(sk)

    if isinstance(priority_profile, list) and priority_profile:
        extra = sorted(
            priority_profile,
            key=lambda e: (
                0 if e.get("is_manual_override") else 1,
                -int(e.get("effective_priority") or 0),
                -int(e.get("recommended_priority") or 0),
                str(e.get("skill_key") or ""),
            ),
        )
        for entry in extra:
            sk = _normalize_skill_key(entry.get("skill_key"))
            eff = int(entry.get("effective_priority") or 5)
            if sk and sk not in ordered and eff >= 6:
                ordered.append(sk)

    return ordered or ["three_point", "ball_handling", "finishing"]


def _resolve_difficulty_bias(user: UserDB, bball_profile: dict[str, Any]) -> str:
    """Resolve drill difficulty bias from basketball/training experience."""
    raw = str(
        bball_profile.get("skill_level")
        or bball_profile.get("experience")
        or user.training_experience
        or "intermediate"
    ).casefold()
    if any(tok in raw for tok in ("begin", "począt", "poczat", "novice", "rookie")):
        return "easier"
    if any(tok in raw for tok in ("adv", "zaaw", "pro", "elite")):
        return "harder"
    return "standard"


def _derive_session_title(
    drills: list[dict[str, Any]],
    *,
    fallback_skill: str,
    priority_scores: Optional[dict[str, int]] = None,
) -> str:
    """Derive a session title from the actual selected drills so title always matches content."""
    if not drills:
        label = (_SKILL_META.get(fallback_skill) or {}).get("label") or "Rozwój indywidualny"
        return f"Sesja indywidualna: {label}"

    minutes_by_skill: dict[str, int] = {}
    counts_by_skill: dict[str, int] = {}
    for d in drills:
        if not isinstance(d, dict):
            continue
        est = max(1, int(d.get("estimated_duration_minutes") or 5))
        matched = _skill_keys_for_category(d.get("category"))
        for sk in matched:
            minutes_by_skill[sk] = minutes_by_skill.get(sk, 0) + est
            counts_by_skill[sk] = counts_by_skill.get(sk, 0) + 1

    if not minutes_by_skill:
        label = (_SKILL_META.get(fallback_skill) or {}).get("label") or "Rozwój indywidualny"
        return f"Sesja indywidualna: {label}"

    scores = priority_scores or {}
    ranked = sorted(
        minutes_by_skill.keys(),
        key=lambda sk: (
            -minutes_by_skill[sk],
            -counts_by_skill.get(sk, 0),
            -int(scores.get(sk, 5)),
            0 if sk == fallback_skill else 1,
            sk,
        ),
    )
    total_min = sum(minutes_by_skill.values())
    dom_sk = ranked[0]
    dom_label = (_SKILL_META.get(dom_sk) or {}).get("label") or dom_sk
    if len(ranked) >= 2 and total_min > 0 and (minutes_by_skill[dom_sk] / total_min) < 0.55:
        sec_sk = ranked[1]
        sec_label = (_SKILL_META.get(sec_sk) or {}).get("label") or sec_sk
        return f"Sesja indywidualna: {dom_label} + {sec_label}"
    return f"Sesja indywidualna: {dom_label}"


def _build_cycle_priority_plan(
    *,
    horizon_weeks: int,
    weekly_schedule: list[dict[str, Any]],
    priority_profile: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Build a deterministic week-by-week priority rotation plan across the 4-8 week cycle."""
    week1_skills: list[str] = []
    for act in weekly_schedule:
        if not isinstance(act, dict):
            continue
        for d in (act.get("drills") or []):
            if not isinstance(d, dict):
                continue
            for sk in _skill_keys_for_category(d.get("category")):
                if sk not in week1_skills:
                    week1_skills.append(sk)

    high_pool = [
        str(e["skill_key"])
        for e in sorted(
            priority_profile,
            key=lambda x: (-int(x.get("effective_priority") or 0), str(x.get("skill_key") or "")),
        )
        if int(e.get("effective_priority") or 0) >= 6 and int(e.get("available_drills_count") or 0) > 0
    ]
    medium_pool = [
        str(e["skill_key"])
        for e in sorted(
            priority_profile,
            key=lambda x: (-int(x.get("effective_priority") or 0), str(x.get("skill_key") or "")),
        )
        if int(e.get("effective_priority") or 0) == 5 and int(e.get("available_drills_count") or 0) > 0
    ]

    weeks_plan: list[dict[str, Any]] = []
    for wk in range(1, max(1, int(horizon_weeks)) + 1):
        if wk == 1:
            focus_skills = list(week1_skills)
        else:
            focus_skills = list(high_pool[:4])
            if medium_pool:
                rot_med = medium_pool[(wk - 2) % len(medium_pool)]
                if rot_med not in focus_skills:
                    focus_skills.append(rot_med)
            if len(high_pool) > 4:
                rot_high = high_pool[4 + ((wk - 2) % (len(high_pool) - 4))]
                if rot_high not in focus_skills:
                    focus_skills.append(rot_high)
        weeks_plan.append({
            "week": wk,
            "focus_skill_keys": focus_skills,
            "focus_labels": [(_SKILL_META.get(sk) or {}).get("label") or sk for sk in focus_skills],
        })
    return weeks_plan


def _select_session_drills(
    *,
    ranked_skills: list[str],
    primary_idx: int,
    target_minutes: int,
    day_cond: str,
    catalog: list[dict[str, Any]],
    difficulty_bias: str,
    used_drill_ids: set[str],
    participants_count: int = 1,
    is_micro: bool = False,
    is_pre_game: bool = False,
    priority_scores: Optional[dict[str, int]] = None,
    hard_max_minutes: Optional[int] = None,
    max_drills_override: Optional[int] = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Dynamically select drills weighted by priority ratings to fit strictly within the session time window."""
    hard_cap = max(10, int(hard_max_minutes if hard_max_minutes is not None else target_minutes))
    effective_target = min(int(target_minutes), hard_cap)
    budget = _session_time_budget(effective_target, is_micro=is_micro)
    transition_per_drill = 1.0 if effective_target <= 25 else 1.5

    if max_drills_override is not None:
        max_drills = max(1, int(max_drills_override))
    elif is_micro:
        max_drills = 2
    elif is_pre_game:
        max_drills = 3
    elif effective_target <= 25:
        max_drills = 2
    elif effective_target <= 40:
        max_drills = 4
    elif effective_target <= 55:
        max_drills = 6
    else:
        max_drills = 7

    comfort_fill_target = int(round(effective_target * 0.85))

    if is_pre_game:
        eligible_skills = [s for s in ranked_skills if s in {"free_throw", "three_point", "midrange", "pullup"}]
        if not eligible_skills:
            eligible_skills = ["free_throw"]
    else:
        eligible_skills = list(ranked_skills) or ["three_point", "ball_handling", "finishing"]

    n_skills = len(eligible_skills)
    rotated_skills = [eligible_skills[(primary_idx + offset) % n_skills] for offset in range(n_skills)]
    top_focus_skills = rotated_skills[:min(3, len(rotated_skills))]

    # When 2+ participants are available, prioritize high-priority partner/group skills (e.g. decision_pressure)
    if participants_count >= 2 and not is_micro and not is_pre_game and priority_scores:
        for sk in rotated_skills:
            if int(priority_scores.get(sk) or 0) >= 6 and sk not in top_focus_skills:
                sk_cats = set((_SKILL_META.get(sk) or {}).get("categories") or ())
                has_partner_only = any(
                    d.get("category") in sk_cats and int(d.get("min_participants") or 1) >= 2
                    for d in catalog
                )
                if has_partner_only:
                    top_focus_skills.insert(min(1, len(top_focus_skills)), sk)
                    break

    selected: list[dict[str, Any]] = []
    selected_ids: set[str] = set()
    drills_minutes = 0
    warmup_min = budget["warmup_minutes"]
    cooldown_min = budget["cooldown_minutes"]

    def _can_fit(candidate: dict[str, Any], allow_empty_force: bool) -> bool:
        if len(selected) >= max_drills:
            return False
        est = int(candidate["estimated_duration_minutes"])
        next_count = len(selected) + 1
        next_trans = int(round(max(0, next_count - 1) * transition_per_drill))
        total_with_cand = warmup_min + drills_minutes + est + next_trans + cooldown_min
        if total_with_cand <= hard_cap:
            return True
        if allow_empty_force and not selected and est <= hard_cap:
            return True
        return False

    # Pass 1: Cover top 3 priorities first; Pass 2: Deepen top 2 priorities; Pass 3: Remaining skills within cap
    pass_schedules = (
        [rotated_skills]
        if is_micro
        else ([rotated_skills, rotated_skills] if is_pre_game else [top_focus_skills, top_focus_skills[:2], rotated_skills])
    )
    scores_map = priority_scores or {}
    eff_bias = "easier" if (is_micro or is_pre_game) else difficulty_bias
    bias_label = {"easier": "początkujący / oszczędzający", "harder": "zaawansowany", "standard": "średniozaawansowany"}.get(eff_bias, "standardowy")

    for pass_idx, pass_skills in enumerate(pass_schedules):
        if len(selected) >= max_drills:
            break
        cur_trans = int(round(max(0, len(selected) - 1) * transition_per_drill))
        if pass_idx >= 1 and (warmup_min + drills_minutes + cur_trans + cooldown_min) >= comfort_fill_target:
            break
        added_in_pass = False
        for sk in pass_skills:
            if len(selected) >= max_drills:
                break
            cur_trans = int(round(max(0, len(selected) - 1) * transition_per_drill))
            if pass_idx >= 1 and (warmup_min + drills_minutes + cur_trans + cooldown_min) >= comfort_fill_target:
                break
            sk_label = (_SKILL_META.get(sk) or {}).get("label") or sk
            sk_score = scores_map.get(sk)
            prio_txt = f"Priorytet {sk_label} ({sk_score}/10)" if sk_score is not None else f"Obszar: {sk_label}"
            mode_txt = "mikropraca przed/po treningu" if is_micro else ("aktywacja przedmeczowa" if is_pre_game else f"warunki: {day_cond}")
            sel_reason = f"{prio_txt} · poziom {bias_label} · {mode_txt} · {participants_count} os."

            candidates = _pick_drills_for_skill(
                skill_key=sk,
                condition=day_cond,
                catalog=catalog,
                max_drills=4,
                difficulty_bias=eff_bias,
                exclude_ids=used_drill_ids | selected_ids,
                participants_count=participants_count,
                selection_reason=sel_reason,
                prefer_longer=(effective_target >= 45 and not is_micro and not is_pre_game),
            )
            if not candidates and pass_idx == 0 and not selected:
                candidates = _pick_drills_for_skill(
                    skill_key=sk,
                    condition=day_cond,
                    catalog=catalog,
                    max_drills=2,
                    difficulty_bias=eff_bias,
                    exclude_ids=selected_ids,
                    participants_count=participants_count,
                    selection_reason=sel_reason,
                    prefer_longer=(effective_target >= 45 and not is_micro and not is_pre_game),
                )

            picked_for_skill = None
            for cand in candidates:
                if _can_fit(cand, allow_empty_force=(not selected)):
                    picked_for_skill = cand
                    break
            if picked_for_skill is not None:
                selected.append(picked_for_skill)
                selected_ids.add(picked_for_skill["drill_id"])
                drills_minutes += int(picked_for_skill["estimated_duration_minutes"])
                added_in_pass = True
        if not added_in_pass and pass_idx >= 1:
            break

    time_breakdown = _compute_session_time_breakdown(
        selected,
        warmup_minutes=warmup_min,
        cooldown_minutes=cooldown_min,
        target_minutes=hard_cap,
        hard_cap_minutes=hard_cap,
    )
    return selected, time_breakdown


_VALID_DAY_MODES = {"individual", "team_practice", "pre_post_micro", "five_on_five", "rest"}


def _normalize_day_activities(
    day_activities: Optional[dict[str, Any]],
    *,
    team_days: set[str],
    team_windows: dict[str, Any],
    game_by_day: dict[str, dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    """Validate and normalize per-day multi-activity schedules with strict time-collision checks."""
    if not isinstance(day_activities, dict):
        return {}

    normalized: dict[str, list[dict[str, Any]]] = {}
    for raw_day, raw_items in day_activities.items():
        wd = _normalize_weekday_pl(raw_day)
        if not wd or not isinstance(raw_items, list) or not raw_items:
            continue

        parsed_items: list[dict[str, Any]] = []
        for raw_item in raw_items:
            if not isinstance(raw_item, dict):
                raw_item = raw_item.model_dump() if hasattr(raw_item, "model_dump") else {}
            mode = str(raw_item.get("mode") or "").strip()
            if mode not in _VALID_DAY_MODES:
                raise ValueError(f"Nieznany typ aktywności '{mode}' w dniu {wd}.")
            start_raw = str(raw_item.get("start") or "").strip()
            end_raw = str(raw_item.get("end") or "").strip()
            title_raw = str(raw_item.get("title") or "").strip()[:120]

            win: Optional[dict[str, str]] = None
            dur_override: Optional[int] = None
            if start_raw or end_raw:
                s_min = _parse_time_minutes(start_raw)
                e_min = _parse_time_minutes(end_raw)
                if s_min is None or e_min is None or e_min <= s_min:
                    raise ValueError(
                        f"Nieprawidłowe godziny w dniu {wd} ({start_raw or '?'}–{end_raw or '?'}). Użyj formatu HH:MM z godziną końca późniejszą niż start."
                    )
                win = {"start": f"{s_min // 60:02d}:{s_min % 60:02d}", "end": f"{e_min // 60:02d}:{e_min % 60:02d}"}
                dur_override = e_min - s_min

            raw_pc = raw_item.get("participants_count")
            part_count: Optional[int] = None
            if raw_pc is not None and mode in {"individual", "pre_post_micro"}:
                try:
                    part_count = max(1, min(5, int(raw_pc)))
                except (TypeError, ValueError):
                    part_count = None

            parsed_items.append({
                "mode": mode,
                "time_window": win,
                "duration_override": dur_override,
                "title": title_raw,
                "participants_count": part_count,
                "_sort_start": _parse_time_minutes(win["start"]) if win else 24 * 60,
            })

        non_rest = [it for it in parsed_items if it["mode"] != "rest"]
        if len(non_rest) > 1:
            for idx_a in range(len(non_rest)):
                a = non_rest[idx_a]
                if a["time_window"] is None and a["mode"] != "pre_post_micro":
                    raise ValueError(
                        f"W dniu {wd} zaplanowano wiele aktywności — podaj osobne godziny (HH:MM) dla każdej z nich, aby wykluczyć kolizję."
                    )
                for idx_b in range(idx_a + 1, len(non_rest)):
                    b = non_rest[idx_b]
                    if b["time_window"] is None and b["mode"] != "pre_post_micro":
                        raise ValueError(
                            f"W dniu {wd} zaplanowano wiele aktywności — podaj osobne godziny (HH:MM) dla każdej z nich, aby wykluczyć kolizję."
                        )
                    if a["time_window"] and b["time_window"] and _windows_overlap(a["time_window"], b["time_window"]):
                        raise ValueError(
                            f"Kolizja czasowa w dniu {wd}: {a['time_window']['start']}–{a['time_window']['end']} nakłada się na {b['time_window']['start']}–{b['time_window']['end']}."
                        )

        # Check collisions against club team practice window (when not explicitly overridden as team_practice/pre_post_micro)
        has_explicit_team = any(it["mode"] == "team_practice" for it in non_rest)
        club_win = team_windows.get(wd) if (wd in team_days and not has_explicit_team) else None
        if isinstance(club_win, dict) and club_win.get("start") and club_win.get("end"):
            for it in non_rest:
                if it["mode"] in {"individual", "five_on_five"} and _windows_overlap(club_win, it["time_window"]):
                    raise ValueError(
                        f"Kolizja z treningiem drużynowym w dniu {wd} ({club_win['start']}–{club_win['end']}). Wybierz inne godziny lub tryb przed/po treningu."
                    )

        # Check collisions against scheduled game on the same day
        game_info = game_by_day.get(wd)
        if game_info and non_rest:
            g_win = game_info.get("time_window")
            for it in non_rest:
                if _windows_overlap(g_win, it["time_window"]):
                    g_label = f"{g_win['start']}–{g_win['end']}" if isinstance(g_win, dict) else "dzień meczowy"
                    raise ValueError(
                        f"Kolizja z meczem w dniu {wd} ({g_label}). Wybierz inne godziny poza oknem meczu."
                    )

        parsed_items.sort(key=lambda it: it["_sort_start"])
        normalized[wd] = parsed_items

    return normalized


def _build_weekly_schedule(
    *,
    priorities: list[dict[str, Any]],
    priority_profile: Optional[list[dict[str, Any]]] = None,
    availability: dict[str, Any],
    team_days: list[str],
    team_schedule: dict[str, Any],
    upcoming_games: list[BasketballGameDB],
    conditions: list[str],
    recovery: dict[str, Any],
    catalog: list[dict[str, Any]],
    user_age: Optional[int],
    day_modes: Optional[dict[str, str]] = None,
    day_activities: Optional[dict[str, Any]] = None,
    day_participants: Optional[dict[str, int]] = None,
    difficulty_bias: str = "standard",
    volume_multiplier: float = 1.0,
    today: date,
) -> list[dict[str, Any]]:
    """Build a 7-day weekly schedule respecting team practices, 5v5, games, availability, conditions, and recovery."""
    avail_days_raw = availability.get("days") or []
    avail_days = [d for d in (_normalize_weekday_pl(x) for x in avail_days_raw) if d]
    avail_windows = availability.get("windows") or {}
    session_dur = int(availability.get("session_duration_minutes") or 45)
    normalized_day_modes: dict[str, str] = {}
    if isinstance(day_modes, dict):
        for raw_d, mode in day_modes.items():
            wd = _normalize_weekday_pl(raw_d)
            if wd and mode in {"individual", "team_practice", "pre_post_micro", "five_on_five", "rest"}:
                normalized_day_modes[wd] = mode

    # Apply recovery volume constraint & youth safety cap (16 yo)
    constraint = recovery.get("constraint") or "none"
    if constraint == "reduce_volume_50":
        volume_multiplier = min(volume_multiplier, 0.55)
    elif constraint == "reduce_volume_25":
        volume_multiplier = min(volume_multiplier, 0.75)

    if user_age is not None and user_age <= 17:
        session_dur = min(session_dur, 55)

    team_day_set = {d for d in (_normalize_weekday_pl(x) for x in team_days) if d}
    team_windows = team_schedule.get("windows") or {}

    # Map upcoming games in the next 7 days to weekdays
    game_by_day: dict[str, dict[str, Any]] = {}
    pre_game_days: set[str] = set()
    post_game_days: set[str] = set()
    for g in upcoming_games:
        g_date = g.game_date.date()
        delta = (g_date - today).days
        if 0 <= delta <= 6:
            wd = WEEKDAYS_PL[g_date.weekday()]
            g_start_min = g.game_date.hour * 60 + g.game_date.minute
            g_win = (
                {"start": f"{g.game_date.hour:02d}:{g.game_date.minute:02d}", "end": f"{min(23, g.game_date.hour + 2):02d}:{g.game_date.minute:02d}"}
                if g_start_min > 0
                else None
            )
            game_by_day[wd] = {
                "game_id": g.id,
                "opponent": g.opponent,
                "date": g_date.isoformat(),
                "venue": g.venue,
                "time_window": g_win,
            }
            pre_wd = WEEKDAYS_PL[(g_date - timedelta(days=1)).weekday()]
            post_wd = WEEKDAYS_PL[(g_date + timedelta(days=1)).weekday()]
            pre_game_days.add(pre_wd)
            post_game_days.add(post_wd)

    normalized_day_activities = _normalize_day_activities(
        day_activities,
        team_days=team_day_set,
        team_windows=team_windows,
        game_by_day=game_by_day,
    )
    normalized_day_participants = _normalize_day_participants(day_participants)

    # Determine primary condition for individual sessions
    court_cond = "hala" if "hala" in conditions else ("boisko" if "boisko" in conditions else "dom")
    home_cond = "dom" if "dom" in conditions else court_cond

    has_explicit_day_activities = bool(normalized_day_activities)

    # When the wizard/user explicitly provides day_activities, it takes precedence over Profile availability.days.
    # day_modes alone only overrides the specific days it mentions.
    if has_explicit_day_activities:
        avail_days = []
    elif not avail_days:
        avail_days = [
            d for d in WEEKDAYS_PL
            if d not in team_day_set and d not in game_by_day and d not in post_game_days and normalized_day_modes.get(d) not in {"five_on_five", "team_practice", "rest"}
        ][:3]
        if not avail_days:
            avail_days = [d for d in WEEKDAYS_PL if d not in game_by_day and normalized_day_modes.get(d) not in {"five_on_five", "team_practice", "rest"}][:2]

    skill_cycle = _build_ranked_skill_pool(priorities, priority_profile)
    priority_scores: dict[str, int] = {}
    if isinstance(priority_profile, list):
        for pe in priority_profile:
            sk_n = _normalize_skill_key(pe.get("skill_key"))
            if sk_n:
                priority_scores[sk_n] = int(pe.get("effective_priority") or 5)
    for pr in priorities:
        sk_n = _normalize_skill_key(pr.get("skill_key"))
        if sk_n and sk_n not in priority_scores:
            priority_scores[sk_n] = int(pr.get("effective_priority") or pr.get("recommended_priority") or 7)

    explicit_team_days = {
        d for d, acts in normalized_day_activities.items()
        if any(a.get("mode") == "team_practice" for a in acts)
    }
    weekly_team_load = len(team_day_set | explicit_team_days) + len(game_by_day)
    if weekly_team_load >= 4 and constraint == "none":
        volume_multiplier = min(volume_multiplier, 0.85)

    skill_idx = 0
    used_drill_ids: set[str] = set()
    schedule: list[dict[str, Any]] = []
    intentions_5v5 = _five_on_five_intentions(priorities)

    for day in WEEKDAYS_PL:
        explicit_mode = normalized_day_modes.get(day)
        is_team = day in team_day_set or explicit_mode == "team_practice"
        game_info = game_by_day.get(day)
        is_pre_game = day in pre_game_days
        is_post_game = day in post_game_days
        is_avail = (
            explicit_mode in {"individual", "pre_post_micro"}
            if has_explicit_day_activities
            else (day in avail_days or explicit_mode in {"individual", "pre_post_micro"})
        )

        custom_list = normalized_day_activities.get(day)
        if custom_list:
            day_entries: list[dict[str, Any]] = []
            has_explicit_team_in_day = any(a["mode"] == "team_practice" for a in custom_list)
            has_micro_in_day = any(a["mode"] == "pre_post_micro" for a in custom_list)
            resolved_team_win = None
            for a in custom_list:
                if a["mode"] == "team_practice":
                    resolved_team_win = a["time_window"] or team_windows.get(day)
                    break
            if resolved_team_win is None and not has_explicit_team_in_day and has_micro_in_day:
                if is_team:
                    resolved_team_win = team_windows.get(day)
                else:
                    for a in custom_list:
                        if a["mode"] == "pre_post_micro" and isinstance(a.get("time_window"), dict) and (a.get("duration_override") or 0) > 15:
                            resolved_team_win = a["time_window"]
                            break
                if is_team or resolved_team_win is not None:
                    t_dur = 90
                    if isinstance(resolved_team_win, dict):
                        s_t = _parse_time_minutes(resolved_team_win.get("start"))
                        e_t = _parse_time_minutes(resolved_team_win.get("end"))
                        if s_t is not None and e_t is not None and e_t > s_t:
                            t_dur = e_t - s_t
                    day_entries.append({
                        "day": day,
                        "activity_type": "team_practice",
                        "title": "Trening drużynowy",
                        "location_type": court_cond,
                        "time_window": resolved_team_win,
                        "duration_minutes": t_dur,
                        "team_practice_window": resolved_team_win,
                        "drills": [],
                        "notes": "Trening prowadzony przez trenera — bez narzuconych drillów indywidualnych.",
                    })

            for act in custom_list:
                mode = act["mode"]
                win = act["time_window"]
                dur_override = act["duration_override"]
                custom_title = act["title"]

                if mode == "team_practice":
                    t_win = win or team_windows.get(day)
                    t_dur = dur_override or 90
                    if dur_override is None and isinstance(t_win, dict):
                        s_t = _parse_time_minutes(t_win.get("start"))
                        e_t = _parse_time_minutes(t_win.get("end"))
                        if s_t is not None and e_t is not None and e_t > s_t:
                            t_dur = e_t - s_t
                    day_entries.append({
                        "day": day,
                        "activity_type": "team_practice",
                        "title": custom_title or "Trening drużynowy",
                        "location_type": court_cond,
                        "time_window": t_win,
                        "duration_minutes": t_dur,
                        "team_practice_window": t_win,
                        "drills": [],
                        "notes": "Trening prowadzony przez trenera — bez narzuconych drillów indywidualnych.",
                    })
                elif mode == "five_on_five":
                    day_entries.append({
                        "day": day,
                        "activity_type": "five_on_five",
                        "title": custom_title or "Gra 5 na 5 / sparing",
                        "location_type": court_cond,
                        "time_window": win,
                        "duration_minutes": dur_override or 60,
                        "team_practice_window": team_windows.get(day) if is_team else None,
                        "drills": [],
                        "observation_intentions": intentions_5v5,
                        "observation_note": "",
                        "notes": "Gra zespołowa bez narzuconych drillów. Zastosuj poniższe intencje obserwacyjne; notatki i statystyki po grze są opcjonalne.",
                    })
                elif mode == "pre_post_micro":
                    micro_target = min(15, dur_override) if dur_override else 15
                    micro_win = win
                    if resolved_team_win and (micro_win is None or _windows_overlap(resolved_team_win, micro_win)):
                        t_start = _parse_time_minutes(resolved_team_win.get("start")) if isinstance(resolved_team_win, dict) else None
                        t_end = _parse_time_minutes(resolved_team_win.get("end")) if isinstance(resolved_team_win, dict) else None
                        if t_end is not None and (t_end + micro_target) <= 23 * 60 + 59:
                            micro_win = {
                                "start": f"{t_end // 60:02d}:{t_end % 60:02d}",
                                "end": f"{(t_end + micro_target) // 60:02d}:{(t_end + micro_target) % 60:02d}",
                            }
                        elif t_start is not None and t_start >= micro_target:
                            m_s = t_start - micro_target
                            micro_win = {
                                "start": f"{m_s // 60:02d}:{m_s % 60:02d}",
                                "end": f"{t_start // 60:02d}:{t_start % 60:02d}",
                            }
                    part_count = act.get("participants_count") or normalized_day_participants.get(day) or 1
                    micro_drills, micro_breakdown = _select_session_drills(
                        ranked_skills=skill_cycle,
                        primary_idx=skill_idx,
                        target_minutes=micro_target,
                        day_cond=court_cond,
                        catalog=catalog,
                        difficulty_bias="easier",
                        used_drill_ids=used_drill_ids,
                        participants_count=part_count,
                        is_micro=True,
                        priority_scores=priority_scores,
                    )
                    skill_idx += 1
                    for d in micro_drills:
                        used_drill_ids.add(d["drill_id"])
                    day_entries.append({
                        "day": day,
                        "activity_type": "pre_post_practice_micro",
                        "is_micro_practice": True,
                        "title": custom_title or "Mikropraca przed/po treningu drużynowym",
                        "location_type": court_cond,
                        "time_window": micro_win,
                        "duration_minutes": min(15, micro_breakdown["total_estimated_minutes"]) if micro_drills else 0,
                        "time_breakdown": micro_breakdown,
                        "participants_count": part_count,
                        "team_practice_window": resolved_team_win or team_windows.get(day),
                        "drills": micro_drills,
                        "notes": f"Krótka, celowa mikropraca (maks. 15 min) przed lub po treningu drużynowym. Liczba osób: {part_count}.",
                    })
                elif mode == "individual":
                    primary_skill = skill_cycle[skill_idx % len(skill_cycle)]
                    has_home_drills = any(
                        d.get("category") in set(_SKILL_META.get(primary_skill, {}).get("categories", ()))
                        and _drill_compatible_with_condition(d, "dom")
                        for d in catalog
                    )
                    day_cond = home_cond if (primary_skill in {"ball_handling", "defense"} and "dom" in conditions and has_home_drills and skill_idx % 2 == 1) else court_cond
                    part_count = act.get("participants_count") or normalized_day_participants.get(day) or 1
                    base_dur = dur_override or session_dur
                    same_day_team = is_team or has_explicit_team_in_day
                    same_day_five = any(a["mode"] == "five_on_five" for a in custom_list)
                    hard_cap = dur_override or base_dur
                    eff_dur = min(base_dur, 40) if (same_day_team and dur_override is None) else base_dur
                    if same_day_team or same_day_five:
                        eff_dur = min(hard_cap, max(20, int(round(eff_dur * 0.85))))
                    target_dur = max(15, int(round(eff_dur * volume_multiplier))) if (constraint != "none" or volume_multiplier < 1.0) else eff_dur
                    target_dur = min(target_dur, hard_cap)
                    eff_bias = ("standard" if difficulty_bias == "harder" else difficulty_bias) if (same_day_team or same_day_five) else difficulty_bias
                    drills, time_breakdown = _select_session_drills(
                        ranked_skills=skill_cycle,
                        primary_idx=skill_idx,
                        target_minutes=target_dur,
                        day_cond=day_cond,
                        catalog=catalog,
                        difficulty_bias=eff_bias,
                        used_drill_ids=used_drill_ids,
                        participants_count=part_count,
                        priority_scores=priority_scores,
                        hard_max_minutes=hard_cap,
                        max_drills_override=5 if (same_day_team or same_day_five) else None,
                    )
                    skill_idx += 1
                    for d in drills:
                        used_drill_ids.add(d["drill_id"])
                    day_entries.append({
                        "day": day,
                        "activity_type": "individual_basketball",
                        "title": custom_title or _derive_session_title(
                            drills,
                            fallback_skill=primary_skill,
                            priority_scores=priority_scores,
                        ),
                        "location_type": day_cond,
                        "time_window": win,
                        "duration_minutes": time_breakdown["total_estimated_minutes"] if drills else 0,
                        "time_breakdown": time_breakdown,
                        "participants_count": part_count,
                        "team_practice_window": resolved_team_win or (team_windows.get(day) if is_team else None),
                        "drills": drills,
                        "notes": (
                            f"Brak pasujących drillów dla warunków: {day_cond} i liczby osób: {part_count}. Zmień lokalizację, liczbę osób lub dodaj własny drill w bibliotece."
                            if not drills
                            else (
                                "Objętość zmniejszona automatycznie z uwagi na aktualną regenerację."
                                if constraint != "none"
                                else (
                                    f"Objętość ograniczona z uwagi na sąsiadujący trening drużynowy lub sparing tego samego dnia (okno {hard_cap} min). "
                                    f"Szacowany czas: rozgrzewka ({time_breakdown['warmup_minutes']} min) + drille ({time_breakdown['drills_minutes']} min) + przejścia ({time_breakdown['transitions_minutes']} min) + zakończenie ({time_breakdown['cooldown_minutes']} min) = {time_breakdown['total_estimated_minutes']} min."
                                    if (same_day_team or same_day_five)
                                    else f"Warunki: {day_cond}. Szacowany czas obejmuje rozgrzewkę ({time_breakdown['warmup_minutes']} min), drille ({time_breakdown['drills_minutes']} min), przejścia ({time_breakdown['transitions_minutes']} min) i zakończenie ({time_breakdown['cooldown_minutes']} min)."
                                )
                            )
                        ),
                    })
                else:
                    day_entries.append({
                        "day": day,
                        "activity_type": "recovery",
                        "title": custom_title or "Odpoczynek i regeneracja",
                        "location_type": "dom",
                        "time_window": win,
                        "duration_minutes": dur_override or 0,
                        "team_practice_window": None,
                        "drills": [],
                        "notes": "Dzień odpoczynku i regeneracji.",
                    })

            if game_info:
                day_entries.append({
                    "day": day,
                    "activity_type": "game",
                    "game_id": game_info.get("game_id"),
                    "scheduled_date": game_info.get("date"),
                    "title": f"Mecz vs {game_info['opponent']}",
                    "location_type": "mecz",
                    "time_window": game_info.get("time_window"),
                    "duration_minutes": 90,
                    "team_practice_window": team_windows.get(day),
                    "drills": [],
                    "observation_intentions": intentions_5v5[:2],
                    "notes": "Dzień meczowy — skupienie na rozgrzewce, nawodnieniu i analizie po meczu.",
                })

            day_entries.sort(key=lambda e: _parse_time_minutes((e.get("time_window") or {}).get("start")) if isinstance(e.get("time_window"), dict) else 24 * 60)
            schedule.extend(day_entries)
            continue

        if game_info:
            schedule.append({
                "day": day,
                "activity_type": "game",
                "game_id": game_info.get("game_id"),
                "scheduled_date": game_info.get("date"),
                "title": f"Mecz vs {game_info['opponent']}",
                "location_type": "mecz",
                "time_window": game_info.get("time_window"),
                "duration_minutes": 90,
                "team_practice_window": team_windows.get(day),
                "drills": [],
                "observation_intentions": intentions_5v5[:2],
                "notes": "Dzień meczowy — brak dodatkowej pracy indywidualnej kolidującej z meczem. Skupienie na rozgrzewce, nawodnieniu i analizie po meczu.",
            })
            continue

        if explicit_mode == "five_on_five":
            schedule.append({
                "day": day,
                "activity_type": "five_on_five",
                "title": "Gra 5 na 5 / sparing",
                "location_type": court_cond,
                "time_window": avail_windows.get(day),
                "duration_minutes": 60,
                "team_practice_window": team_windows.get(day) if is_team else None,
                "drills": [],
                "observation_intentions": intentions_5v5,
                "observation_note": "",
                "notes": "Gra zespołowa bez narzuconych drillów. Zastosuj poniższe intencje obserwacyjne; notatki i statystyki po grze są opcjonalne.",
            })
            continue

        if explicit_mode == "rest" or is_post_game:
            schedule.append({
                "day": day,
                "activity_type": "recovery",
                "title": "Regeneracja po meczu i analiza" if is_post_game else "Odpoczynek i regeneracja",
                "location_type": "dom",
                "time_window": None,
                "duration_minutes": 20 if is_post_game else 0,
                "team_practice_window": team_windows.get(day) if is_team else None,
                "drills": [],
                "notes": "Odpoczynek, mobilność, sen i krótka analiza statystyk z meczu. Bez intensywnych drillów." if is_post_game else "Dzień odpoczynku i regeneracji.",
            })
            continue

        if explicit_mode == "team_practice" or (is_team and not is_avail):
            t_win = team_windows.get(day)
            if (
                not has_explicit_day_activities
                and explicit_mode != "team_practice"
                and constraint != "reduce_volume_50"
                and not is_pre_game
            ):
                micro_skills = ["free_throw"] + [s for s in skill_cycle if s != "free_throw"] if "free_throw" in skill_cycle else skill_cycle
                part_count = normalized_day_participants.get(day) or 1
                micro_drills, micro_breakdown = _select_session_drills(
                    ranked_skills=micro_skills,
                    primary_idx=0,
                    target_minutes=15,
                    day_cond=court_cond,
                    catalog=catalog,
                    difficulty_bias="easier" if constraint == "reduce_volume_25" else difficulty_bias,
                    used_drill_ids=used_drill_ids,
                    participants_count=part_count,
                    is_micro=True,
                    priority_scores=priority_scores,
                )
                for d in micro_drills:
                    used_drill_ids.add(d["drill_id"])
                schedule.append({
                    "day": day,
                    "activity_type": "pre_post_practice_micro",
                    "is_micro_practice": True,
                    "title": "Trening drużynowy + mikropraca (maks. 15 min przed/po)",
                    "location_type": court_cond,
                    "time_window": None,
                    "duration_minutes": micro_breakdown["total_estimated_minutes"] if micro_drills else 0,
                    "time_breakdown": micro_breakdown,
                    "participants_count": part_count,
                    "team_practice_window": t_win,
                    "drills": micro_drills,
                    "notes": "Trening drużynowy pozostaje nienaruszony. Krótka, celowa mikropraca techniczna przed lub po treningu.",
                })
            else:
                schedule.append({
                    "day": day,
                    "activity_type": "team_practice",
                    "title": "Trening drużynowy",
                    "location_type": court_cond,
                    "time_window": t_win,
                    "duration_minutes": 90,
                    "team_practice_window": t_win,
                    "drills": [],
                    "notes": "Trening prowadzony przez trenera — bez narzuconych drillów indywidualnych.",
                })
            continue

        if is_avail:
            t_win = team_windows.get(day) if is_team else None
            a_win = avail_windows.get(day)
            # Real interval overlap check with team practice window
            if explicit_mode == "pre_post_micro" or (is_team and _windows_overlap(t_win, a_win)):
                if constraint == "reduce_volume_50" or is_pre_game:
                    schedule.append({
                        "day": day,
                        "activity_type": "team_practice",
                        "title": "Trening drużynowy",
                        "location_type": court_cond,
                        "time_window": t_win,
                        "duration_minutes": 90,
                        "team_practice_window": t_win,
                        "drills": [],
                        "notes": "Okno kolidowało z treningiem drużynowym, a regeneracja lub bliskość meczu wykluczają dodatkową pracę indywidualną.",
                    })
                    continue
                part_count = normalized_day_participants.get(day) or 1
                micro_drills, micro_breakdown = _select_session_drills(
                    ranked_skills=skill_cycle,
                    primary_idx=skill_idx,
                    target_minutes=15,
                    day_cond=court_cond,
                    catalog=catalog,
                    difficulty_bias="easier",
                    used_drill_ids=used_drill_ids,
                    participants_count=part_count,
                    is_micro=True,
                    priority_scores=priority_scores,
                )
                for d in micro_drills:
                    used_drill_ids.add(d["drill_id"])
                schedule.append({
                    "day": day,
                    "activity_type": "pre_post_practice_micro",
                    "is_micro_practice": True,
                    "title": "Trening drużynowy + mikropraca przed/po",
                    "location_type": court_cond,
                    "time_window": None,
                    "duration_minutes": micro_breakdown["total_estimated_minutes"] if micro_drills else 0,
                    "time_breakdown": micro_breakdown,
                    "participants_count": part_count,
                    "team_practice_window": t_win,
                    "drills": micro_drills,
                    "notes": "Okno koliduje z treningiem drużynowym — zaplanowano wyłącznie krótką mikropracę (maks. 15 min) przed lub po treningu.",
                })
                skill_idx += 1
                continue

            if is_pre_game:
                # Day before game: light activation only (shooting/FT, no heavy athleticism)
                pre_target = max(15, int(round(25 * volume_multiplier)))
                part_count = normalized_day_participants.get(day) or 1
                drills, pre_breakdown = _select_session_drills(
                    ranked_skills=skill_cycle,
                    primary_idx=skill_idx,
                    target_minutes=pre_target,
                    day_cond=court_cond,
                    catalog=catalog,
                    difficulty_bias="easier",
                    used_drill_ids=used_drill_ids,
                    participants_count=part_count,
                    is_pre_game=True,
                )
                for d in drills:
                    used_drill_ids.add(d["drill_id"])
                schedule.append({
                    "day": day,
                    "activity_type": "individual_basketball",
                    "title": "Lekka aktywacja przedmeczowa (G-1)",
                    "location_type": court_cond,
                    "time_window": a_win,
                    "duration_minutes": pre_breakdown["total_estimated_minutes"] if drills else pre_target,
                    "time_breakdown": pre_breakdown,
                    "participants_count": part_count,
                    "team_practice_window": t_win,
                    "drills": drills,
                    "notes": "Dzień przed meczem — wyłącznie lekki rytm rzutowy i rutyna bez dużego zmęczenia nóg.",
                })
                continue

            # Standard individual session
            primary_skill = skill_cycle[skill_idx % len(skill_cycle)]
            has_home_drills = any(
                d.get("category") in set(_SKILL_META.get(primary_skill, {}).get("categories", ()))
                and _drill_compatible_with_condition(d, "dom")
                for d in catalog
            )
            day_cond = home_cond if (primary_skill in {"ball_handling", "defense"} and "dom" in conditions and has_home_drills and skill_idx % 2 == 1) else court_cond
            part_count = normalized_day_participants.get(day) or 1
            base_dur = min(session_dur, 40) if is_team else session_dur
            target_dur = max(15, int(round(base_dur * volume_multiplier))) if (constraint != "none" or volume_multiplier < 1.0) else base_dur
            drills, time_breakdown = _select_session_drills(
                ranked_skills=skill_cycle,
                primary_idx=skill_idx,
                target_minutes=target_dur,
                day_cond=day_cond,
                catalog=catalog,
                difficulty_bias=("standard" if (is_team and difficulty_bias == "harder") else difficulty_bias),
                used_drill_ids=used_drill_ids,
                participants_count=part_count,
                priority_scores=priority_scores,
                hard_max_minutes=base_dur,
                max_drills_override=5 if is_team else None,
            )
            skill_idx += 1
            for d in drills:
                used_drill_ids.add(d["drill_id"])

            schedule.append({
                "day": day,
                "activity_type": "individual_basketball",
                "title": _derive_session_title(
                    drills,
                    fallback_skill=primary_skill,
                    priority_scores=priority_scores,
                ),
                "location_type": day_cond,
                "time_window": a_win,
                "duration_minutes": time_breakdown["total_estimated_minutes"] if drills else target_dur,
                "time_breakdown": time_breakdown,
                "participants_count": part_count,
                "team_practice_window": t_win,
                "drills": drills,
                "notes": (
                    f"Brak pasujących drillów z kategorii „{_SKILL_META[primary_skill]['label']}” dla warunków: {day_cond} i liczby osób: {part_count}. Zmień lokalizację, liczbę osób lub dodaj własny drill w bibliotece."
                    if not drills
                    else (
                        "Objętość zmniejszona automatycznie z uwagi na aktualną regenerację."
                        if constraint != "none"
                        else f"Warunki: {day_cond}. Szacowany czas obejmuje rozgrzewkę ({time_breakdown['warmup_minutes']} min), drille ({time_breakdown['drills_minutes']} min), przejścia ({time_breakdown['transitions_minutes']} min) i zakończenie ({time_breakdown['cooldown_minutes']} min)."
                    )
                ),
            })
            continue

        schedule.append({
            "day": day,
            "activity_type": "recovery",
            "title": "Odpoczynek i regeneracja",
            "location_type": "dom",
            "time_window": None,
            "duration_minutes": 0,
            "team_practice_window": None,
            "drills": [],
            "notes": "Dzień wolny od zaplanowanej koszykówki indywidualnej — sen, nawodnienie i regeneracja.",
        })

    per_day_counts: dict[str, int] = {}
    for item in schedule:
        d_key = str(item.get("day") or "")
        per_day_counts[d_key] = per_day_counts.get(d_key, 0) + 1
        item["activity_id"] = f"{d_key.casefold()}_{per_day_counts[d_key]}_{item.get('activity_type', 'session')}"

    return schedule


def _build_phases(horizon_weeks: int, priorities: list[dict[str, Any]]) -> list[dict[str, Any]]:
    top_label = priorities[0]["label"] if priorities else "Fundamenty techniczne"
    second_label = priorities[1]["label"] if len(priorities) > 1 else "Powtarzalność i kontrola"
    if horizon_weeks <= 4:
        return [
            {"weeks": "1–2", "focus": f"Stabilizacja techniki i punktu odniesienia ({top_label})", "criteria": "Zebranie min. 2–3 pomiarów bazowych każdego drilla w planie."},
            {"weeks": f"3–{horizon_weeks}", "focus": f"Zwiększenie tempa, presji czasu i transfer na mecze ({second_label})", "criteria": "Osiągnięcie docelowych progów % lub poprawa trendu w 2 kolejnych sesjach."},
        ]
    mid_end = horizon_weeks - 2
    return [
        {"weeks": "1–2", "focus": f"Fundamenty i powtarzalność ({top_label})", "criteria": "Poprawna technika i zebranie wiarygodnej bazy pomiarowej."},
        {"weeks": f"3–{mid_end}", "focus": f"Progresja objętości i szybkości decyzji ({second_label})", "criteria": "Spełnienie kryteriów progresji w 2 kolejnych sesjach przed podniesieniem trudności."},
        {"weeks": f"{mid_end + 1}–{horizon_weeks}", "focus": "Warunki meczowe, presja i konsolidacja postępów", "criteria": "Porównanie wyników meczowych i drillowych względem tygodnia 1."},
    ]


def _source_fingerprint(user: UserDB, priorities: list[dict[str, Any]], horizon_weeks: int) -> str:
    payload = {
        "pos": user.basketball_position,
        "avail": user.get_dict("training_availability_json"),
        "team_days": user.get_list("sport_training_days_json"),
        "locs": user.get_list("training_locations_json"),
        "priorities": [p["skill_key"] for p in priorities],
        "horizon": horizon_weeks,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:32]


def generate_basketball_development_plan(
    session: Session,
    user: UserDB,
    *,
    horizon_weeks: Optional[int] = None,
    primary_goal: Optional[str] = None,
    priority_overrides: Optional[list[str]] = None,
    priority_ratings: Optional[dict[str, int]] = None,
    saved_manual_ratings: Optional[dict[str, int]] = None,
    preferred_locations: Optional[list[str]] = None,
    day_modes: Optional[dict[str, str]] = None,
    day_activities: Optional[dict[str, Any]] = None,
    day_participants: Optional[dict[str, int]] = None,
    today: Optional[date] = None,
) -> dict[str, Any]:
    """Build a complete deterministic 4-8 week basketball development plan."""
    today = today or _today_warsaw()
    bball_profile = user.get_dict("basketball_profile_json")
    analytics = build_basketball_analytics(session, user.id)
    recovery = recovery_for_date(session, user.id, today)
    latest_assessment = session.exec(
        select(AssessmentDB)
        .where(AssessmentDB.user_id == user.id)
        .where(AssessmentDB.status == "completed")
        .order_by(AssessmentDB.assessment_date.desc(), AssessmentDB.assessment_version.desc())
    ).first()

    upcoming_games = list(
        session.exec(
            select(BasketballGameDB)
            .where(BasketballGameDB.user_id == user.id)
            .where(BasketballGameDB.status == "scheduled")
            .where(BasketballGameDB.game_date >= datetime.combine(today, datetime.min.time()))
            .order_by(BasketballGameDB.game_date.asc())
        ).all()
    )
    goals = list(
        session.exec(
            select(GoalDB)
            .where(GoalDB.user_id == user.id)
            .where(GoalDB.status == "active")
        ).all()
    )

    availability = user.get_dict("training_availability_json")
    team_days = user.get_list("sport_training_days_json")
    team_schedule = user.get_dict("sport_training_schedule_json")
    locations_list = user.get_list("training_locations_json")
    conditions = _detect_available_conditions(user, preferred_locations)

    catalog = list_basketball_drills()
    priority_profile, priorities = _evaluate_priority_profile(
        user=user,
        bball_profile=bball_profile,
        analytics=analytics,
        goals=goals,
        assessment=latest_assessment,
        catalog=catalog,
        conditions=conditions,
        priority_overrides=priority_overrides,
        priority_ratings=priority_ratings,
        saved_manual_ratings=saved_manual_ratings,
    )
    user_priority_overrides = {
        e["skill_key"]: int(e["user_priority"])
        for e in priority_profile
        if e.get("is_manual_override")
    }

    chosen_weeks, horizon_reason = _choose_horizon_weeks(
        requested_weeks=horizon_weeks,
        goals=goals,
        user=user,
        priorities=priorities,
        today=today,
    )

    resolved_goal = (primary_goal or "").strip() or (
        priorities[0]["expected_outcome"] if priorities else "Systematyczny rozwój umiejętności koszykarskich."
    )

    normalized_day_participants = _normalize_day_participants(day_participants)

    difficulty_bias = _resolve_difficulty_bias(user, bball_profile)
    weekly_schedule = _build_weekly_schedule(
        priorities=priorities,
        priority_profile=priority_profile,
        availability=availability,
        team_days=team_days,
        team_schedule=team_schedule,
        upcoming_games=upcoming_games,
        conditions=conditions,
        recovery=recovery,
        catalog=catalog,
        user_age=user.age,
        day_modes=day_modes,
        day_activities=day_activities,
        day_participants=normalized_day_participants,
        difficulty_bias=difficulty_bias,
        today=today,
    )

    plan_team_days_sched, plan_team_windows_sched = _extract_plan_team_days(
        day_activities=day_activities,
        weekly_schedule=weekly_schedule,
        day_modes=day_modes,
    )
    data_gaps, reliability_warnings, confidence = _assess_data_credibility(
        user=user,
        bball_profile=bball_profile,
        analytics=analytics,
        recovery=recovery,
        upcoming_games=upcoming_games,
        availability=availability,
        team_days=team_days,
        locations_list=locations_list,
        plan_team_days=plan_team_days_sched,
    )
    for p in priorities:
        prof_entry = next((e for e in priority_profile if e["skill_key"] == p["skill_key"]), None)
        if prof_entry and prof_entry.get("available_drills_count", 0) == 0:
            reliability_warnings.append(
                f"Brak pasujących drillów w katalogu dla priorytetu „{p['label']}” w obecnych warunkach ({', '.join(conditions)})."
            )

    for item in weekly_schedule:
        if item.get("activity_type") in {"individual_basketball", "pre_post_practice_micro"} and not item.get("drills"):
            p_cnt = item.get("participants_count") or 1
            msg = (
                f"W dniu {item.get('day')} nie znaleziono pasujących drillów dla warunków ({item.get('location_type')}) "
                f"i liczby osób ({p_cnt}). Zmień liczbę dostępnych osób, lokalizację lub dodaj własny drill."
            )
            if msg not in reliability_warnings:
                reliability_warnings.append(msg)

    phases = _build_phases(chosen_weeks, priorities)
    cycle_priority_plan = _build_cycle_priority_plan(
        horizon_weeks=chosen_weeks,
        weekly_schedule=weekly_schedule,
        priority_profile=priority_profile,
    )
    fp = _source_fingerprint(user, priorities, chosen_weeks)
    summary = analytics.get("summary") or {}
    game_obs = int(summary.get("game_observations") or 0)
    drill_obs = int(summary.get("drill_observations") or 0)
    confidence_explanation = _confidence_explanation(
        confidence,
        position=bball_profile.get("primary_position") or user.basketball_position,
        game_obs=game_obs,
        drill_obs=drill_obs,
        has_availability=bool(availability.get("days")),
        has_recovery=recovery.get("status") != "insufficient_data",
    )
    data_sources = _build_data_sources(
        user=user,
        bball_profile=bball_profile,
        analytics=analytics,
        recovery=recovery,
        upcoming_games=upcoming_games,
        availability=availability,
        team_days=team_days,
        team_schedule=team_schedule,
        locations_list=locations_list,
        conditions=conditions,
        plan_team_days=plan_team_days_sched,
        plan_team_windows=plan_team_windows_sched,
    )
    serialized_day_activities: dict[str, list[dict[str, Any]]] = {}
    if isinstance(day_activities, dict):
        for k, v in day_activities.items():
            wd = _normalize_weekday_pl(k)
            if wd and isinstance(v, list):
                serialized_day_activities[wd] = [
                    it.model_dump() if hasattr(it, "model_dump") else dict(it)
                    for it in v
                ]

    plan_payload = {
        "horizon_weeks": chosen_weeks,
        "horizon_reason": horizon_reason,
        "current_week": 1,
        "primary_goal": resolved_goal,
        "confidence": confidence,
        "confidence_explanation": confidence_explanation,
        "data_sources": data_sources,
        "activity_summary_explanation": {
            "played_games": "Liczba rozegranych meczów z zapisanym Box Score w ostatnich 30 dniach, które wpływają na ocenę skuteczności i priorytety.",
            "drill_observations": "Liczba zapisanych prób/wyników drillów koszykarskich w Twojej historii (niezależnie od liczby dni).",
            "planned_vs_completed": "Realizacja liczy unikalne zaplanowane sesje indywidualne (oraz mikro-prace) ukończone w Treningu w ostatnich 7 dniach.",
        },
        "conditions": conditions,
        "day_modes": day_modes or {},
        "day_activities": serialized_day_activities,
        "day_participants": normalized_day_participants,
        "priorities": priorities,
        "priority_profile": priority_profile,
        "user_priority_overrides": user_priority_overrides,
        "phases": phases,
        "cycle_priority_plan": cycle_priority_plan,
        "weekly_schedule": weekly_schedule,
        "data_gaps": data_gaps,
        "reliability_warnings": reliability_warnings,
        "recovery_snapshot": {
            "status": recovery.get("status"),
            "readiness_score": recovery.get("readiness_score"),
            "constraint": recovery.get("constraint"),
            "message": recovery.get("message"),
        },
        "generated_on": today.isoformat(),
    }
    return {
        "plan": plan_payload,
        "source_fingerprint": fp,
    }


def compute_execution_summary(
    session: Session,
    user_id: str,
    plan_payload: dict[str, Any],
    *,
    today: Optional[date] = None,
) -> dict[str, Any]:
    """Compute last-7-days planned vs actual execution without counting off-plan work or retries twice."""
    today = today or _today_warsaw()
    week_start = today - timedelta(days=6)

    schedule = plan_payload.get("weekly_schedule") or []
    planned_total_activities = sum(
        1 for item in schedule
        if item.get("activity_type") and item.get("activity_type") != "recovery"
    )
    planned_individual = sum(
        1 for item in schedule
        if item.get("activity_type") in {"individual_basketball", "pre_post_practice_micro"}
    )
    planned_activity_ids: set[str] = {
        str(item["activity_id"])
        for item in schedule
        if item.get("activity_id") and item.get("activity_type") in {"individual_basketball", "pre_post_practice_micro"}
    }
    planned_drill_ids: set[str] = set()
    planned_drill_names: set[str] = set()
    for item in schedule:
        for d in item.get("drills") or []:
            if d.get("drill_id"):
                planned_drill_ids.add(str(d["drill_id"]))
            if d.get("name"):
                planned_drill_names.add(str(d["name"]).strip().casefold())

    active_sessions = [
        s for s in session.exec(
            select(TrainingSessionDB)
            .where(TrainingSessionDB.user_id == user_id)
            .where(TrainingSessionDB.status == "active")
            .where(TrainingSessionDB.session_date >= week_start)
            .where(TrainingSessionDB.session_date <= today)
        ).all()
        if (s.planned_snapshot().get("session_type") == "basketball" or s.planned_snapshot().get("sport") == "koszykówka")
    ]
    active_activity_ids: list[str] = []
    for s in active_sessions:
        link = s.planned_snapshot().get("development_plan_link") or {}
        act_id = str(link.get("scheduled_activity_id") or "").strip()
        if act_id and act_id not in active_activity_ids:
            active_activity_ids.append(act_id)

    completed_sessions = [
        s for s in session.exec(
            select(TrainingSessionDB)
            .where(TrainingSessionDB.user_id == user_id)
            .where(TrainingSessionDB.status == "completed")
            .where(TrainingSessionDB.session_date >= week_start)
            .where(TrainingSessionDB.session_date <= today)
        ).all()
        if (s.planned_snapshot().get("session_type") == "basketball" or s.planned_snapshot().get("sport") == "koszykówka")
    ]
    attempts = list(
        session.exec(
            select(SportAttemptDB)
            .where(SportAttemptDB.user_id == user_id)
            .where(SportAttemptDB.attempt_date >= week_start)
            .where(SportAttemptDB.attempt_date <= today)
        ).all()
    )
    drills = list(
        session.exec(
            select(DrillResultDB)
            .where(DrillResultDB.user_id == user_id)
            .where(DrillResultDB.session_date >= week_start)
            .where(DrillResultDB.session_date <= today)
        ).all()
    )

    attempts_by_session: dict[str, list[SportAttemptDB]] = {}
    for a in attempts:
        if a.session_id:
            attempts_by_session.setdefault(a.session_id, []).append(a)

    # Deduplicate planned completions by (session_date, activity_or_drill_id) so retries or
    # multiple drills inside a single Trening session do not inflate completed_sessions.
    planned_session_keys: set[tuple[date, str]] = set()
    planned_session_dates: set[date] = set()
    planned_session_ids: set[str] = set()
    completed_activity_ids: list[str] = []
    off_plan_sessions = 0
    for s in completed_sessions:
        snap = s.planned_snapshot()
        snap_drill_id = str(((snap.get("drill") or {}).get("id")) or "")
        link = snap.get("development_plan_link") or {}
        linked_act_id = str(link.get("scheduled_activity_id") or "").strip()
        sess_attempts = attempts_by_session.get(s.id, [])
        sess_drill_ids = {str(a.drill_id) for a in sess_attempts if a.drill_id}
        if snap_drill_id:
            sess_drill_ids.add(snap_drill_id)
        matched = sess_drill_ids & planned_drill_ids
        is_linked_planned = bool(linked_act_id and linked_act_id in planned_activity_ids)
        if matched or is_linked_planned:
            planned_session_ids.add(s.id)
            planned_session_dates.add(s.session_date)
            if linked_act_id and linked_act_id not in completed_activity_ids:
                completed_activity_ids.append(linked_act_id)
            key_token = f"act:{linked_act_id}" if is_linked_planned else sorted(matched)[0]
            planned_session_keys.add((s.session_date, key_token))
        else:
            off_plan_sessions += 1

    # Standalone planned attempts (outside TrainingSessionDB) not already covered by a session on that date
    planned_drill_entries = 0
    off_plan_drill_entries = 0
    off_plan_entries = off_plan_sessions
    for a in attempts:
        is_planned = bool(
            (a.drill_id and str(a.drill_id) in planned_drill_ids)
            or (a.session_id and a.session_id in planned_session_ids)
        )
        if is_planned:
            planned_drill_entries += 1
            if not a.session_id and a.attempt_date not in planned_session_dates:
                planned_session_keys.add((a.attempt_date, str(a.drill_id)))
                planned_session_dates.add(a.attempt_date)
        else:
            off_plan_drill_entries += 1
            off_plan_entries += 1

    for d in drills:
        is_planned = bool(d.drill_name and d.drill_name.strip().casefold() in planned_drill_names)
        if is_planned:
            planned_drill_entries += 1
            if d.session_date not in planned_session_dates:
                planned_session_keys.add((d.session_date, d.drill_name.strip().casefold()))
                planned_session_dates.add(d.session_date)
        else:
            off_plan_drill_entries += 1
            off_plan_entries += 1

    completed_count = len(planned_session_keys)
    adherence_pct = round(min(100.0, (completed_count / planned_individual) * 100.0), 1) if planned_individual else None

    return {
        "window_start": week_start.isoformat(),
        "window_end": today.isoformat(),
        "planned_total_activities": planned_total_activities,
        "planned_individual_sessions": planned_individual,
        "completed_sessions": completed_count,
        "in_progress_sessions": len(active_sessions),
        "completed_activity_ids": completed_activity_ids,
        "active_activity_ids": active_activity_ids,
        "drill_entries": planned_drill_entries,
        "off_plan_drill_entries": off_plan_drill_entries,
        "total_drill_entries": planned_drill_entries + off_plan_drill_entries,
        "off_plan_entries": off_plan_entries,
        "adherence_pct": adherence_pct,
    }


def reconcile_development_plan_view(
    session: Session,
    user_id: str,
    plan_payload: dict[str, Any],
    *,
    today: Optional[date] = None,
) -> dict[str, Any]:
    """Refresh live game statuses and activity evidence in a read-only view of a saved plan."""
    today = today or _today_warsaw()
    window_end = today + timedelta(days=6)
    reconciled = dict(plan_payload or {})

    all_games = list(
        session.exec(
            select(BasketballGameDB)
            .where(BasketballGameDB.user_id == user_id)
            .order_by(BasketballGameDB.game_date.asc())
        ).all()
    )
    games_by_id = {g.id: g for g in all_games}
    upcoming_games = [
        g for g in all_games
        if g.status == "scheduled" and today <= g.game_date.date() <= window_end
    ]

    schedule = list(reconciled.get("weekly_schedule") or [])
    filtered_schedule: list[dict[str, Any]] = []
    for item in schedule:
        if not isinstance(item, dict):
            continue
        if item.get("activity_type") != "game":
            filtered_schedule.append(item)
            continue

        gid = str(item.get("game_id") or "").strip()
        if gid:
            matched_game = games_by_id.get(gid)
            if (
                matched_game is not None
                and matched_game.status == "scheduled"
                and today <= matched_game.game_date.date() <= window_end
            ):
                filtered_schedule.append(item)
            continue

        # Legacy plan item without game_id: match against live upcoming games by opponent/day
        title = str(item.get("title") or "").strip()
        opponent_name = title[len("Mecz vs "):].strip() if title.startswith("Mecz vs ") else title
        day_name = str(item.get("day") or "").strip()
        has_live_upcoming = any(
            g.opponent.strip().casefold() == opponent_name.casefold()
            and (not day_name or WEEKDAYS_PL[g.game_date.date().weekday()] == day_name)
            for g in upcoming_games
        )
        if has_live_upcoming:
            filtered_schedule.append(item)

    reconciled["weekly_schedule"] = filtered_schedule

    # Keep activity_evidence in data_sources aligned with current DB counts
    data_sources = list(reconciled.get("data_sources") or [])
    if data_sources:
        analytics = build_basketball_analytics(session, user_id)
        summary = analytics.get("summary") or {}
        game_obs = int(summary.get("game_observations") or 0)
        drill_obs = int(summary.get("drill_observations") or 0)
        updated_sources: list[dict[str, Any]] = []
        for src in data_sources:
            if isinstance(src, dict) and src.get("key") == "activity_evidence":
                src_copy = dict(src)
                src_copy["value"] = (
                    f"{game_obs} rozegranych meczów z Box Score · "
                    f"{len(upcoming_games)} nadchodzących (7 dni) · "
                    f"{drill_obs} zapisów drillów"
                )
                src_copy["is_fallback"] = game_obs == 0 and drill_obs == 0
                updated_sources.append(src_copy)
            else:
                updated_sources.append(src)
        reconciled["data_sources"] = updated_sources

    return reconciled


def build_weekly_adaptation_proposal(
    session: Session,
    user: UserDB,
    plan_row: BasketballDevelopmentPlanDB,
    *,
    today: Optional[date] = None,
) -> dict[str, Any]:
    """Analyze last 7 days of execution, drills, games, and recovery; propose proportional changes."""
    today = today or _today_warsaw()
    week_start = today - timedelta(days=6)
    plan_payload = _safe_json_loads(plan_row.plan_json, {})
    exec_summary = compute_execution_summary(session, user.id, plan_payload, today=today)
    recovery = recovery_for_date(session, user.id, today)

    # Check recent drill results against target_pct
    planned_drills: dict[str, dict[str, Any]] = {}
    for day_item in plan_payload.get("weekly_schedule") or []:
        for d in day_item.get("drills") or []:
            if d.get("drill_id"):
                planned_drills[d["drill_id"]] = d

    recent_attempts = list(
        session.exec(
            select(SportAttemptDB)
            .where(SportAttemptDB.user_id == user.id)
            .where(SportAttemptDB.attempt_date >= week_start)
            .where(SportAttemptDB.attempt_date <= today)
            .order_by(SportAttemptDB.attempt_date.asc())
        ).all()
    )
    recent_drill_rows = list(
        session.exec(
            select(DrillResultDB)
            .where(DrillResultDB.user_id == user.id)
            .where(DrillResultDB.session_date >= week_start)
            .where(DrillResultDB.session_date <= today)
            .order_by(DrillResultDB.session_date.asc())
        ).all()
    )

    # Aggregate accuracy per drill_id
    drill_pcts: dict[str, list[float]] = {}
    for a in recent_attempts:
        if a.drill_id and a.attempts and a.made is not None:
            drill_pcts.setdefault(a.drill_id, []).append(round((a.made / a.attempts) * 100.0, 1))
    for r in recent_drill_rows:
        if r.total_attempts and r.success_count is not None:
            # match by name
            for d_id, d_obj in planned_drills.items():
                if d_obj.get("name", "").casefold() == (r.drill_name or "").casefold():
                    drill_pcts.setdefault(d_id, []).append(round((r.success_count / r.total_attempts) * 100.0, 1))

    reasons: list[str] = []
    proposed_changes: list[dict[str, Any]] = []
    difficulty_bias = "standard"
    volume_multiplier = 1.0

    # 1. Progression / regression from >= 2 observations
    for d_id, pcts in drill_pcts.items():
        d_obj = planned_drills.get(d_id)
        if not d_obj or len(pcts) < 2:
            continue
        target = d_obj.get("target_pct")
        if target is None:
            continue
        if all(p >= float(target) for p in pcts[-2:]):
            difficulty_bias = "harder"
            reasons.append(
                f"Drill „{d_obj['name']}” osiągnął cel ({pcts[-2]}% i {pcts[-1]}% przy progu {target}%) w dwóch kolejnych sesjach."
            )
            proposed_changes.append({
                "type": "drill_progression",
                "drill_id": d_id,
                "drill_name": d_obj["name"],
                "action": "Podniesienie trudności (wariant trudniejszy / szybsze tempo)",
            })
        elif all(p < float(target) - 15.0 for p in pcts[-2:]):
            difficulty_bias = "easier"
            reasons.append(
                f"Drill „{d_obj['name']}” był wyraźnie poniżej celu ({pcts[-2]}% i {pcts[-1]}% vs próg {target}%)."
            )
            proposed_changes.append({
                "type": "drill_regression",
                "drill_id": d_id,
                "drill_name": d_obj["name"],
                "action": "Uproszczenie wariantu i stabilizacja techniki przed kolejnym progiem",
            })

    # 2. Recovery / chronic fatigue
    if recovery.get("constraint") == "reduce_volume_50" or recovery.get("chronic_fatigue_detected"):
        volume_multiplier = 0.65
        reasons.append(
            f"Sygnały regeneracji wskazują na zmęczenie ({recovery.get('message')})."
        )
        proposed_changes.append({
            "type": "volume_reduction",
            "action": "Redukcja objętości sesji indywidualnych o ~35% w kolejnym tygodniu",
        })

    # 3. Adherence check
    adherence = exec_summary.get("adherence_pct")
    if adherence is not None and adherence < 50.0 and exec_summary["planned_individual_sessions"] >= 2:
        volume_multiplier = min(volume_multiplier, 0.8)
        reasons.append(
            f"Realizacja planu wyniosła {adherence}% ({exec_summary['completed_sessions']}/{exec_summary['planned_individual_sessions']} sesji)."
        )
        proposed_changes.append({
            "type": "schedule_adjustment",
            "action": "Zmniejszenie objętości i uproszczenie sesji, aby zwiększyć realną wykonalność",
        })

    next_week = min(plan_row.horizon_weeks, plan_row.current_week + 1)

    if not proposed_changes:
        return {
            "has_changes": False,
            "summary": "Brak podstaw do zmiany kierunku planu — utrzymaj obecne priorytety i kontynuuj zapisywanie wyników.",
            "reasons": [
                "Brak co najmniej 2 kolejnych wyników przekraczających lub wyraźnie odbiegających od progu oraz brak alarmu przeciążenia."
            ],
            "execution_summary": exec_summary,
            "proposed_week": next_week,
        }

    # Build updated weekly schedule preserving core priorities (no silent full reset!)
    bball_profile = user.get_dict("basketball_profile_json")
    upcoming_games = list(
        session.exec(
            select(BasketballGameDB)
            .where(BasketballGameDB.user_id == user.id)
            .where(BasketballGameDB.status == "scheduled")
            .where(BasketballGameDB.game_date >= datetime.combine(today, datetime.min.time()))
            .order_by(BasketballGameDB.game_date.asc())
        ).all()
    )
    updated_schedule = _build_weekly_schedule(
        priorities=plan_payload.get("priorities") or [],
        priority_profile=plan_payload.get("priority_profile"),
        availability=user.get_dict("training_availability_json"),
        team_days=user.get_list("sport_training_days_json"),
        team_schedule=user.get_dict("sport_training_schedule_json"),
        upcoming_games=upcoming_games,
        conditions=plan_payload.get("conditions") or _detect_available_conditions(user),
        recovery=recovery,
        catalog=list_basketball_drills(),
        user_age=user.age,
        day_modes=plan_payload.get("day_modes") or {},
        day_activities=plan_payload.get("day_activities") or None,
        day_participants=plan_payload.get("day_participants") or None,
        difficulty_bias=difficulty_bias,
        volume_multiplier=volume_multiplier,
        today=today,
    )
    proposed_plan = dict(plan_payload)
    proposed_plan["current_week"] = next_week
    proposed_plan["weekly_schedule"] = updated_schedule
    proposed_plan["last_adapted_on"] = today.isoformat()
    if "priority_profile" in plan_payload:
        proposed_plan["priority_profile"] = plan_payload["priority_profile"]
    if "user_priority_overrides" in plan_payload:
        proposed_plan["user_priority_overrides"] = plan_payload["user_priority_overrides"]

    return {
        "has_changes": True,
        "summary": f"Propozycja adaptacji na tydzień {next_week}: {len(proposed_changes)} uzasadnione korekty.",
        "reasons": reasons,
        "proposed_changes": proposed_changes,
        "execution_summary": exec_summary,
        "proposed_week": next_week,
        "proposed_plan": proposed_plan,
        "created_at": datetime.now().isoformat(),
    }


def build_wizard_context(
    session: Session,
    user: UserDB,
    *,
    today: Optional[date] = None,
) -> dict[str, Any]:
    """Assemble existing Profile, Games, Drills, Availability, Team Schedule, and Recovery for the pre-generation wizard."""
    today = today or _today_warsaw()
    bball_profile = user.get_dict("basketball_profile_json")
    analytics = build_basketball_analytics(session, user.id)
    recovery = recovery_for_date(session, user.id, today)
    availability = user.get_dict("training_availability_json")
    team_days = user.get_list("sport_training_days_json")
    team_schedule = user.get_dict("sport_training_schedule_json")
    locations_list = user.get_list("training_locations_json")
    conditions = _detect_available_conditions(user)

    upcoming_games = list(
        session.exec(
            select(BasketballGameDB)
            .where(BasketballGameDB.user_id == user.id)
            .where(BasketballGameDB.status == "scheduled")
            .where(BasketballGameDB.game_date >= datetime.combine(today, datetime.min.time()))
            .order_by(BasketballGameDB.game_date.asc())
        ).all()
    )
    goals = list(
        session.exec(
            select(GoalDB)
            .where(GoalDB.user_id == user.id)
            .where(GoalDB.status == "active")
        ).all()
    )

    active_plan_row = session.exec(
        select(BasketballDevelopmentPlanDB)
        .where(BasketballDevelopmentPlanDB.user_id == user.id)
        .where(BasketballDevelopmentPlanDB.status == "active")
        .order_by(BasketballDevelopmentPlanDB.updated_at.desc())
    ).first()
    saved_manual_ratings: dict[str, int] = {}
    saved_day_participants: dict[str, int] = {}
    saved_plan: dict[str, Any] = {}
    if active_plan_row is not None:
        saved_plan = _safe_json_loads(active_plan_row.plan_json, {})
        saved_day_participants = _normalize_day_participants(saved_plan.get("day_participants"))
        raw_overrides = saved_plan.get("user_priority_overrides")
        if isinstance(raw_overrides, dict):
            for k, v in raw_overrides.items():
                nk = _normalize_skill_key(k)
                if nk and isinstance(v, (int, float)):
                    saved_manual_ratings[nk] = max(1, min(10, int(round(v))))
        for item in saved_plan.get("priority_profile") or []:
            if isinstance(item, dict) and item.get("is_manual_override"):
                nk = _normalize_skill_key(item.get("skill_key"))
                val = item.get("user_priority")
                if nk and isinstance(val, (int, float)):
                    saved_manual_ratings[nk] = max(1, min(10, int(round(val))))

    wiz_plan_team_days, wiz_plan_team_windows = _extract_plan_team_days(
        day_activities=saved_plan.get("day_activities") if isinstance(saved_plan, dict) else None,
        weekly_schedule=saved_plan.get("weekly_schedule") if isinstance(saved_plan, dict) else None,
        day_modes=saved_plan.get("day_modes") if isinstance(saved_plan, dict) else None,
    )
    data_gaps, reliability_warnings, confidence = _assess_data_credibility(
        user=user,
        bball_profile=bball_profile,
        analytics=analytics,
        recovery=recovery,
        upcoming_games=upcoming_games,
        availability=availability,
        team_days=team_days,
        locations_list=locations_list,
        plan_team_days=wiz_plan_team_days,
    )
    latest_assessment = session.exec(
        select(AssessmentDB)
        .where(AssessmentDB.user_id == user.id)
        .where(AssessmentDB.status == "completed")
        .order_by(AssessmentDB.assessment_date.desc(), AssessmentDB.assessment_version.desc())
    ).first()

    priority_profile, proposed_priorities = _evaluate_priority_profile(
        user=user,
        bball_profile=bball_profile,
        analytics=analytics,
        goals=goals,
        assessment=latest_assessment,
        catalog=list_basketball_drills(),
        conditions=conditions,
        saved_manual_ratings=saved_manual_ratings or None,
    )
    auto_weeks, horizon_reason = _choose_horizon_weeks(
        requested_weeks=None,
        goals=goals,
        user=user,
        priorities=proposed_priorities,
        today=today,
    )

    summary = analytics.get("summary") or {}
    game_obs = int(summary.get("game_observations") or 0)
    drill_obs = int(summary.get("drill_observations") or 0)
    confidence_explanation = _confidence_explanation(
        confidence,
        position=bball_profile.get("primary_position") or user.basketball_position,
        game_obs=game_obs,
        drill_obs=drill_obs,
        has_availability=bool(availability.get("days")),
        has_recovery=recovery.get("status") != "insufficient_data",
    )
    data_sources = _build_data_sources(
        user=user,
        bball_profile=bball_profile,
        analytics=analytics,
        recovery=recovery,
        upcoming_games=upcoming_games,
        availability=availability,
        team_days=team_days,
        team_schedule=team_schedule,
        locations_list=locations_list,
        conditions=conditions,
        plan_team_days=wiz_plan_team_days,
        plan_team_windows=wiz_plan_team_windows,
    )
    return {
        "configuration_summary": {
            "position": bball_profile.get("primary_position") or user.basketball_position or None,
            "experience": user.training_experience or None,
            "conditions": conditions,
            "availability_days": availability.get("days") or [],
            "availability_windows": availability.get("windows") or {},
            "session_duration_minutes": int(availability.get("session_duration_minutes") or 45),
            "team_days": team_days,
            "team_windows": team_schedule.get("windows") or {},
            "day_participants": saved_day_participants,
            "upcoming_games_count": len(upcoming_games),
            "played_games_count": game_obs,
            "drill_observations": drill_obs,
            "recovery_status": recovery.get("status"),
            "recovery_score": recovery.get("readiness_score"),
            "active_goals": [{"id": g.id, "title": g.title} for g in goals],
            "auto_horizon_weeks": auto_weeks,
            "horizon_reason": horizon_reason,
            "confidence": confidence,
            "confidence_explanation": confidence_explanation,
        },
        "data_sources": data_sources,
        "activity_summary_explanation": {
            "played_games": "Liczba rozegranych meczów z zapisanym Box Score w ostatnich 30 dniach.",
            "drill_observations": "Liczba zapisanych prób i wyników drillów koszykarskich w historii.",
        },
        "proposed_priorities": proposed_priorities,
        "priority_profile": priority_profile,
        "available_skills": [
            {
                "skill_key": key,
                "label": meta["label"],
                "description": meta["description"],
                "metrics": meta["metrics"],
                "categories": list(meta["categories"]),
                "default_goal": meta["default_goal"],
            }
            for key, meta in _SKILL_META.items()
        ],
        "data_gaps": data_gaps,
        "reliability_warnings": reliability_warnings,
    }


def _skill_keys_for_category(category: Any) -> list[str]:
    """Map a drill category name to matching canonical _SKILL_META keys."""
    cat_str = str(category or "").strip()
    if not cat_str:
        return []
    return [
        sk
        for sk, meta in _SKILL_META.items()
        if cat_str in (meta.get("categories") or ())
    ]


def build_basketball_plan_diagnostic_export(
    session: Session,
    user: UserDB,
    row: BasketballDevelopmentPlanDB,
) -> dict[str, Any]:
    """Build a read-only diagnostic JSON report for an active basketball plan.

    Strictly separates data stored in row.plan_json at generation time from
    metadata enriched from the current canonical drill catalog or read from
    current database tables, and marks missing fields explicitly.
    """
    raw_plan = _safe_json_loads(row.plan_json, {})
    if not isinstance(raw_plan, dict):
        raw_plan = {}
    reconciled_plan = reconcile_development_plan_view(session, user.id, raw_plan)
    execution_summary = compute_execution_summary(session, user.id, reconciled_plan)
    catalog = list_basketball_drills()
    today = _today_warsaw()

    weekly_schedule = reconciled_plan.get("weekly_schedule")
    if not isinstance(weekly_schedule, list):
        weekly_schedule = []

    phases = reconciled_plan.get("phases")
    if not isinstance(phases, list):
        phases = []

    saved_conditions = reconciled_plan.get("conditions")
    if not isinstance(saved_conditions, list):
        saved_conditions = []

    saved_priorities = reconciled_plan.get("priorities")
    if not isinstance(saved_priorities, list):
        saved_priorities = []

    saved_priority_profile = reconciled_plan.get("priority_profile")
    has_full_priority_profile = isinstance(saved_priority_profile, list) and len(saved_priority_profile) > 0

    # A. Informacje o planie
    plan_info = {
        "data_origin": "saved_in_plan",
        "plan_id": row.id,
        "version": row.version,
        "status": row.status,
        "horizon_weeks": row.horizon_weeks,
        "current_week": row.current_week,
        "primary_goal": row.primary_goal or reconciled_plan.get("primary_goal"),
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "last_reviewed_at": row.last_reviewed_at.isoformat() if row.last_reviewed_at else None,
        "source_fingerprint": row.source_fingerprint,
        "horizon_reason": reconciled_plan.get("horizon_reason"),
        "phases": phases,
        "weekly_schedule": weekly_schedule,
        "schedule_horizon_note": (
            f"Harmonogram szczegółowy obejmuje bieżący tydzień (tydzień {row.current_week} z {row.horizon_weeks}); "
            "kolejne tygodnie cyklu są zdefiniowane przez etapy (phases) i aktualizowane podczas przeglądu tygodniowego."
        ),
        "execution_summary": {
            "data_origin": "current_db_state",
            **execution_summary,
        },
    }

    # B. Dane wejściowe generatora (zapisane w planie vs bieżący kontekst użytkownika)
    bball_profile = user.get_dict("basketball_profile_json")
    availability = user.get_dict("training_availability_json")
    team_days = user.get_list("sport_training_days_json")
    team_schedule = user.get_dict("sport_training_schedule_json")
    locations_list = user.get_list("training_locations_json")
    upcoming_games = list(
        session.exec(
            select(BasketballGameDB)
            .where(BasketballGameDB.user_id == user.id)
            .where(BasketballGameDB.status == "scheduled")
            .where(BasketballGameDB.game_date >= datetime.combine(today, datetime.min.time()))
            .order_by(BasketballGameDB.game_date.asc())
        ).all()
    )

    missing_inputs: list[str] = []
    if not saved_conditions:
        missing_inputs.append("conditions (saved_in_plan)")
    if not reconciled_plan.get("day_activities"):
        missing_inputs.append("day_activities (saved_in_plan — brak lub plan sprzed wprowadzenia pola)")
    if not reconciled_plan.get("day_participants"):
        missing_inputs.append("day_participants (saved_in_plan — brak lub plan sprzed wprowadzenia pola)")
    if not availability.get("days"):
        missing_inputs.append("training_availability_json.days (current_user_profile)")
    if not locations_list:
        missing_inputs.append("training_locations_json (current_user_profile)")
    if not (bball_profile.get("primary_position") or user.basketball_position):
        missing_inputs.append("basketball_position (current_user_profile)")

    plan_team_days, plan_team_windows = _extract_plan_team_days(
        day_activities=reconciled_plan.get("day_activities") if isinstance(reconciled_plan.get("day_activities"), dict) else None,
        weekly_schedule=weekly_schedule,
        day_modes=reconciled_plan.get("day_modes") if isinstance(reconciled_plan.get("day_modes"), dict) else None,
    )
    generator_inputs = {
        "saved_in_plan": {
            "data_origin": "saved_in_plan",
            "conditions": saved_conditions or None,
            "day_modes": reconciled_plan.get("day_modes") if isinstance(reconciled_plan.get("day_modes"), dict) else None,
            "day_activities": reconciled_plan.get("day_activities") if isinstance(reconciled_plan.get("day_activities"), dict) else None,
            "day_participants": reconciled_plan.get("day_participants") if isinstance(reconciled_plan.get("day_participants"), dict) else None,
            "team_training_days_in_plan": plan_team_days or None,
            "team_training_windows_in_plan": plan_team_windows or None,
            "user_priority_overrides": reconciled_plan.get("user_priority_overrides") if isinstance(reconciled_plan.get("user_priority_overrides"), dict) else None,
            "recovery_snapshot": reconciled_plan.get("recovery_snapshot") if isinstance(reconciled_plan.get("recovery_snapshot"), dict) else None,
            "data_sources": reconciled_plan.get("data_sources") if isinstance(reconciled_plan.get("data_sources"), list) else None,
        },
        "current_user_profile_context": {
            "data_origin": "current_db_state",
            "note": "Odczytane z bieżącego profilu i harmonogramu użytkownika w bazie; mogą różnić się od stanu w chwili generowania, jeśli profil był później zmieniany.",
            "basketball_position": bball_profile.get("primary_position") or user.basketball_position,
            "age": user.age,
            "training_experience": user.training_experience,
            "availability": availability or None,
            "locations": locations_list or None,
            "team_training_days": team_days or None,
            "team_training_schedule": team_schedule or None,
            "upcoming_games": [
                {
                    "id": g.id,
                    "opponent": g.opponent,
                    "game_date": g.game_date.isoformat() if g.game_date else None,
                    "venue": g.venue,
                }
                for g in upcoming_games
            ],
        },
        "missing_inputs": missing_inputs,
    }

    # C. Priorytety (wszystkie 10 kategorii)
    profile_by_key: dict[str, dict[str, Any]] = {}
    if has_full_priority_profile:
        for entry in saved_priority_profile:
            if isinstance(entry, dict):
                sk = _normalize_skill_key(entry.get("skill_key")) or str(entry.get("skill_key") or "")
                if sk:
                    profile_by_key[sk] = entry
    top_by_key: dict[str, dict[str, Any]] = {}
    for p in saved_priorities:
        if isinstance(p, dict):
            sk = _normalize_skill_key(p.get("skill_key")) or str(p.get("skill_key") or "")
            if sk:
                top_by_key[sk] = p

    all_priorities_report: list[dict[str, Any]] = []
    for sk, meta in _SKILL_META.items():
        saved_entry = profile_by_key.get(sk)
        top_entry = top_by_key.get(sk)
        if saved_entry is not None:
            all_priorities_report.append({
                "skill_key": sk,
                "label": saved_entry.get("label") or meta["label"],
                "recommended_priority": saved_entry.get("recommended_priority"),
                "user_priority": saved_entry.get("user_priority"),
                "effective_priority": saved_entry.get("effective_priority"),
                "is_manual_override": bool(saved_entry.get("is_manual_override")),
                "is_unassessed": saved_entry.get("is_unassessed"),
                "confidence": saved_entry.get("confidence"),
                "sources": saved_entry.get("sources") if isinstance(saved_entry.get("sources"), list) else [],
                "rationale": saved_entry.get("rationale"),
                "available_drills_count": saved_entry.get("available_drills_count"),
                "total_catalog_drills_count": saved_entry.get("total_catalog_drills_count"),
                "is_top_3": sk in top_by_key,
                "top_rank": top_entry.get("rank") if top_entry else None,
                "data_origin": "saved_in_plan",
                "data_status": "present",
            })
        elif top_entry is not None:
            all_priorities_report.append({
                "skill_key": sk,
                "label": top_entry.get("label") or meta["label"],
                "recommended_priority": top_entry.get("recommended_priority"),
                "user_priority": top_entry.get("user_priority"),
                "effective_priority": top_entry.get("effective_priority"),
                "is_manual_override": bool(top_entry.get("is_manual_override")),
                "is_unassessed": top_entry.get("is_unassessed"),
                "confidence": top_entry.get("confidence"),
                "sources": top_entry.get("sources") if isinstance(top_entry.get("sources"), list) else [],
                "rationale": top_entry.get("rationale"),
                "available_drills_count": None,
                "total_catalog_drills_count": None,
                "is_top_3": True,
                "top_rank": top_entry.get("rank"),
                "data_origin": "saved_in_plan",
                "data_status": "partial_legacy_top_only",
            })
        else:
            all_priorities_report.append({
                "skill_key": sk,
                "label": meta["label"],
                "recommended_priority": None,
                "user_priority": None,
                "effective_priority": None,
                "is_manual_override": False,
                "is_unassessed": None,
                "confidence": None,
                "sources": [],
                "rationale": None,
                "available_drills_count": None,
                "total_catalog_drills_count": None,
                "is_top_3": False,
                "top_rank": None,
                "data_origin": "missing_in_plan",
                "data_status": "missing_in_legacy_plan",
            })

    priorities_section = {
        "has_full_10_category_profile": has_full_priority_profile,
        "top_priorities": saved_priorities,
        "all_categories": all_priorities_report,
    }

    # D. Wybrane drille (zapisane wystąpienia + pełne dane kanoniczne z katalogu)
    drills_map: dict[str, dict[str, Any]] = {}
    skill_to_scheduled_drills: dict[str, list[dict[str, Any]]] = {sk: [] for sk in _SKILL_META}
    skill_counts_week: dict[str, int] = {}

    for act in weekly_schedule:
        if not isinstance(act, dict):
            continue
        day_name = act.get("day")
        act_title = act.get("title")
        act_type = act.get("activity_type")
        act_loc = act.get("location_type")
        act_participants = act.get("participants_count")
        for d in (act.get("drills") or []):
            if not isinstance(d, dict):
                continue
            did = str(d.get("drill_id") or "")
            if not did:
                continue
            canonical = get_basketball_drill(did)
            cat_name = (canonical or {}).get("category") or d.get("category") or ""
            matched_skills = _skill_keys_for_category(cat_name)
            for sk in matched_skills:
                skill_to_scheduled_drills[sk].append({
                    "drill_id": did,
                    "name": d.get("name") or (canonical or {}).get("name"),
                    "day": day_name,
                    "activity_type": act_type,
                })
                skill_counts_week[sk] = skill_counts_week.get(sk, 0) + 1

            occ = {
                "day": day_name,
                "activity_id": act.get("activity_id"),
                "activity_type": act_type,
                "activity_title": act_title,
                "location_type": act_loc,
                "participants_count": act_participants,
                "saved_parameters": {
                    "sets": d.get("sets"),
                    "repetitions": d.get("repetitions"),
                    "duration": d.get("duration"),
                    "estimated_duration_minutes": d.get("estimated_duration_minutes"),
                    "participant_variant_applied": d.get("participant_variant_applied"),
                    "variant_note": d.get("variant_note"),
                    "measurement": d.get("measurement"),
                    "target_criteria": d.get("target_criteria"),
                    "progression_rule": d.get("progression_rule"),
                },
                "data_origin": "saved_in_plan",
            }
            if did not in drills_map:
                drills_map[did] = {
                    "drill_id": did,
                    "matched_skill_keys": matched_skills,
                    "scheduled_occurrences": [occ],
                    "canonical_catalog_entry": canonical,
                    "catalog_status": "present" if canonical is not None else "missing_from_catalog",
                    "catalog_data_origin": "enriched_from_current_catalog" if canonical is not None else "missing",
                }
            else:
                drills_map[did]["scheduled_occurrences"].append(occ)

    selected_drills_section = {
        "unique_drills_count": len(drills_map),
        "total_scheduled_drill_slots": sum(len(v["scheduled_occurrences"]) for v in drills_map.values()),
        "drills": list(drills_map.values()),
    }

    # E. Diagnostyka generatora + kontrola pokrycia priorytetów (tydzień vs cały cykl)
    active_conds = saved_conditions or _detect_available_conditions(user, None)
    saved_cycle_plan = reconciled_plan.get("cycle_priority_plan")
    if not isinstance(saved_cycle_plan, list) or not saved_cycle_plan:
        saved_cycle_plan = _build_cycle_priority_plan(
            horizon_weeks=int(row.horizon_weeks or 6),
            weekly_schedule=weekly_schedule,
            priority_profile=all_priorities_report,
        )
    cycle_weeks_by_skill: dict[str, list[int]] = {sk: [] for sk in _SKILL_META}
    for wk_entry in saved_cycle_plan:
        if not isinstance(wk_entry, dict):
            continue
        wk_num = int(wk_entry.get("week") or 0)
        for sk in (wk_entry.get("focus_skill_keys") or []):
            if sk in cycle_weeks_by_skill and wk_num > 0 and wk_num not in cycle_weeks_by_skill[sk]:
                cycle_weeks_by_skill[sk].append(wk_num)

    categories_without_drills: list[dict[str, Any]] = []
    priority_coverage: list[dict[str, Any]] = []

    for p_entry in all_priorities_report:
        sk = p_entry["skill_key"]
        eff = p_entry.get("effective_priority")
        is_top = bool(p_entry.get("is_top_3"))
        is_high = eff is not None and int(eff) >= 6
        scheduled_items = skill_to_scheduled_drills.get(sk, [])
        planned_weeks = cycle_weeks_by_skill.get(sk, [])
        cat_set = set(_SKILL_META[sk]["categories"])
        matching_catalog = [d for d in catalog if d.get("category") in cat_set]
        compat_catalog = [
            d for d in matching_catalog
            if any(_drill_compatible_with_condition(d, c) for c in active_conds)
        ]

        if len(compat_catalog) == 0:
            categories_without_drills.append({
                "skill_key": sk,
                "label": p_entry["label"],
                "conditions_checked": active_conds,
                "total_catalog_drills": len(matching_catalog),
            })

        if scheduled_items:
            cov_status = "covered"
            cov_reason = f"Pokryte w bieżącym tygodniu ({len(scheduled_items)} przypisanych wystąpień)."
        elif len(compat_catalog) == 0:
            cov_status = "not_covered_no_matching_drills_for_conditions"
            cov_reason = (
                f"Brak drillów dla tej kategorii zgodnych z warunkami ({', '.join(active_conds)}) "
                f"w katalogu (łącznie w katalogu: {len(matching_catalog)})."
            )
        elif is_top or is_high:
            cov_status = "not_covered_budget_or_rotation"
            cycle_note = (
                f" Wskazana jako proponowany fokus na tygodnie {', '.join(str(w) for w in planned_weeks)} (bez przypisanych drillów)."
                if planned_weeks
                else ""
            )
            cov_reason = (
                "Kategoria ma wysoki priorytet, ale nie ma przypisanych drillów w bieżącym tygodniu "
                f"(budżet czasu lub dostępność uczestników).{cycle_note}"
            )
        elif planned_weeks:
            cov_status = "planned_focus_in_cycle"
            cov_reason = (
                f"Proponowany przyszły fokus na tygodnie: {', '.join(str(w) for w in planned_weeks)} "
                "— bez przypisanych jeszcze drillów (nie stanowi zrealizowanego pokrycia w cyklu)."
            )
        else:
            cov_status = "low_priority_not_scheduled"
            cov_reason = (
                "Niższy priorytet (< 5) — pominięty na rzecz wyższych priorytetów bez sztucznego zwiększania objętości."
                if eff is not None
                else "Brak zapisanej wartości priorytetu w starszym planie."
            )

        priority_coverage.append({
            "skill_key": sk,
            "label": p_entry["label"],
            "effective_priority": eff,
            "is_top_3": is_top,
            "is_high_priority": is_high,
            "covered_in_weekly_schedule": bool(scheduled_items),
            "covered_in_cycle": bool(scheduled_items),
            "has_planned_focus_in_cycle": bool(planned_weeks),
            "planned_cycle_weeks": planned_weeks,
            "scheduled_drill_count": len(scheduled_items),
            "scheduled_drill_ids": [item["drill_id"] for item in scheduled_items],
            "available_catalog_drills_for_conditions": len(compat_catalog),
            "coverage_status": cov_status,
            "explanation": cov_reason,
        })

    cycle_coverage_summary = {
        "cycle_weeks": int(row.horizon_weeks or 6),
        "covered_this_week_count": sum(1 for c in priority_coverage if c["coverage_status"] == "covered"),
        "planned_focus_in_cycle_count": sum(1 for c in priority_coverage if c["coverage_status"] == "planned_focus_in_cycle"),
        "high_priority_not_in_week_count": sum(
            1 for c in priority_coverage if c["is_high_priority"] and not c["covered_in_weekly_schedule"]
        ),
        "high_priority_skipped_count": sum(
            1 for c in priority_coverage
            if c["is_high_priority"] and not c["covered_in_cycle"]
        ),
        "cycle_priority_plan": saved_cycle_plan,
    }

    skill_distribution_by_week = [
        {
            "week": int(row.current_week or 1),
            "data_origin": "saved_in_plan",
            "total_drills": sum(skill_counts_week.values()),
            "by_skill_key": {
                sk: {
                    "label": _SKILL_META[sk]["label"],
                    "count": skill_counts_week.get(sk, 0),
                }
                for sk in _SKILL_META
                if skill_counts_week.get(sk, 0) > 0
            },
        }
    ]

    generator_diagnostics = {
        "confidence": reconciled_plan.get("confidence"),
        "confidence_explanation": reconciled_plan.get("confidence_explanation"),
        "reliability_warnings": reconciled_plan.get("reliability_warnings") if isinstance(reconciled_plan.get("reliability_warnings"), list) else [],
        "data_gaps": reconciled_plan.get("data_gaps") if isinstance(reconciled_plan.get("data_gaps"), list) else [],
        "data_sources": reconciled_plan.get("data_sources") if isinstance(reconciled_plan.get("data_sources"), list) else [],
        "categories_without_matching_drills": categories_without_drills,
        "priority_coverage": priority_coverage,
        "cycle_coverage_summary": cycle_coverage_summary,
        "skill_distribution_by_week": skill_distribution_by_week,
        "skill_assignment_note": (
            "Generator nie zapisuje osobnego pola matched_skill_key przy każdym drillu w plan_json; "
            "powiązanie drill -> kategoria umiejętności w raporcie jest odtwarzane deterministycznie z kanonicznej kategorii drilla i _SKILL_META."
        ),
        "provenance": {
            "saved_in_plan": "Pola plan_info, generator_inputs.saved_in_plan, priorities i scheduled_occurrences pochodzą z zapisanego rekordu planu (plan_json).",
            "enriched_from_current_catalog": "Pełne opisy, instrukcje, sprzęt, błędy i warianty w selected_drills pochodzą z aktualnego katalogu app/sports/drills.py.",
            "current_db_state": "execution_summary i current_user_profile_context odczytano z aktualnego stanu bazy (bez modyfikacji danych).",
        },
    }

    return {
        "export_schema_version": "1.0",
        "exported_at": datetime.now(_TZ_WARSAW).isoformat(),
        "plan_info": plan_info,
        "generator_inputs": generator_inputs,
        "priorities": priorities_section,
        "selected_drills": selected_drills_section,
        "generator_diagnostics": generator_diagnostics,
    }


def build_basketball_plan_diagnostic_txt(report: dict[str, Any]) -> str:
    """Format the diagnostic basketball plan export as human-readable UTF-8 text."""
    lines: list[str] = []
    pi = report.get("plan_info") or {}
    gi = report.get("generator_inputs") or {}
    pr = report.get("priorities") or {}
    sd = report.get("selected_drills") or {}
    dg = report.get("generator_diagnostics") or {}

    lines.append("EVOLVE — RAPORT DIAGNOSTYCZNY PLANU KOSZYKARSKIEGO")
    lines.append("=" * 56)
    lines.append(f"Wyeksportowano: {report.get('exported_at') or 'brak'}")
    lines.append("")

    lines.append("A. INFORMACJE O PLANIE (zapisane w planie)")
    lines.append("-" * 56)
    lines.append(f"ID planu: {pi.get('plan_id')} | Wersja: {pi.get('version')} | Status: {pi.get('status')}")
    lines.append(f"Horyzont: tydzień {pi.get('current_week')} z {pi.get('horizon_weeks')} | Cel: {pi.get('primary_goal') or 'brak'}")
    lines.append(f"Data wygenerowania: {pi.get('created_at') or 'brak'} | Ostatnia aktualizacja: {pi.get('updated_at') or 'brak'}")
    lines.append("")
    for act in (pi.get("weekly_schedule") or []):
        win = act.get("time_window") or {}
        win_str = f"{win.get('start')}–{win.get('end')}" if isinstance(win, dict) and win.get("start") else "brak godzin"
        lines.append(
            f"  • {act.get('day')} | {act.get('activity_type')} | {act.get('title')} "
            f"[{win_str}, {act.get('duration_minutes') or 0} min, miejsce: {act.get('location_type') or 'brak'}]"
        )
        for d in (act.get("drills") or []):
            lines.append(
                f"      - {d.get('name')} ({d.get('drill_id')}) | {d.get('sets')} x {d.get('repetitions')} "
                f"| {d.get('duration')} | wariant: {d.get('participant_variant_applied') or 'standard'}"
            )
    lines.append("")

    lines.append("B. DANE WEJŚCIOWE GENERATORA")
    lines.append("-" * 56)
    saved_in = gi.get("saved_in_plan") or {}
    cur_ctx = gi.get("current_user_profile_context") or {}
    lines.append(f"[Zapisane w planie] Warunki: {', '.join(saved_in.get('conditions') or []) or 'brak'}")
    lines.append(f"[Zapisane w planie] Osoby wg dni: {saved_in.get('day_participants') or 'brak'}")
    lines.append(f"[Bieżący profil DB] Pozycja: {cur_ctx.get('basketball_position') or 'brak'} | Wiek: {cur_ctx.get('age') or 'brak'}")
    if gi.get("missing_inputs"):
        lines.append(f"Brakujące dane wejściowe: {', '.join(gi['missing_inputs'])}")
    lines.append("")

    lines.append("C. PRIORYTETY (10 KATEGORII)")
    lines.append("-" * 56)
    for item in (pr.get("all_categories") or []):
        lines.append(
            f"  • {item.get('label')} ({item.get('skill_key')}): "
            f"efektywny={item.get('effective_priority')} (rek={item.get('recommended_priority')}, "
            f"ręczny={item.get('user_priority') if item.get('is_manual_override') else 'nie'}) | "
            f"pewność={item.get('confidence') or 'brak'} | status={item.get('data_status')}"
        )
    lines.append("")

    lines.append("D. WYBRANE DRILLE (kanoniczne dane z katalogu + parametry planu)")
    lines.append("-" * 56)
    for entry in (sd.get("drills") or []):
        cat_e = entry.get("canonical_catalog_entry") or {}
        lines.append(f"  • {cat_e.get('name') or entry.get('drill_id')} [{cat_e.get('category') or 'brak kategorii'}]")
        lines.append(f"      Cel: {cat_e.get('goal') or 'brak'}")
        lines.append(f"      Uczestnicy: {cat_e.get('recommended_participants') or 'brak'} | Pomiar: {cat_e.get('measurement') or 'brak'}")
    lines.append("")

    lines.append("E. DIAGNOSTYKA GENERATORA I POKRYCIE PRIORYTETÓW")
    lines.append("-" * 56)
    lines.append(f"Pewność planu: {dg.get('confidence') or 'brak'} — {dg.get('confidence_explanation') or ''}")
    for warn in (dg.get("reliability_warnings") or []):
        lines.append(f"  [Ostrzeżenie] {warn}")
    lines.append("Pokrycie kategorii priorytetów w bieżącym tygodniu:")
    for cov in (dg.get("priority_coverage") or []):
        lines.append(
            f"  • {cov.get('label')} ({cov.get('skill_key')}): prio={cov.get('effective_priority')} | "
            f"status={cov.get('coverage_status')} | drille={cov.get('scheduled_drill_count')} — {cov.get('explanation')}"
        )
    lines.append("")
    lines.append("Koniec raportu diagnostycznego EVOLVE.")
    return "\n".join(lines)


def _locate_activity_and_drill(
    plan_payload: dict[str, Any],
    *,
    activity_id: str,
    drill_index: int = 0,
    drill_id: Optional[str] = None,
) -> tuple[dict[str, Any], int, dict[str, Any]]:
    """Locate a scheduled activity and a specific drill slot without mutating anything."""
    schedule = plan_payload.get("weekly_schedule")
    if not isinstance(schedule, list):
        raise ValueError("Plan nie zawiera harmonogramu tygodniowego.")
    target_act = next(
        (act for act in schedule if isinstance(act, dict) and str(act.get("activity_id") or "") == activity_id),
        None,
    )
    if target_act is None:
        raise ValueError(f"Nie znaleziono aktywności '{activity_id}' w harmonogramie.")
    drills = target_act.get("drills")
    if not isinstance(drills, list) or not drills:
        raise ValueError("Wybrana aktywność nie zawiera żadnych drillów.")

    idx = int(drill_index)
    if 0 <= idx < len(drills):
        if drill_id is None or str(drills[idx].get("drill_id") or "") == drill_id:
            return target_act, idx, drills[idx]
    if drill_id:
        for i, d in enumerate(drills):
            if isinstance(d, dict) and str(d.get("drill_id") or "") == drill_id:
                return target_act, i, d
    raise ValueError("Nie znaleziono wskazanego drilla w tej aktywności.")


def _recompute_activity_timing(activity: dict[str, Any]) -> None:
    """Recalculate duration_minutes and time_breakdown for a single edited activity using the canonical formula."""
    drills = [d for d in (activity.get("drills") or []) if isinstance(d, dict)]
    tb = activity.get("time_breakdown")
    if isinstance(tb, dict):
        target = int(tb.get("target_minutes") or activity.get("duration_minutes") or 45)
        new_tb = _compute_session_time_breakdown(
            drills,
            warmup_minutes=int(tb.get("warmup_minutes") or 0),
            cooldown_minutes=int(tb.get("cooldown_minutes") or 0),
            target_minutes=target,
        )
        activity["time_breakdown"] = new_tb
        activity["duration_minutes"] = new_tb["total_estimated_minutes"]
    else:
        activity["duration_minutes"] = sum(max(1, int(d.get("estimated_duration_minutes") or 5)) for d in drills)


def _available_variants_for_drill(canonical: Optional[dict[str, Any]], participants_count: int) -> list[dict[str, str]]:
    """Return only real, verified variants available for the canonical drill."""
    if not canonical:
        return []
    variants: list[dict[str, str]] = [{"code": "standard", "label": "Standardowy"}]
    if str(canonical.get("easier_variant") or "").strip():
        variants.append({"code": "easier", "label": "Łatwiejszy", "note": str(canonical["easier_variant"]).strip()})
    if str(canonical.get("harder_variant") or "").strip():
        variants.append({"code": "harder", "label": "Trudniejszy", "note": str(canonical["harder_variant"]).strip()})
    p_mode = str(canonical.get("participant_mode") or "unknown")
    if p_mode == "solo_or_partner":
        if str(canonical.get("solo_variant") or "").strip():
            variants.append({"code": "solo", "label": "Wariant solo (1 os.)", "note": str(canonical["solo_variant"]).strip()})
        if participants_count >= 2:
            variants.append({"code": "partner", "label": "Wariant z partnerem (2+ os.)"})
    return variants


def suggest_basketball_drill_alternatives(
    plan_payload: dict[str, Any],
    *,
    activity_id: str,
    drill_index: int = 0,
    drill_id: Optional[str] = None,
    limit: int = 8,
) -> dict[str, Any]:
    """Suggest compatible alternative drills for a single drill slot in the active plan."""
    target_act, idx, current_drill = _locate_activity_and_drill(
        plan_payload,
        activity_id=activity_id,
        drill_index=drill_index,
        drill_id=drill_id,
    )
    current_id = str(current_drill.get("drill_id") or "")
    canonical_current = get_basketball_drill(current_id)
    current_cat = str((canonical_current or {}).get("category") or current_drill.get("category") or "")
    current_level = str((canonical_current or {}).get("level") or current_drill.get("level") or LEVEL_INTERMEDIATE)
    current_skills = set(_skill_keys_for_category(current_cat))

    participants_count = int(target_act.get("participants_count") or 1)
    day_cond = str(target_act.get("location_type") or "boisko")
    is_micro = target_act.get("activity_type") == "pre_post_practice_micro"
    other_ids = {
        str(d.get("drill_id") or "")
        for i, d in enumerate(target_act.get("drills") or [])
        if i != idx and isinstance(d, dict)
    }

    level_rank = {LEVEL_BEGINNER: 0, LEVEL_INTERMEDIATE: 1, LEVEL_ADVANCED: 2}
    cur_lvl_val = level_rank.get(current_level, 1)

    scored: list[tuple[tuple[int, int, int, str], dict[str, Any]]] = []
    for cand in list_basketball_drills():
        cid = str(cand.get("id") or "")
        if not cid or cid == current_id or cid in other_ids:
            continue
        if not _drill_compatible_with_participants(cand, participants_count):
            continue
        if not _drill_compatible_with_condition(cand, day_cond):
            continue
        est_min, _ = _estimate_drill_duration_minutes(cand)
        if is_micro and est_min > 12:
            continue

        cand_cat = str(cand.get("category") or "")
        cand_skills = set(_skill_keys_for_category(cand_cat))
        same_cat = cand_cat == current_cat
        same_skill = bool(current_skills & cand_skills)
        if not same_cat and not same_skill:
            continue

        cand_lvl = str(cand.get("level") or LEVEL_INTERMEDIATE)
        lvl_diff = abs(level_rank.get(cand_lvl, 1) - cur_lvl_val)

        reasons: list[str] = []
        if same_cat:
            reasons.append(f"Ta sama kategoria ({cand_cat})")
        else:
            skill_labels = [_SKILL_META[sk]["label"] for sk in (current_skills & cand_skills) if sk in _SKILL_META]
            reasons.append(f"Zbliżona umiejętność ({', '.join(skill_labels) or cand_cat})")
        if participants_count <= 1:
            reasons.append("wykonalny solo (1 os.)")
        else:
            reasons.append(f"zgodny z {participants_count} os.")
        reasons.append(f"warunki: {day_cond}")
        if lvl_diff == 0:
            reasons.append(f"ten sam poziom ({cand_lvl})")

        sort_key = (
            0 if same_cat else 1,
            lvl_diff,
            abs(est_min - int(current_drill.get("estimated_duration_minutes") or est_min)),
            cid,
        )
        scored.append((
            sort_key,
            {
                "drill_id": cid,
                "name": cand.get("name"),
                "category": cand_cat,
                "level": cand_lvl,
                "sets": cand.get("sets"),
                "repetitions": cand.get("repetitions"),
                "estimated_duration_minutes": est_min,
                "participant_mode": cand.get("participant_mode"),
                "min_participants": cand.get("min_participants"),
                "recommended_participants": cand.get("recommended_participants"),
                "measurement": cand.get("measurement"),
                "result_type": cand.get("result_type"),
                "goal": cand.get("goal"),
                "location": cand.get("location"),
                "equipment": cand.get("equipment") or [],
                "match_reason": ", ".join(reasons) + ".",
            },
        ))

    scored.sort(key=lambda item: item[0])
    alternatives = [item[1] for item in scored[:limit]]

    return {
        "activity_id": activity_id,
        "drill_index": idx,
        "current_drill_id": current_id,
        "participants_count": participants_count,
        "location_type": day_cond,
        "available_variants": _available_variants_for_drill(canonical_current, participants_count),
        "alternatives": alternatives,
    }


def update_single_drill_in_plan(
    plan_payload: dict[str, Any],
    *,
    activity_id: str,
    drill_index: int = 0,
    drill_id: Optional[str] = None,
    variant: Optional[str] = None,
    sets: Optional[str] = None,
    repetitions: Optional[str] = None,
    estimated_duration_minutes: Optional[int] = None,
    replace_with_drill_id: Optional[str] = None,
) -> dict[str, Any]:
    """Edit parameters or replace a single drill slot in-place without touching any other day/activity."""
    updated_plan = json.loads(json.dumps(plan_payload, ensure_ascii=False))
    target_act, idx, current_drill = _locate_activity_and_drill(
        updated_plan,
        activity_id=activity_id,
        drill_index=drill_index,
        drill_id=drill_id,
    )
    participants_count = int(target_act.get("participants_count") or 1)
    day_cond = str(target_act.get("location_type") or "boisko")

    if replace_with_drill_id:
        new_canonical = get_basketball_drill(replace_with_drill_id)
        if not new_canonical:
            raise ValueError(f"Nieznany drill '{replace_with_drill_id}' w katalogu.")
        if not _drill_compatible_with_participants(new_canonical, participants_count):
            raise ValueError(
                f"Drill „{new_canonical.get('name')}” wymaga większej liczby osób ({new_canonical.get('recommended_participants')}) niż zaplanowane {participants_count} os."
            )
        if not _drill_compatible_with_condition(new_canonical, day_cond):
            raise ValueError(
                f"Drill „{new_canonical.get('name')}” nie jest kompatybilny z warunkami ({day_cond})."
            )
        formatted = _format_drill_entry(
            new_canonical,
            difficulty_bias="standard",
            participants_count=participants_count,
        )
        formatted["replaced_from_drill_id"] = current_drill.get("drill_id")
        target_act["drills"][idx] = formatted
        _recompute_activity_timing(target_act)
        return updated_plan

    canonical = get_basketball_drill(str(current_drill.get("drill_id") or ""))
    if variant is not None:
        v_code = variant.strip().lower()
        avail_codes = {v["code"]: v for v in _available_variants_for_drill(canonical, participants_count)}
        if v_code not in avail_codes:
            raise ValueError(f"Wariant '{variant}' nie jest dostępny dla tego drilla przy {participants_count} os.")
        if v_code == "standard":
            current_drill["selected_difficulty_variant"] = "standard"
            if str((canonical or {}).get("participant_mode") or "") == "solo_or_partner":
                if participants_count <= 1 and canonical and canonical.get("solo_variant"):
                    current_drill["participant_variant_applied"] = "solo"
                    current_drill["variant_note"] = str(canonical["solo_variant"]).strip()
                else:
                    current_drill["participant_variant_applied"] = "partner" if participants_count >= 2 else "solo"
                    current_drill["variant_note"] = ""
            else:
                current_drill["variant_note"] = ""
        elif v_code == "easier":
            current_drill["selected_difficulty_variant"] = "easier"
            current_drill["variant_note"] = f"Wariant łatwiejszy: {avail_codes['easier']['note']}"
        elif v_code == "harder":
            current_drill["selected_difficulty_variant"] = "harder"
            current_drill["variant_note"] = f"Wariant trudniejszy: {avail_codes['harder']['note']}"
        elif v_code == "solo":
            current_drill["participant_variant_applied"] = "solo"
            current_drill["variant_note"] = avail_codes["solo"].get("note") or ""
        elif v_code == "partner":
            current_drill["participant_variant_applied"] = "partner"
            current_drill["variant_note"] = "Wariant z partnerem."

    params_changed = False
    if sets is not None:
        cleaned_sets = sets.strip()
        if not cleaned_sets:
            raise ValueError("Pole serii nie może być puste.")
        if cleaned_sets != str(current_drill.get("sets") or ""):
            current_drill["sets"] = cleaned_sets
            params_changed = True

    if repetitions is not None:
        cleaned_reps = repetitions.strip()
        if not cleaned_reps:
            raise ValueError("Pole powtórzeń/dystansu/czasu nie może być puste.")
        if cleaned_reps != str(current_drill.get("repetitions") or ""):
            current_drill["repetitions"] = cleaned_reps
            params_changed = True

    if estimated_duration_minutes is not None:
        est = max(1, min(120, int(estimated_duration_minutes)))
        current_drill["estimated_duration_minutes"] = est
        current_drill["duration"] = f"~{est} min (ręcznie)"
        current_drill["duration_is_estimate"] = False
    elif params_changed and current_drill.get("duration_is_estimate", True):
        re_est, _ = _estimate_drill_duration_minutes(current_drill)
        current_drill["estimated_duration_minutes"] = re_est
        current_drill["duration"] = f"~{re_est} min (szac.)"

    _recompute_activity_timing(target_act)
    return updated_plan
