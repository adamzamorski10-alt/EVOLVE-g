from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
import json
from typing import Any, Iterable
from unicodedata import normalize

from sqlalchemy import or_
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
    value = (value or "").replace("ł", "l").replace("Ł", "L")
    normalized = normalize("NFKD", value).encode("ascii", "ignore").decode("ascii").casefold()
    return " ".join(normalized.split())


def _catalog_resolver() -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    catalog = list_basketball_drills()
    by_name: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in catalog:
        by_name[_norm(item["name"])].append(item)
    return catalog, by_name


def _resolve_drill(
    row: DrillResultDB,
    by_name: dict[str, list[dict[str, Any]]],
) -> dict[str, Any] | None:
    return _resolve_drill_name(row.drill_name, by_name)


def _resolve_drill_name(
    name: str,
    by_name: dict[str, list[dict[str, Any]]],
) -> dict[str, Any] | None:
    candidates = by_name.get(_norm(name), [])
    unique_ids = {item["id"] for item in candidates}
    if len(unique_ids) != 1:
        return None
    return next(item for item in candidates if item["id"] in unique_ids)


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


def _measurements(
    session: Session,
    user_id: str,
    start: date | None,
    end: date | None,
) -> dict[str, Any]:
    query = select(BasketballMeasurementDB).where(BasketballMeasurementDB.user_id == user_id)
    if start:
        query = query.where(BasketballMeasurementDB.measured_on >= start)
    if end:
        query = query.where(BasketballMeasurementDB.measured_on <= end)
    rows = list(session.exec(query.order_by(BasketballMeasurementDB.measured_on)).all())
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


_ACCURACY_RESULT_TYPES = frozenset({
    "shooting",
    "shooting_with_decisions",
    "shooting_with_turnovers",
    "passing",
    "passing_with_decisions",
    "repetitions",
    "repetitions_timed",
})


