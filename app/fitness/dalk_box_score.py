"""Deterministic parser and validation for DALK box-score tables."""

import csv
import re
import unicodedata
from typing import Any, Optional


_HEADER_FIELDS = {
    "no": "jersey_number",
    "player": "player_name",
    "mins": "minutes",
    "pts": "points",
    "2pm": "two_pm",
    "2pa": "two_pa",
    "2p%": "two_pct_reported",
    "3pm": "three_pm",
    "3pa": "three_pa",
    "3p%": "three_pct_reported",
    "ftm": "ftm",
    "fta": "fta",
    "ft%": "ft_pct_reported",
    "def": "def_rebounds",
    "off": "off_rebounds",
    "reb": "rebounds",
    "ast": "assists",
    "blk": "blocks",
    "stl": "steals",
    "to": "turnovers",
    "pf": "fouls",
    "eff": "efficiency",
}
_REQUIRED_HEADERS = frozenset(_HEADER_FIELDS)
_COUNT_FIELDS = (
    "points", "two_pm", "two_pa", "three_pm", "three_pa", "ftm", "fta",
    "def_rebounds", "off_rebounds", "rebounds", "assists", "blocks",
    "steals", "turnovers", "fouls",
)
_ADDITIVE_FIELDS = ("minutes_seconds", *_COUNT_FIELDS, "efficiency")
_DELIMITERS = ("\t", ";", ",")


def _header_key(value: str) -> str:
    return re.sub(r"\s+", "", value.replace("\ufeff", "").strip()).casefold()


def _split_line(line: str, delimiter: str) -> list[str]:
    try:
        return next(csv.reader([line], delimiter=delimiter, skipinitialspace=True, strict=True))
    except (csv.Error, StopIteration):
        return []


def _find_header(line: str) -> tuple[list[str], str] | None:
    for delimiter in _DELIMITERS:
        cells = _split_line(line, delimiter)
        keys = [_header_key(cell) for cell in cells]
        if len(keys) == len(_HEADER_FIELDS) and set(keys) == _REQUIRED_HEADERS:
            return cells, delimiter
    return None


def _looks_like_header(line: str) -> bool:
    for delimiter in _DELIMITERS:
        keys = {_header_key(cell) for cell in _split_line(line, delimiter)}
        if "player" in keys and len(keys & _REQUIRED_HEADERS) >= len(_REQUIRED_HEADERS) - 2:
            return True
    return False


def _integer(
    value: str,
    label: str,
    errors: list[str],
    *,
    optional: bool = False,
    allow_negative: bool = False,
) -> Optional[int]:
    raw = value.strip()
    if not raw and optional:
        return None
    try:
        number = float(raw.replace(",", "."))
        lower_bound = -10000 if allow_negative else 0
        if not number.is_integer() or number < lower_bound or number > 10000:
            raise ValueError
        return int(number)
    except ValueError:
        expected = "liczby całkowitej" if allow_negative else "nieujemnej liczby całkowitej"
        errors.append(f"{label}: oczekiwano {expected}.")
        return None


def _minutes(value: str, errors: list[str]) -> Optional[int]:
    raw = value.strip()
    if not raw:
        return None
    if ":" in raw:
        parts = raw.split(":")
        if len(parts) != 2 or not all(part.isdigit() for part in parts):
            errors.append("Mins: oczekiwano minut lub formatu MM:SS.")
            return None
        minutes, seconds = (int(part) for part in parts)
        if seconds >= 60:
            errors.append("Mins: sekundy w formacie MM:SS muszą być mniejsze niż 60.")
            return None
        total_seconds = minutes * 60 + seconds
    else:
        try:
            minutes_value = float(raw.replace(",", "."))
            if not 0 <= minutes_value <= 120:
                raise ValueError
            total_seconds = round(minutes_value * 60)
        except ValueError:
            errors.append("Mins: oczekiwano nieujemnej liczby minut.")
            return None
    if total_seconds > 7200:
        errors.append("Mins: czas zawodnika przekracza 120 minut.")
        return None
    return total_seconds


