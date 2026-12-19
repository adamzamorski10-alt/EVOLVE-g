from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any, Iterable
from unicodedata import normalize

from sqlmodel import Session, select

from app.models import (
    BasketballBoxScoreDB,
    BasketballGameDB,
    BasketballMeasurementDB,
    DrillResultDB,
    SportAttemptDB,
)
from app.sports.drills import list_basketball_drills


def pct(made: int, attempts: int) -> float | None:
    return round(made / attempts * 100.0, 1) if attempts > 0 else None


def _date(value: date | datetime) -> date:
    return value.date() if isinstance(value, datetime) else value


def _norm(value: str) -> str:
    return normalize("NFKD", value or "").encode("ascii", "ignore").decode("ascii").lower().strip()


def _catalog_resolver() -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    catalog = list_basketball_drills()
    by_name = {_norm(item["name"]): item for item in catalog}
    return catalog, by_name


def _resolve_drill(row: DrillResultDB, by_name: dict[str, dict[str, Any]], catalog: list[dict[str, Any]]) -> dict[str, Any] | None:
    exact = by_name.get(_norm(row.drill_name))
    if exact:
        return exact
    needle = _norm(row.drill_name)
    for item in catalog:
        name = _norm(item["name"])
        if needle and (needle in name or name in needle):
            return item
    return None


def _period_bounds(period_start: str | None, period_end: str | None) -> tuple[date | None, date | None]:
    if period_start:
        period_start = period_start[:10]
    if period_end:
        period_end = period_end[:10]
    try:
        start = date.fromisoformat(period_start) if period_start else None
        end = date.fromisoformat(period_end) if period_end else None
    except ValueError as exc:
        raise ValueError("Nieprawidłowy zakres dat") from exc
    if start and end and start > end:
        raise ValueError("Data początkowa nie może być późniejsza niż końcowa")
    return start, end


