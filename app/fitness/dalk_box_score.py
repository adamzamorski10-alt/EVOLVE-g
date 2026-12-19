"""Deterministic parser and validation for DALK box-score tables."""

import csv
import io
import re
import unicodedata
from html.parser import HTMLParser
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
_DELIMITERS = ("\t", ";", ",", "|")


def _header_key(value: str) -> str:
    return re.sub(r"\s+", "", value.replace("\ufeff", "").strip()).casefold()


def _split_line(line: str, delimiter: str) -> list[str]:
    try:
        cells = next(csv.reader([line], delimiter=delimiter, skipinitialspace=True, strict=True))
    except (csv.Error, StopIteration):
        return []
    if delimiter == "|" and cells and not cells[0].strip():
        cells = cells[1:]
    if delimiter == "|" and cells and not cells[-1].strip():
        cells = cells[:-1]
    return cells


class _HTMLTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


class _HTMLTableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[tuple[str, list[list[str]]]] = []
        self._rows: Optional[list[list[str]]] = None
        self._row: Optional[list[str]] = None
        self._cell: Optional[list[str]] = None
        self._caption: Optional[list[str]] = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        if tag == "table":
            self._rows = []
            self._caption = None
        elif tag == "tr" and self._rows is not None:
            self._row = []
        elif tag in {"th", "td"} and self._row is not None:
            self._cell = []
        elif tag == "caption" and self._rows is not None:
            self._caption = []
        elif tag == "br" and self._cell is not None:
            self._cell.append(" ")

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)
        elif self._caption is not None:
            self._caption.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in {"th", "td"} and self._cell is not None and self._row is not None:
            self._row.append("".join(self._cell).strip())
            self._cell = None
        elif tag == "tr" and self._row is not None and self._rows is not None:
            self._rows.append(self._row)
            self._row = None
        elif tag == "table" and self._rows is not None:
            caption = " ".join("".join(self._caption or []).split())
            self.tables.append((caption, self._rows))
            self._rows = None
            self._caption = None


def _extract_html_tables(text: str) -> str:
    if not re.search(r"<\s*table\b", text, re.IGNORECASE):
        return text
    parser = _HTMLTableParser()
    parser.feed(text)
    parser.close()
    if not parser.tables:
        return text

    output = io.StringIO()
    writer = csv.writer(output, delimiter="\t", lineterminator="\n")
    for caption, rows in parser.tables:
        if caption:
            writer.writerow([caption])
        for row in rows:
            writer.writerow(row)
        output.write("\n")
    return output.getvalue()


def _clean_player_name(value: str) -> str:
    name = value.strip()
    name = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", name)
    if "<" in name and ">" in name:
        parser = _HTMLTextParser()
        parser.feed(name)
        parser.close()
        extracted = "".join(parser.parts).strip()
        if extracted:
            name = extracted
    name = re.sub(r"\s+", " ", name).strip()
    for marker in ("**", "__", "~~", "*", "_", "`"):
        if len(name) > 2 and name.startswith(marker) and name.endswith(marker):
            name = name[len(marker):-len(marker)].strip()
    return name


def _is_markdown_separator(line: str) -> bool:
    if "|" not in line:
        return False
    cells = _split_line(line, "|")
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", cell.strip()) for cell in cells)


class _PendingPlayer:
    def __init__(self, jersey_number: str, player_name: str, line_number: int) -> None:
        self.jersey_number = jersey_number
        self.player_name = player_name
        self.line_number = line_number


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


def _record_stat_discrepancy(
    discrepancies: list[dict[str, Any]],
    warnings: list[str],
    *,
    team_index: int,
    team_name: Optional[str],
    row_type: str,
    player_name: Optional[str],
    field: str,
    reported_value: Any,
    expected_value: Any,
    message: str,
) -> None:
    discrepancies.append({
        "kind": "row_consistency",
        "team_index": team_index,
        "team_name": team_name,
        "row_type": row_type,
        "player_name": player_name,
        "field": field,
        "reported_value": reported_value,
        "expected_value": expected_value,
        "message": message,
    })
    warnings.append(message)