def _percentage(value: str, label: str, errors: list[str]) -> Optional[float]:
    raw = value.strip().replace("%", "").strip()
    if not raw:
        return None
    try:
        result = float(raw.replace(",", "."))
        if not 0 <= result <= 100:
            raise ValueError
        return result
    except ValueError:
        errors.append(f"{label}: oczekiwano wartości od 0 do 100% lub pustego pola.")
        return None


def _computed_pct(made: int, attempts: int) -> Optional[float]:
    return round(made / attempts * 100, 1) if attempts else None


def _parse_stats(cells: dict[str, str], label: str, errors: list[str]) -> dict[str, Any]:
    jersey = _integer(cells["jersey_number"], f"{label}, No", errors, optional=True)
    if jersey is not None and jersey > 99:
        errors.append(f"{label}, No: numer koszulki musi mieścić się w zakresie 0–99.")
    minutes_seconds = _minutes(cells["minutes"], errors)
    stats: dict[str, Any] = {
        "jersey_number": jersey,
        "minutes_seconds": minutes_seconds,
    }
    for field in _COUNT_FIELDS:
        stats[field] = _integer(cells[field], f"{label}, {field}", errors)
    stats["efficiency"] = _integer(
        cells["efficiency"], f"{label}, Eff", errors, optional=True, allow_negative=True
    )

    stats["two_pct_reported"] = _percentage(cells["two_pct_reported"], f"{label}, 2P%", errors)
    stats["three_pct_reported"] = _percentage(cells["three_pct_reported"], f"{label}, 3P%", errors)
    stats["ft_pct_reported"] = _percentage(cells["ft_pct_reported"], f"{label}, FT%", errors)

    made_attempts = (
        ("2PM", "two_pm", "two_pa", "two_pct_reported"),
        ("3PM", "three_pm", "three_pa", "three_pct_reported"),
        ("FTM", "ftm", "fta", "ft_pct_reported"),
    )
    for display, made_field, attempts_field, reported_field in made_attempts:
        made, attempts = stats[made_field], stats[attempts_field]
        if made is not None and attempts is not None and made > attempts:
            errors.append(f"{label}: {display} nie może przekraczać liczby prób.")
        reported = stats[reported_field]
        calculated = _computed_pct(made or 0, attempts or 0)
        stats[reported_field.replace("_reported", "")] = calculated
        if attempts == 0:
            if reported is not None and reported > 0:
                errors.append(f"{label}: {display} ma 0 prób, więc skuteczność nie jest mierzalna.")
        elif reported is not None and calculated is not None and abs(reported - calculated) > 1:
            errors.append(
                f"{label}: podane {display[:-1]}% ({reported:g}%) różni się od wyliczonego "
                f"wyniku ({calculated:g}%)."
            )

    if stats["def_rebounds"] is not None and stats["off_rebounds"] is not None and stats["rebounds"] is not None:
        if stats["rebounds"] != stats["def_rebounds"] + stats["off_rebounds"]:
            errors.append(f"{label}: REB musi być sumą DEF i OFF.")
    expected_points = 2 * (stats["two_pm"] or 0) + 3 * (stats["three_pm"] or 0) + (stats["ftm"] or 0)
    if stats["points"] is not None and stats["points"] != expected_points:
        errors.append(f"{label}: Pts nie zgadza się z 2PM×2 + 3PM×3 + FTM.")
    return stats


def _totals_key(player_name: str) -> bool:
    normalized = re.sub(r"[^a-z]", "", player_name.casefold())
    return normalized in {"total", "totals", "teamtotal", "teamtotals"}


def _team_label(value: str) -> str:
    label = value.strip().strip("[]")
    if label.casefold().startswith("team:"):
        label = label.split(":", 1)[1].strip()
    return label[:120]