def _period_shooting(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, made_key, attempts_key in (
        ("two", "two_pm", "two_pa"),
        ("three", "three_pm", "three_pa"),
        ("free_throw", "ftm", "fta"),
    ):
        made = sum(int(row.get(made_key) or 0) for row in rows)
        attempts = sum(int(row.get(attempts_key) or 0) for row in rows)
        result[key] = {"made": made, "attempts": attempts, "pct": pct(made, attempts)}
    return result


def _game_shooting(session: Session, user_id: str, start: date | None, end: date | None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    query = (
        select(BasketballGameDB)
        .where(BasketballGameDB.user_id == user_id)
        .where(BasketballGameDB.status == "played")
    )
    if start:
        query = query.where(BasketballGameDB.game_date >= datetime.combine(start, datetime.min.time()))
    if end:
        query = query.where(BasketballGameDB.game_date <= datetime.combine(end, datetime.max.time()))
    games = list(session.exec(query.order_by(BasketballGameDB.game_date.desc())).all())
    game_ids = [game.id for game in games]
    if not game_ids:
        return [], {}

    box_rows = list(session.exec(
        select(BasketballBoxScoreDB)
        .where(BasketballBoxScoreDB.user_id == user_id)
        .where(BasketballBoxScoreDB.is_user == True)  # noqa: E712
        .where(BasketballBoxScoreDB.game_id.in_(game_ids))
    ).all())
    by_game: dict[str, list[BasketballBoxScoreDB]] = defaultdict(list)
    for row in box_rows:
        by_game[row.game_id].append(row)

    recent: list[dict[str, Any]] = []
    totals: dict[str, int] = defaultdict(int)
    for game in games:
        rows = by_game.get(game.id, [])
        if not rows:
            continue
        values = {
            "two_pm": sum(row.two_pm for row in rows),
            "two_pa": sum(row.two_pa for row in rows),
            "three_pm": sum(row.three_pm for row in rows),
            "three_pa": sum(row.three_pa for row in rows),
            "ftm": sum(row.ftm for row in rows),
            "fta": sum(row.fta for row in rows),
            "points": sum(row.points for row in rows),
            "rebounds": sum(row.rebounds for row in rows),
            "assists": sum(row.assists for row in rows),
            "turnovers": sum(row.turnovers for row in rows),
        }
        for key, value in values.items():
            totals[key] += value
        recent.append({
            "game_id": game.id,
            "date": _date(game.game_date).isoformat(),
            "opponent": game.opponent,
            "result": (
                "win" if game.own_score is not None and game.opponent_score is not None and game.own_score > game.opponent_score
                else "loss" if game.own_score is not None and game.opponent_score is not None and game.own_score < game.opponent_score
                else "draw" if game.own_score is not None and game.opponent_score is not None
                else None
            ),
            "own_score": game.own_score,
            "opponent_score": game.opponent_score,
            **values,
        })
    return recent, _period_shooting([totals])


def _training_shooting(session: Session, user_id: str, start: date | None, end: date | None) -> dict[str, Any]:
    query = select(SportAttemptDB).where(
        SportAttemptDB.user_id == user_id,
        SportAttemptDB.category == "shot",
    )
    if start:
        query = query.where(SportAttemptDB.attempt_date >= start)
    if end:
        query = query.where(SportAttemptDB.attempt_date <= end)
    rows = list(session.exec(query.order_by(SportAttemptDB.attempt_date)).all())
    made = sum(row.made or 0 for row in rows)
    attempts = sum(row.attempts or 0 for row in rows)
    by_zone: dict[str, dict[str, int]] = defaultdict(lambda: {"made": 0, "attempts": 0})
    for row in rows:
        key = row.zone or "nieokreslona"
        by_zone[key]["made"] += row.made or 0
        by_zone[key]["attempts"] += row.attempts or 0
    zones = [
        {"zone": key, "made": value["made"], "attempts": value["attempts"], "pct": pct(value["made"], value["attempts"])}
        for key, value in sorted(by_zone.items())
    ]
    return {
        "made": made,
        "attempts": attempts,
        "pct": pct(made, attempts),
        "observations": len(rows),
        "zones": zones,
        "history": [
            {"date": row.attempt_date.isoformat(), "source": row.source, "zone": row.zone,
             "made": row.made, "attempts": row.attempts, "pct": pct(row.made or 0, row.attempts or 0)}
            for row in rows
        ],
    }


def _measurements(session: Session, user_id: str) -> dict[str, Any]:
    rows = list(session.exec(
        select(BasketballMeasurementDB)
        .where(BasketballMeasurementDB.user_id == user_id)
        .order_by(BasketballMeasurementDB.measured_on)
    ).all())
    runs: dict[str, dict[str, Any]] = defaultdict(dict)
    for row in rows:
        item = runs[row.test_run_id]
        item.setdefault("date", row.measured_on.isoformat())
        item.setdefault("source", row.source)
        item[row.measurement_type] = {"value": row.value, "unit": row.unit}
    history: list[dict[str, Any]] = []
    for test_run_id, values in runs.items():
        standing = values.get("standing_reach", {}).get("value")
        standing_jump = values.get("standing_jump_reach", {}).get("value")
        approach_jump = values.get("approach_jump_reach", {}).get("value")
        history.append({
            "test_run_id": test_run_id,
            "date": values["date"],
            "source": values["source"],
            "standing_reach": standing,
            "standing_jump_reach": standing_jump,
            "standing_jump_height": (
                round(standing_jump - standing, 1) if standing is not None and standing_jump is not None else None
            ),
            "approach_jump_reach": approach_jump,
            "approach_jump_height": (
                round(approach_jump - standing, 1) if standing is not None and approach_jump is not None else None
            ),
        })
    direct = sorted(history, key=lambda item: item["date"])
    latest = direct[-1] if direct else None
    return {"history": direct, "latest": latest, "observations": len(direct)}


def _drills(session: Session, user_id: str) -> dict[str, Any]:
    catalog, by_name = _catalog_resolver()
    rows = list(session.exec(
        select(DrillResultDB)
        .where(DrillResultDB.user_id == user_id)
        .where(DrillResultDB.drill_sport.is_not(None))
        .order_by(DrillResultDB.session_date)
    ).all())
    basketball = [
        row for row in rows
        if not row.drill_sport or _norm(row.drill_sport) in {"koszykowka", "basketball"}
    ]

    attempts = list(session.exec(
        select(SportAttemptDB)
        .where(SportAttemptDB.user_id == user_id)
        .where(SportAttemptDB.errors.is_not(None))
        .order_by(SportAttemptDB.attempt_date)
    ).all())

    grouped: dict[str, dict[str, Any]] = {}
    for row in basketball:
        canonical = _resolve_drill(row, by_name, catalog)
        key = canonical["id"] if canonical else f"name:{_norm(row.drill_name)}"
        item = grouped.setdefault(key, {
            "drill_id": key if canonical else None,
            "name": canonical["name"] if canonical else row.drill_name,
            "category": canonical["category"] if canonical else (row.drill_category or "Inny"),
            "history": [],
        })
        item["history"].append({
            "date": row.session_date.isoformat(),
            "success_count": row.success_count if row.total_attempts else None,
            "total_attempts": row.total_attempts or None,
            "accuracy_pct": pct(row.success_count, row.total_attempts) if row.total_attempts else None,
            "time_seconds": row.time_seconds,
            "distance_meters": row.distance_meters,
            "duration_seconds": row.duration_seconds,
            "rpe": row.rpe,
            "source": "drill",
        })

    for row in attempts:
        if not row.drill_name:
            continue
        canonical = next((item for item in catalog if _norm(item["name"]) == _norm(row.drill_name)), None)
        key = canonical["id"] if canonical else f"name:{_norm(row.drill_name)}"
        item = grouped.setdefault(key, {
            "drill_id": key if canonical else None,
            "name": canonical["name"] if canonical else row.drill_name,
            "category": canonical["category"] if canonical else "Ball handling",
            "history": [],
        })
        item["history"].append({
            "date": row.attempt_date.isoformat(),
            "success_count": row.made,
            "total_attempts": row.attempts,
            "accuracy_pct": pct(row.made or 0, row.attempts or 0) if row.attempts else None,
            "errors": row.errors,
            "source": row.source,
        })

    drill_list = []
    for item in grouped.values():
        history = sorted(item["history"], key=lambda value: value["date"])
        accuracy = [entry["accuracy_pct"] for entry in history if entry["accuracy_pct"] is not None]
        drill_list.append({
            **item,
            "history": history,
            "observations": len(history),
            "latest_accuracy_pct": accuracy[-1] if accuracy else None,
            "sufficient": len(history) >= 3,
        })
    drill_list.sort(key=lambda item: item["name"].lower())
    return {
        "observations": sum(item["observations"] for item in drill_list),
        "drills": drill_list,
        "catalog_linkage": "Nazwy wykonanych wyników są dopasowywane do stabilnych ID kanonicznego katalogu.",
    }


def _skills(game_shooting: dict[str, Any], training_shooting: dict[str, Any], drill_data: dict[str, Any], sport_rows: list[SportAttemptDB]) -> list[dict[str, Any]]:
    categories = {
        "Rzut": {"game": game_shooting, "training": training_shooting},
        "Ball handling": {"attempts": sum(1 for row in sport_rows if row.category == "handle" or _norm(row.drill_name or "").find("crossover") >= 0)},
        "Wykończenie": {"drills": [item for item in drill_data["drills"] if "wykon" in _norm(item["category"]) or "lay" in _norm(item["name"])]},
        "Obrona": {"drills": [item for item in drill_data["drills"] if "obron" in _norm(item["category"]) or "obron" in _norm(item["name"])]},
        "Podania i decyzje": {"data": "Brak kanonicznych obserwacji meczowych lub drillowych dla tej umiejętności."},
    }
    skills = []
    game_attempts = sum(
        int((game_shooting.get(key) or {}).get("attempts") or 0)
        for key in ("two", "three", "free_throw")
    )
    for name, evidence in categories.items():
        observations = 0
        detail = ""
        if name == "Rzut":
            observations = game_attempts + training_shooting["attempts"] + training_shooting["observations"]
            detail = (
                f"Mecze: {game_attempts} prób; treningowy shot tracker: {training_shooting['attempts']} prób "
                f"w {training_shooting['observations']} obserwacjach."
            )
        elif name == "Ball handling":
            observations = evidence["attempts"]
            detail = "Brak wystarczających obserwacji ball handling." if observations == 0 else f"{observations} obserwacji wyniku technicznego."
        elif name == "Wykończenie":
            found = evidence["drills"]
            observations = sum(item["observations"] for item in found)
            detail = f"{observations} obserwacji z wyników drillów wykończenia." if observations else "Brak wyników drillów wykończenia."
        elif name == "Obrona":
            found = evidence["drills"]
            observations = sum(item["observations"] for item in found)
            detail = f"{observations} obserwacji z wyników drillów obronnych." if observations else "Brak wyników drillów obronnych."
        else:
            detail = str(evidence["data"])
        skills.append({
            "name": name,
            "observations": observations,
            "sufficient": observations >= (20 if name == "Rzut" else 3),
            "detail": detail,
            "rating": None,
        })
    return skills


def build_basketball_analytics(
    session: Session,
    user_id: str,
    period_start: str | None = None,
    period_end: str | None = None,
    comparison_start: str | None = None,
    comparison_end: str | None = None,
) -> dict[str, Any]:
    start, end = _period_bounds(period_start, period_end)
    comp_start, comp_end = _period_bounds(comparison_start, comparison_end)
    if not comp_start and not comp_end:
        end = end or date.today()
        start = start or end - timedelta(days=29)

    recent_games, game_shooting = _game_shooting(session, user_id, start, end)
    training_shooting = _training_shooting(session, user_id, start, end)
    measurement_data = _measurements(session, user_id)
    drill_data = _drills(session, user_id)

    sport_rows = list(session.exec(
        select(SportAttemptDB).where(SportAttemptDB.user_id == user_id)
    ).all())
    skills = _skills(game_shooting, training_shooting, drill_data, sport_rows)

    if comp_start or comp_end:
        previous_games, previous_game_shooting = _game_shooting(session, user_id, comp_start, comp_end)
        previous_training = _training_shooting(session, user_id, comp_start, comp_end)
        comparison = {
            "period": {"start": comp_start.isoformat() if comp_start else None, "end": comp_end.isoformat() if comp_end else None},
            "reference_period": {"start": start.isoformat() if start else None, "end": end.isoformat() if end else None},
            "game_observations": len(previous_games),
            "reference_game_observations": len(recent_games),
            "game_shooting": previous_game_shooting,
            "reference_game_shooting": game_shooting,
            "training": previous_training,
            "reference_training": training_shooting,
        }
    else:
        comparison = None

    latest_game = recent_games[0] if recent_games else None
    return {
        "range": {"start": start.isoformat(), "end": end.isoformat()},
        "summary": {
            "latest_game": latest_game,
            "game_observations": len(recent_games),
            "game_shooting": game_shooting,
            "training_shooting": training_shooting,
            "measurement_observations": measurement_data["observations"],
            "latest_measurement": measurement_data["latest"],
            "drill_observations": drill_data["observations"],
        },
        "shooting": {
            "game": game_shooting,
            "training": training_shooting,
            "games": recent_games,
            "source_separation": "Dane meczowe pochodzą z Box Score; dane treningowe z SportAttemptDB i drillów.",
        },
        "skills": skills,
        "physical": measurement_data,
        "drills": drill_data,
        "comparison": comparison,
    }