def _parse_stats(
    cells: dict[str, str],
    label: str,
    errors: list[str],
    warnings: list[str],
    discrepancies: list[dict[str, Any]],
    *,
    team_index: int,
    team_name: Optional[str],
    row_type: str,
    player_name: Optional[str],
) -> dict[str, Any]:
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
        elif (
            row_type != "totals"
            and reported is not None
            and calculated is not None
            and abs(reported - calculated) > 1
        ):
            _record_stat_discrepancy(
                discrepancies,
                warnings,
                team_index=team_index,
                team_name=team_name,
                row_type=row_type,
                player_name=player_name,
                field=reported_field.replace("_reported", ""),
                reported_value=reported,
                expected_value=calculated,
                message=(
                    f"{label}: podane {display[:-1]}% ({reported:g}%) różni się od "
                    f"wyliczonego wyniku ({calculated:g}%)."
                ),
            )

    if all(stats[field] is not None for field in ("def_rebounds", "off_rebounds", "rebounds")):
        expected_rebounds = stats["def_rebounds"] + stats["off_rebounds"]
        if stats["rebounds"] != expected_rebounds:
            _record_stat_discrepancy(
                discrepancies,
                warnings,
                team_index=team_index,
                team_name=team_name,
                row_type=row_type,
                player_name=player_name,
                field="rebounds",
                reported_value=stats["rebounds"],
                expected_value=expected_rebounds,
                message=(
                    f"{label}: REB ({stats['rebounds']}) różni się od DEF + OFF "
                    f"({stats['def_rebounds']} + {stats['off_rebounds']} = {expected_rebounds})."
                ),
            )
    scoring_fields = ("points", "two_pm", "three_pm", "ftm")
    if all(stats[field] is not None for field in scoring_fields):
        expected_points = 2 * stats["two_pm"] + 3 * stats["three_pm"] + stats["ftm"]
        if stats["points"] != expected_points:
            _record_stat_discrepancy(
                discrepancies,
                warnings,
                team_index=team_index,
                team_name=team_name,
                row_type=row_type,
                player_name=player_name,
                field="points",
                reported_value=stats["points"],
                expected_value=expected_points,
                message=(
                    f"{label}: Pts ({stats['points']}) nie zgadza się z 2PM×2 + "
                    f"3PM×3 + FTM ({expected_points})."
                ),
            )
    return stats


def _totals_key(player_name: str) -> bool:
    normalized = re.sub(r"[^a-z]", "", player_name.casefold())
    return normalized in {"total", "totals", "teamtotal", "teamtotals"}


def _team_label(value: str) -> str:
    label = value.strip().strip("[]")
    if label.casefold().startswith("team:"):
        label = label.split(":", 1)[1].strip()
    return label[:120]


def _validate_totals(
    team: dict[str, Any],
    discrepancies: list[dict[str, Any]],
    warnings: list[str],
) -> None:
    totals = team.get("totals")
    players = team["players"]
    if not totals or not players:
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
            discrepancies.append({
                "kind": "totals_sum",
                "team_index": team["team_index"],
                "team_name": team_label,
                "field": field,
                "totals_value": total_value,
                "players_sum": actual,
                "message": (
                    f"{team_label}: Totals dla {field} ({total_value}) nie zgadza się "
                    f"z sumą zawodników ({actual})."
                ),
            })
            warnings.append(discrepancies[-1]["message"])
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
            discrepancies.append({
                "kind": "totals_percentage",
                "team_index": team["team_index"],
                "team_name": team_label,
                "field": pct_field,
                "totals_value": reported,
                "players_sum": calculated,
                "message": (
                    f"{team_label}: Totals {label} ({reported:g}%) nie zgadza się "
                    f"z wyliczonym wynikiem ({calculated:g}%)."
                ),
            })
            warnings.append(discrepancies[-1]["message"])