def _validate_totals(team: dict[str, Any], errors: list[str]) -> None:
    totals = team.get("totals")
    players = team["players"]
    if not totals:
        return
    team_label = team.get("name") or f"Drużyna {team['team_index'] + 1}"
    for field in _ADDITIVE_FIELDS:
        total_value = totals.get(field)
        if total_value is None:
            continue
        values = [player["stats"].get(field) for player in players]
        if any(value is None for value in values):
            continue
        actual = sum(values)
        tolerance = 1 if field == "minutes_seconds" else 0
        if abs(total_value - actual) > tolerance:
            errors.append(
                f"{team_label}: Totals dla {field} ({total_value}) nie zgadza się z sumą zawodników ({actual})."
            )
    for made_field, attempts_field, pct_field, label in (
        ("two_pm", "two_pa", "two_pct", "2P%"),
        ("three_pm", "three_pa", "three_pct", "3P%"),
        ("ftm", "fta", "ft_pct", "FT%"),
    ):
        reported = totals.get(pct_field + "_reported")
        made, attempts = totals.get(made_field), totals.get(attempts_field)
        if reported is None or made is None or attempts is None or attempts == 0:
            continue
        calculated = _computed_pct(made, attempts)
        if calculated is not None and abs(reported - calculated) > 1:
            errors.append(
                f"{team_label}: Totals {label} ({reported:g}%) nie zgadza się z wyliczonym wynikiem ({calculated:g}%)."
            )


def parse_dalk_box_score(text: str) -> dict[str, Any]:
    """Parse one or two DALK tables without guessing missing values."""
    errors: list[str] = []
    warnings: list[str] = []
    if not text.strip():
        return {"valid": False, "errors": ["Wklej tabelę Box Score DALK."], "warnings": [], "teams": []}

    teams: list[dict[str, Any]] = []
    pending_labels: list[str] = []
    current: dict[str, Any] | None = None

    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        header = _find_header(line)
        if header:
            if current is not None:
                teams.append(current)
            cells, delimiter = header
            label = _team_label(pending_labels[-1]) if pending_labels else ""
            current = {
                "team_index": len(teams),
                "name": label or None,
                "players": [],
                "totals": None,
                "_header": [_header_key(value) for value in cells],
                "_delimiter": delimiter,
            }
            pending_labels.clear()
            continue
        if _looks_like_header(line):
            errors.append(f"Wiersz {line_number}: nagłówek nie zawiera kompletu wymaganych kolumn DALK.")
            pending_labels.clear()
            continue

        if current is None:
            pending_labels.append(line)
            continue

        row = _split_line(raw_line, current["_delimiter"])
        if len(row) == 1:
            pending_labels.append(row[0].strip())
            continue
        if not row or all(not cell.strip() for cell in row):
            continue
        if len(row) != len(current["_header"]):
            errors.append(
                f"Wiersz {line_number}: oczekiwano {len(current['_header'])} kolumn, otrzymano {len(row)}."
            )
            continue

        mapped = {
            _HEADER_FIELDS[key]: value.strip()
            for key, value in zip(current["_header"], row)
        }
        player_name = mapped["player_name"].strip()
        if _totals_key(player_name) or any(_totals_key(row[index].strip()) for index, key in enumerate(current["_header"]) if key in {"no", "player"}):
            if current["totals"] is not None:
                errors.append(f"Wiersz {line_number}: tabela zawiera więcej niż jeden wiersz Totals.")
                continue
            mapped["jersey_number"] = ""
            current["totals"] = _parse_stats(mapped, f"Totals drużyny {current['team_index'] + 1}", errors)
            continue
        if not player_name:
            errors.append(f"Wiersz {line_number}: brakuje nazwy zawodnika.")
            continue

        player_index = len(current["players"])
        stats = _parse_stats(mapped, f"{player_name}", errors)
        current["players"].append({
            "player_key": f"{current['team_index']}:{player_index}",
            "player_name": player_name[:120],
            "jersey_number": stats.pop("jersey_number"),
            "stats": stats,
        })

    if current is not None:
        teams.append(current)

    if not teams:
        errors.append("Nie znaleziono nagłówka DALK z wymaganymi 22 kolumnami.")
    if len(teams) > 2:
        errors.append("Mecz może zawierać maksymalnie dwie tabele drużyn.")
    for team in teams:
        team.pop("_header", None)
        team.pop("_delimiter", None)
        if not team["players"]:
            errors.append(f"{team.get('name') or f'Drużyna {team['team_index'] + 1}'}: brak wierszy zawodników.")
        if not team.get("name"):
            warnings.append(f"Nie rozpoznano nazwy drużyny {team['team_index'] + 1}; będzie można ją uzupełnić.")
        if team["totals"] is None:
            warnings.append(f"Brak wiersza Totals dla drużyny {team['team_index'] + 1}; sumy nie mogły zostać porównane.")
        _validate_totals(team, errors)
        for player in team["players"]:
            player["stats"]["reported_percentages"] = {
                "two_pct": player["stats"].pop("two_pct_reported", None),
                "three_pct": player["stats"].pop("three_pct_reported", None),
                "ft_pct": player["stats"].pop("ft_pct_reported", None),
            }
    if len(teams) == 1:
        warnings.append("Zaimportowano dane jednej drużyny; statystyki przeciwnika nie są dostępne.")
    if len(teams) == 2:
        for team in teams:
            names = [player["player_name"].casefold() for player in team["players"]]
            if len(names) != len(set(names)):
                warnings.append(f"{team.get('name') or f'Drużyna {team['team_index'] + 1}'}: powtarzają się nazwy zawodników.")
    return {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "teams": teams,
    }