def _parse_metrics_json(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except (TypeError, ValueError):
        return {}


def _drills(
    session: Session,
    user_id: str,
    start: date | None,
    end: date | None,
) -> dict[str, Any]:
    catalog, by_name = _catalog_resolver()
    by_id = {item["id"]: item for item in catalog}
    query = (
        select(DrillResultDB)
        .where(DrillResultDB.user_id == user_id)
        .where(DrillResultDB.drill_sport.is_not(None))
    )
    if start:
        query = query.where(DrillResultDB.session_date >= start)
    if end:
        query = query.where(DrillResultDB.session_date <= end)
    rows = list(session.exec(query.order_by(DrillResultDB.session_date)).all())
    basketball = [
        row for row in rows
        if not row.drill_sport or _norm(row.drill_sport) in {"koszykowka", "basketball"}
    ]

    attempt_query = (
        select(SportAttemptDB)
        .where(SportAttemptDB.user_id == user_id)
        .where(
            or_(
                SportAttemptDB.errors.is_not(None),
                SportAttemptDB.session_id.is_not(None),
                SportAttemptDB.drill_id.is_not(None),
            )
        )
    )
    if start:
        attempt_query = attempt_query.where(SportAttemptDB.attempt_date >= start)
    if end:
        attempt_query = attempt_query.where(SportAttemptDB.attempt_date <= end)
    attempts = list(session.exec(attempt_query.order_by(SportAttemptDB.attempt_date)).all())

    grouped: dict[str, dict[str, Any]] = {}
    seen_drill_result_ids: set[str] = set()
    for row in basketball:
        if row.id in seen_drill_result_ids:
            continue
        seen_drill_result_ids.add(row.id)
        canonical = _resolve_drill(row, by_name)
        key = canonical["id"] if canonical else f"unmatched:{row.id}"
        item = grouped.setdefault(key, {
            "drill_id": canonical["id"] if canonical else None,
            "name": canonical["name"] if canonical else row.drill_name,
            "category": canonical["category"] if canonical else (row.drill_category or "Inny"),
            "result_type": canonical.get("result_type") if canonical else None,
            "history": [],
        })
        item["history"].append({
            "date": row.session_date.isoformat(),
            "result_type": canonical.get("result_type") if canonical else None,
            "success_count": row.success_count if row.total_attempts else None,
            "total_attempts": row.total_attempts or None,
            "accuracy_pct": pct(row.success_count, row.total_attempts) if row.total_attempts else None,
            "time_seconds": row.time_seconds,
            "distance_meters": row.distance_meters,
            "duration_seconds": row.duration_seconds,
            "rpe": row.rpe,
            "metrics": {},
            "source": "drill",
        })

    seen_attempt_ids: set[str] = set()
    for row in attempts:
        if row.id in seen_attempt_ids:
            continue
        seen_attempt_ids.add(row.id)
        canonical = by_id.get(row.drill_id) if row.drill_id else None
        if canonical is None and row.drill_name:
            canonical = _resolve_drill_name(row.drill_name, by_name)
        if canonical is None and not row.drill_name and not row.drill_id:
            continue
        key = canonical["id"] if canonical else f"unmatched-attempt:{row.id}"
        result_type = row.result_type or (canonical.get("result_type") if canonical else None)
        item = grouped.setdefault(key, {
            "drill_id": canonical["id"] if canonical else row.drill_id,
            "name": canonical["name"] if canonical else (row.drill_name or row.drill_id or "Drill koszykarski"),
            "category": canonical["category"] if canonical else (row.category or "Inny"),
            "result_type": result_type,
            "history": [],
        })
        if item.get("result_type") is None and result_type:
            item["result_type"] = result_type
        allow_accuracy = (
            row.attempts is not None
            and row.attempts > 0
            and row.made is not None
            and (result_type is None or result_type in _ACCURACY_RESULT_TYPES)
        )
        metrics = _parse_metrics_json(row.metrics_json)
        item["history"].append({
            "date": row.attempt_date.isoformat(),
            "session_id": row.session_id,
            "result_type": result_type,
            "success_count": row.made,
            "total_attempts": row.attempts,
            "accuracy_pct": pct(row.made, row.attempts) if allow_accuracy else None,
            "errors": row.errors,
            "errors_per_attempt": (
                round(row.errors / row.attempts, 4)
                if row.errors is not None and row.attempts
                else None
            ),
            "time_seconds": row.time_seconds,
            "distance_meters": row.distance_meters,
            "duration_seconds": row.duration_seconds,
            "value": row.value,
            "unit": row.unit,
            "rpe": row.rpe,
            "metrics": metrics,
            "source": row.source,
        })

    drill_list = []
    for item in grouped.values():
        history = sorted(item["history"], key=lambda value: value["date"])
        accuracy = [entry["accuracy_pct"] for entry in history if entry["accuracy_pct"] is not None]
        sources = sorted({entry["source"] for entry in history if entry.get("source")})
        spot_agg: dict[str, dict[str, Any]] = {}
        for entry in history:
            spots = (entry.get("metrics") or {}).get("spots")
            if not isinstance(spots, list):
                continue
            for sp in spots:
                if not isinstance(sp, dict) or not sp.get("spot_id"):
                    continue
                sid = str(sp["spot_id"])
                rec = spot_agg.setdefault(sid, {
                    "spot_id": sid,
                    "label": str(sp.get("label") or sid),
                    "made": 0,
                    "attempts": 0,
                })
                rec["made"] += int(sp.get("made") or 0)
                rec["attempts"] += int(sp.get("attempts") or 0)
        spot_totals = [
            {**v, "pct": pct(v["made"], v["attempts"])}
            for v in spot_agg.values()
        ]
        drill_list.append({
            **item,
            "history": history,
            "sources": sources,
            "observations": len(history),
            "latest_accuracy_pct": accuracy[-1] if accuracy else None,
            "sufficient": len(history) >= 3,
            "spot_totals": spot_totals,
        })
    drill_list.sort(key=lambda item: item["name"].lower())
    return {
        "observations": sum(item["observations"] for item in drill_list),
        "drills": drill_list,
        "catalog_linkage": "Wyniki sesji łączone są po stabilnym drill_id; starsze wpisy po dokładnej nazwie z katalogu.",
    }


def _skills(
    game_shooting: dict[str, Any],
    training_shooting: dict[str, Any],
    drill_data: dict[str, Any],
    sport_rows: list[SportAttemptDB],
    measurement_data: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    ball_handling_rows = [
        row for row in sport_rows
        if row.category == "handle"
        or row.result_type in {"ball_handling", "distance_handling"}
        or "crossover" in _norm(row.drill_name or "")
        or "ball handling" in _norm(row.category or "")
    ]
    passing_decision_types = {"passing", "passing_with_decisions", "decisions", "shooting_with_decisions"}
    passing_drills = [
        item for item in drill_data["drills"]
        if item.get("result_type") in passing_decision_types
        or "podani" in _norm(item["category"])
        or "decyzj" in _norm(item["category"])
    ]
    jump_drills = [
        item for item in drill_data["drills"]
        if item.get("result_type") in {"vertical_jump", "vertical_jump_stability"}
    ]
    measurement_obs = (measurement_data or {}).get("observations", 0)

    categories = {
        "Rzut": {"game": game_shooting, "training": training_shooting},
        "Ball handling": {"attempts": len(ball_handling_rows)},
        "Wykończenie": {"drills": [item for item in drill_data["drills"] if "wykon" in _norm(item["category"]) or "lay" in _norm(item["name"])]},
        "Obrona": {"drills": [item for item in drill_data["drills"] if "obron" in _norm(item["category"]) or "obron" in _norm(item["name"]) or item.get("result_type") == "defense_reaction"]},
        "Podania i decyzje": {"drills": passing_drills},
        "Wyskok i atletyka": {"drills": jump_drills, "measurements": measurement_obs},
    }
    skills = []
    game_attempts = sum(
        int((game_shooting.get(key) or {}).get("attempts") or 0)
        for key in ("two", "three", "free_throw")
    )
    for name, evidence in categories.items():
        observations = 0
        detail = ""
        sources: list[str] = []
        if name == "Rzut":
            observations = game_attempts + training_shooting["attempts"]
            if game_attempts:
                sources.append("game")
            if training_shooting["attempts"]:
                sources.append("training")
            detail = (
                f"Mecze: {game_attempts} prób; treningowy shot tracker: {training_shooting['attempts']} prób "
                f"w {training_shooting['observations']} obserwacjach."
            )
        elif name == "Ball handling":
            observations = evidence["attempts"]
            if observations:
                sources = sorted({row.source for row in ball_handling_rows if row.source})
            detail = "Brak wystarczających obserwacji ball handling." if observations == 0 else f"{observations} obserwacji wyniku technicznego (źródła: {', '.join(sources)})."
        elif name == "Wykończenie":
            found = evidence["drills"]
            observations = sum(item["observations"] for item in found)
            sources = sorted({src for item in found for src in item.get("sources", [])})
            detail = f"{observations} obserwacji z wyników drillów wykończenia." if observations else "Brak wyników drillów wykończenia."
        elif name == "Obrona":
            found = evidence["drills"]
            observations = sum(item["observations"] for item in found)
            sources = sorted({src for item in found for src in item.get("sources", [])})
            detail = f"{observations} obserwacji z wyników drillów obronnych." if observations else "Brak wyników drillów obronnych."
        elif name == "Podania i decyzje":
            found = evidence["drills"]
            observations = sum(item["observations"] for item in found)
            sources = sorted({src for item in found for src in item.get("sources", [])})
            detail = (
                f"{observations} obserwacji z drillów podań i decyzji (źródła: {', '.join(sources)})."
                if observations else "Brak kanonicznych obserwacji podań lub decyzji."
            )
        else:
            found = evidence["drills"]
            drill_obs = sum(item["observations"] for item in found)
            meas_obs = evidence["measurements"]
            observations = drill_obs + meas_obs
            if meas_obs:
                sources.append("measurement")
            sources.extend(src for item in found for src in item.get("sources", []))
            sources = sorted(set(sources))
            detail = (
                f"Pomiary fizyczne: {meas_obs} testów; drille wyskoku: {drill_obs} obserwacji."
                if observations else "Brak pomiarów fizycznych i drillów wyskoku."
            )
        skills.append({
            "name": name,
            "observations": observations,
            "sources": sources,
            "sufficient": observations >= (20 if name == "Rzut" else 3),
            "detail": detail,
            "rating": None,
        })
    return skills


def _compare_drills(previous: dict[str, Any], reference: dict[str, Any]) -> list[dict[str, Any]]:
    def comparable(drill_data: dict[str, Any]) -> dict[tuple[str, str], list[dict[str, Any]]]:
        values: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        for drill in drill_data["drills"]:
            drill_id = drill["drill_id"]
            if not drill_id:
                continue
            for entry in drill["history"]:
                values[(drill_id, entry["source"])].append(entry)
        return values

    previous_values = comparable(previous)
    reference_values = comparable(reference)
    comparisons: list[dict[str, Any]] = []
    for key in sorted(previous_values.keys() & reference_values.keys()):
        previous_rows = previous_values[key]
        reference_rows = reference_values[key]
        metrics = (
            ("accuracy_pct", "skuteczność", "percent"),
            ("time_seconds", "czas", "seconds"),
            ("errors_per_attempt", "błędy/próba", "ratio"),
        )
        for metric, label, unit in metrics:
            def value(rows: list[dict[str, Any]]) -> tuple[float | None, int]:
                valid = [row for row in rows if row.get(metric) is not None]
                if not valid:
                    return None, 0
                if metric == "accuracy_pct":
                    attempts = sum(row.get("total_attempts") or 0 for row in valid)
                    made = sum(row.get("success_count") or 0 for row in valid)
                    return pct(made, attempts), len(valid)
                if metric == "time_seconds":
                    return round(sum(row[metric] for row in valid) / len(valid), 2), len(valid)
                attempts = sum(row.get("total_attempts") or 0 for row in valid)
                errors = sum(row.get("errors") or 0 for row in valid)
                return (round(errors / attempts, 4), len(valid)) if attempts else (None, 0)

            old_value, old_observations = value(previous_rows)
            new_value, new_observations = value(reference_rows)
            if old_value is None or new_value is None:
                continue
            drill_id, source = key
            name = next(
                drill["name"]
                for drill in reference["drills"]
                if drill["drill_id"] == drill_id
            )
            comparisons.append({
                "drill_id": drill_id,
                "name": name,
                "source": source,
                "metric": metric,
                "label": label,
                "unit": unit,
                "previous": old_value,
                "reference": new_value,
                "change": round(new_value - old_value, 2),
                "previous_observations": old_observations,
                "reference_observations": new_observations,
                "sufficient": old_observations >= 3 and new_observations >= 3,
            })
    return comparisons


def _compare_measurements(previous: dict[str, Any], reference: dict[str, Any]) -> list[dict[str, Any]]:
    measurement_types = (
        ("standing_reach", "Zasięg stojąc", "cm"),
        ("standing_jump_reach", "Reach: wyskok z miejsca", "cm"),
        ("standing_jump_height", "Wyskok z miejsca", "cm"),
        ("approach_jump_reach", "Reach: wyskok z rozbiegu", "cm"),
        ("approach_jump_height", "Wyskok z rozbiegu", "cm"),
    )
    result = []
    for key, label, unit in measurement_types:
        old_rows = [row for row in previous["history"] if row.get(key) is not None]
        new_rows = [row for row in reference["history"] if row.get(key) is not None]
        if not old_rows or not new_rows:
            continue
        old = old_rows[-1][key]
        new = new_rows[-1][key]
        result.append({
            "metric": key,
            "label": label,
            "unit": unit,
            "previous": old,
            "reference": new,
            "change": round(new - old, 1),
            "previous_observations": len(old_rows),
            "reference_observations": len(new_rows),
            "basis": "ostatni pomiar w każdym okresie",
            "sufficient": len(old_rows) >= 2 and len(new_rows) >= 2,
        })
    return result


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
    if start is None or end is None:
        end = end or date.today()
        start = start or end - timedelta(days=29)

    recent_games, game_shooting = _game_shooting(session, user_id, start, end)
    training_shooting = _training_shooting(session, user_id, start, end)
    measurement_data = _measurements(session, user_id, start, end)
    drill_data = _drills(session, user_id, start, end)

    sport_query = select(SportAttemptDB).where(SportAttemptDB.user_id == user_id)
    if start:
        sport_query = sport_query.where(SportAttemptDB.attempt_date >= start)
    if end:
        sport_query = sport_query.where(SportAttemptDB.attempt_date <= end)
    sport_rows = list(session.exec(sport_query).all())
    skills = _skills(game_shooting, training_shooting, drill_data, sport_rows, measurement_data)

    if comp_start or comp_end:
        previous_games, previous_game_shooting = _game_shooting(session, user_id, comp_start, comp_end)
        previous_training = _training_shooting(session, user_id, comp_start, comp_end)
        previous_measurements = _measurements(session, user_id, comp_start, comp_end)
        previous_drills = _drills(session, user_id, comp_start, comp_end)
        comparison = {
            "period": {"start": comp_start.isoformat() if comp_start else None, "end": comp_end.isoformat() if comp_end else None},
            "reference_period": {"start": start.isoformat() if start else None, "end": end.isoformat() if end else None},
            "game_observations": len(previous_games),
            "reference_game_observations": len(recent_games),
            "game_shooting": previous_game_shooting,
            "reference_game_shooting": game_shooting,
            "training": previous_training,
            "reference_training": training_shooting,
            "drills": _compare_drills(previous_drills, drill_data),
            "measurements": _compare_measurements(previous_measurements, measurement_data),
            "drill_observations": previous_drills["observations"],
            "reference_drill_observations": drill_data["observations"],
            "measurement_observations": previous_measurements["observations"],
            "reference_measurement_observations": measurement_data["observations"],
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