def parse_dalk_box_score(text: str) -> dict[str, Any]:
    """Parse one or two DALK tables while keeping malformed rows explicit."""
    errors: list[str] = []
    warnings: list[str] = []
    discrepancies: list[dict[str, Any]] = []
    if not text.strip():
        return {
            "valid": False,
            "errors": ["Wklej tabelę Box Score DALK."],
            "warnings": [],
            "discrepancies": [],
            "requires_confirmation": False,
            "teams": [],
        }

    text = _extract_html_tables(text)
    teams: list[dict[str, Any]] = []
    pending_labels: list[str] = []
    current: dict[str, Any] | None = None
    pending_player: _PendingPlayer | None = None

    def finish_pending_player() -> None:
        nonlocal pending_player
        if pending_player is not None:
            errors.append(
                f"Wiersz {pending_player.line_number}: niekompletny wiersz zawodnika "
                f"#{pending_player.jersey_number}."
            )
            pending_player = None

    def append_data_row(row: list[str], line_number: int) -> None:
        if current is None:
            return
        mapped = {
            _HEADER_FIELDS[key]: value.strip()
            for key, value in zip(current["_header"], row)
        }
        player_name = _clean_player_name(mapped["player_name"])
        mapped["player_name"] = player_name
        is_totals = _totals_key(player_name) or any(
            _totals_key(_clean_player_name(row[index].strip()))
            for index, key in enumerate(current["_header"])
            if key in {"no", "player"}
        )
        if is_totals:
            if current["totals"] is not None:
                errors.append(f"Wiersz {line_number}: tabela zawiera więcej niż jeden wiersz Totals.")
                return
            mapped["jersey_number"] = ""
            current["totals"] = _parse_stats(
                mapped,
                f"Totals drużyny {current['team_index'] + 1}",
                errors,
                warnings,
                discrepancies,
                team_index=current["team_index"],
                team_name=current.get("name"),
                row_type="totals",
                player_name=None,
            )
            return
        if not player_name:
            errors.append(f"Wiersz {line_number}: brakuje nazwy zawodnika.")
            return

        player_index = len(current["players"])
        stats = _parse_stats(
            mapped,
            player_name,
            errors,
            warnings,
            discrepancies,
            team_index=current["team_index"],
            team_name=current.get("name"),
            row_type="player",
            player_name=player_name,
        )
        current["players"].append({
            "player_key": f"{current['team_index']}:{player_index}",
            "player_name": player_name[:120],
            "jersey_number": stats.pop("jersey_number"),
            "stats": stats,
        })

    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        if _is_markdown_separator(line):
            continue
        header = _find_header(line)
        if header:
            finish_pending_player()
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
        if not row or all(not cell.strip() for cell in row):
            continue
        if len(row) == len(current["_header"]):
            finish_pending_player()
            append_data_row(row, line_number)
            continue

        if len(row) == 2 and re.fullmatch(r"\d{1,2}", row[0].strip()):
            if pending_player is not None:
                finish_pending_player()
            pending_player = _PendingPlayer(
                jersey_number=row[0].strip(),
                player_name=_clean_player_name(row[1]),
                line_number=line_number,
            )
            continue

        if len(row) == 1 and pending_player is not None and not pending_player.player_name:
            pending_player.player_name = _clean_player_name(row[0])
            continue

        if len(row) == len(current["_header"]) - 2 and pending_player is not None:
            if not pending_player.player_name:
                errors.append(
                    f"Wiersz {line_number}: brakuje nazwy zawodnika "
                    f"#{pending_player.jersey_number}."
                )
                pending_player = None
                continue
            combined = [pending_player.jersey_number, pending_player.player_name, *row]
            pending_player = None
            append_data_row(combined, line_number)
            continue

        if len(row) == 1 and current["totals"] is not None:
            pending_labels.append(_clean_player_name(row[0]))
            continue

        if len(row) != len(current["_header"]):
            errors.append(
                f"Wiersz {line_number}: oczekiwano {len(current['_header'])} kolumn, otrzymano {len(row)}."
            )
            continue

    finish_pending_player()

    if current is not None:
        teams.append(current)

    if not teams:
        errors.append("Nie znaleziono nagłówka DALK z wymaganymi 22 kolumnami.")
    if len(teams) > 2:
        errors.append("Mecz może zawierać maksymalnie dwie tabele drużyn.")
    for team in teams:
        team_label = team.get("name") or f"Drużyna {team['team_index'] + 1}"
        team.pop("_header", None)
        team.pop("_delimiter", None)
        if not team["players"]:
            errors.append(f"{team_label}: brak wierszy zawodników.")
        if not team.get("name"):
            warnings.append(f"Nie rozpoznano nazwy drużyny {team['team_index'] + 1}; będzie można ją uzupełnić.")
        if team["totals"] is None:
            warnings.append(f"Brak wiersza Totals dla drużyny {team['team_index'] + 1}; sumy nie mogły zostać porównane.")
        _validate_totals(team, discrepancies, warnings)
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
                team_label = team.get("name") or f"Drużyna {team['team_index'] + 1}"
                warnings.append(f"{team_label}: powtarzają się nazwy zawodników.")
    return {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "discrepancies": discrepancies,
        "requires_confirmation": bool(discrepancies),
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
    exact_candidates = [
        player
        for team in teams
        for player in team["players"]
        if target and normalized(player["player_name"]) == target
    ]
    if len(exact_candidates) == 1:
        candidate = exact_candidates[0]
        if (
            jersey_number is not None
            and candidate["jersey_number"] is not None
            and candidate["jersey_number"] != jersey_number
        ):
            return {
                "confidence": "medium",
                "suggested_player_key": None,
                "candidate_player_keys": [candidate["player_key"]],
                "reason": "Nazwa pasuje, ale numer koszulki jest inny; potwierdź zawodnika ręcznie.",
            }
        return {
            "confidence": "high",
            "suggested_player_key": candidate["player_key"],
            "candidate_player_keys": [candidate["player_key"]],
            "reason": "Dokładna, jednoznaczna zgodność nazwy zawodnika.",
        }
    if len(exact_candidates) > 1:
        candidates = exact_candidates
        if jersey_number is not None:
            jersey_candidates = [
                player for player in exact_candidates
                if player["jersey_number"] == jersey_number
            ]
            if len(jersey_candidates) == 1:
                return {
                    "confidence": "high",
                    "suggested_player_key": jersey_candidates[0]["player_key"],
                    "candidate_player_keys": [jersey_candidates[0]["player_key"]],
                    "reason": "Dokładna zgodność nazwy i numeru koszulki.",
                }
            if jersey_candidates:
                candidates = jersey_candidates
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