def suggest_user_player_match(
    teams: list[dict[str, Any]],
    profile_name: str,
    jersey_number: Optional[int] = None,
) -> dict[str, Any]:
    """Suggest, but never silently apply, uncertain player-name matches."""
    def normalized(value: str) -> str:
        decomposed = unicodedata.normalize("NFKD", value.casefold())
        ascii_value = "".join(char for char in decomposed if not unicodedata.combining(char))
        return re.sub(r"[^a-z0-9]+", " ", ascii_value).strip()

    target = normalized(profile_name)
    candidates = [
        player
        for team in teams
        for player in team["players"]
        if target and normalized(player["player_name"]) == target
    ]
    if len(candidates) > 1 and jersey_number is not None:
        candidates = [player for player in candidates if player["jersey_number"] == jersey_number]
    if len(candidates) == 1:
        return {
            "confidence": "high",
            "suggested_player_key": candidates[0]["player_key"],
            "candidate_player_keys": [candidates[0]["player_key"]],
            "reason": "Dokładna, jednoznaczna zgodność nazwy zawodnika.",
        }
    if len(candidates) > 1:
        return {
            "confidence": "ambiguous",
            "suggested_player_key": None,
            "candidate_player_keys": [player["player_key"] for player in candidates],
            "reason": "Więcej niż jeden zawodnik pasuje do nazwy profilu; wybierz właściwy w podglądzie.",
        }

    if target:
        partial = [
            player
            for team in teams
            for player in team["players"]
            if len(target) >= 4
            and (normalized(player["player_name"]).startswith(target) or target.startswith(normalized(player["player_name"])))
        ]
        if len(partial) == 1:
            return {
                "confidence": "medium",
                "suggested_player_key": None,
                "candidate_player_keys": [partial[0]["player_key"]],
                "reason": "Częściowa zgodność nazwy; wymagane ręczne potwierdzenie zawodnika.",
            }

    if jersey_number is not None:
        jersey_candidates = [
            player
            for team in teams
            for player in team["players"]
            if player["jersey_number"] == jersey_number
        ]
        if len(jersey_candidates) == 1:
            return {
                "confidence": "medium",
                "suggested_player_key": None,
                "candidate_player_keys": [jersey_candidates[0]["player_key"]],
                "reason": "Zgodność wyłącznie numeru koszulki; wymagane ręczne potwierdzenie zawodnika.",
            }

    return {
        "confidence": "none",
        "suggested_player_key": None,
        "candidate_player_keys": [],
        "reason": "Nie znaleziono pewnego dopasowania; wybierz swój wiersz ręcznie.",
    }
