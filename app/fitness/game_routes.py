"""User-scoped basketball schedule, game details, and DALK import routes."""

import hashlib
import json
from datetime import datetime
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlmodel import Session, select

from app.auth.dependencies import get_current_user
from app.database import get_session
from app.fitness.dalk_box_score import parse_dalk_box_score, suggest_user_player_match
from app.models import BasketballBoxScoreDB, BasketballGameDB, UserDB
from app.schemas import (
    BasketballDalkImportRequest,
    BasketballDalkPreviewRequest,
    BasketballGameCreateRequest,
    BasketballGameResultRequest,
)


router = APIRouter(prefix="/app/basketball", tags=["basketball-games"])

_STAT_FIELDS = (
    "points", "two_pm", "two_pa", "three_pm", "three_pa", "ftm", "fta",
    "def_rebounds", "off_rebounds", "rebounds", "assists", "blocks",
    "steals", "turnovers", "fouls",
)


def _pct(made: int, attempts: int) -> Optional[float]:
    return round(made / attempts * 100, 1) if attempts else None


def _serialize_player(row: BasketballBoxScoreDB) -> dict[str, Any]:
    return {
        "id": row.id,
        "team_side": row.team_side,
        "team_name": row.team_name,
        "row_index": row.row_index,
        "jersey_number": row.jersey_number,
        "player_name": row.player_name,
        "is_user": row.is_user,
        "minutes_seconds": row.minutes_seconds,
        "minutes": round(row.minutes_seconds / 60, 2) if row.minutes_seconds is not None else None,
        "points": row.points,
        "two_pm": row.two_pm,
        "two_pa": row.two_pa,
        "two_pct": _pct(row.two_pm, row.two_pa),
        "three_pm": row.three_pm,
        "three_pa": row.three_pa,
        "three_pct": _pct(row.three_pm, row.three_pa),
        "ftm": row.ftm,
        "fta": row.fta,
        "ft_pct": _pct(row.ftm, row.fta),
        "def_rebounds": row.def_rebounds,
        "off_rebounds": row.off_rebounds,
        "rebounds": row.rebounds,
        "assists": row.assists,
        "blocks": row.blocks,
        "steals": row.steals,
        "turnovers": row.turnovers,
        "fouls": row.fouls,
        "efficiency": row.efficiency,
    }


def _totals(rows: list[BasketballBoxScoreDB]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    if not rows:
        return result
    result["minutes_seconds"] = (
        sum(row.minutes_seconds for row in rows)
        if all(row.minutes_seconds is not None for row in rows)
        else None
    )
    result["minutes"] = (
        round(result["minutes_seconds"] / 60, 2)
        if result["minutes_seconds"] is not None else None
    )
    for field in _STAT_FIELDS:
        result[field] = sum(getattr(row, field) for row in rows)
    result["efficiency"] = (
        sum(row.efficiency for row in rows)
        if all(row.efficiency is not None for row in rows)
        else None
    )
    result["two_pct"] = _pct(result["two_pm"], result["two_pa"])
    result["three_pct"] = _pct(result["three_pm"], result["three_pa"])
    result["ft_pct"] = _pct(result["ftm"], result["fta"])
    return result


def _game_summary(game: BasketballGameDB, rows: list[BasketballBoxScoreDB]) -> dict[str, Any]:
    user_row = next((row for row in rows if row.is_user), None)
    result = {
        "id": game.id,
        "opponent": game.opponent,
        "game_date": game.game_date.isoformat(),
        "venue": game.venue,
        "competition": game.competition,
        "team_name": game.team_name,
        "category": game.category,
        "opponent_observations": json.loads(game.opponent_observations_json or "[]"),
        "opponent_observation_source": (
            "user_observed" if json.loads(game.opponent_observations_json or "[]") else None
        ),
        "notes": game.notes,
        "status": game.status,
        "own_score": game.own_score,
        "opponent_score": game.opponent_score,
        "result": (
            "win" if game.own_score > game.opponent_score else
            "loss" if game.own_score < game.opponent_score else
            "draw"
        ) if game.own_score is not None and game.opponent_score is not None else None,
        "source": game.source,
        "box_score_available": bool(rows),
        "user_stats": _serialize_player(user_row) if user_row else None,
    }
    return result


def _game_detail(game: BasketballGameDB, rows: list[BasketballBoxScoreDB]) -> dict[str, Any]:
    result = _game_summary(game, rows)
    source_totals = json.loads(game.source_totals_json or "[]")
    source_totals_by_side = {
        item["team_side"]: item for item in source_totals
    }
    teams = []
    for side in ("own", "opponent"):
        team_rows = sorted(
            (row for row in rows if row.team_side == side),
            key=lambda row: row.row_index,
        )
        if not team_rows:
            continue
        teams.append({
            "side": side,
            "team_name": team_rows[0].team_name,
            "players": [_serialize_player(row) for row in team_rows],
            "totals": _totals(team_rows),
            "source_totals": source_totals_by_side.get(side),
        })
    result["box_score"] = {"teams": teams, "user_stats": result["user_stats"]}
    return result


def _owned_game(session: Session, user_id: str, game_id: str) -> Optional[BasketballGameDB]:
    return session.exec(
        select(BasketballGameDB).where(
            BasketballGameDB.id == game_id,
            BasketballGameDB.user_id == user_id,
        )
    ).first()


def _game_rows(session: Session, user_id: str, game_id: str) -> list[BasketballBoxScoreDB]:
    return list(session.exec(
        select(BasketballBoxScoreDB)
        .where(
            BasketballBoxScoreDB.game_id == game_id,
            BasketballBoxScoreDB.user_id == user_id,
        )
        .order_by(BasketballBoxScoreDB.team_side, BasketballBoxScoreDB.row_index)
    ).all())


def _profile_match(user: UserDB, teams: list[dict[str, Any]]) -> dict[str, Any]:
    profile = user.get_dict("basketball_profile_json")
    jersey = profile.get("jersey_number")
    if not isinstance(jersey, int) or isinstance(jersey, bool):
        jersey = None
    return suggest_user_player_match(teams, user.name or "", jersey)


def _parse_preview(user: UserDB, source_text: str) -> dict[str, Any]:
    parsed = parse_dalk_box_score(source_text)
    parsed["player_match"] = _profile_match(user, parsed["teams"])
    return parsed


def _parse_two_team_preview(
    user: UserDB,
    own_source_text: Optional[str],
    opponent_source_text: Optional[str] = None,
) -> dict[str, Any]:
    own = parse_dalk_box_score(own_source_text or "")
    opponent = parse_dalk_box_score(opponent_source_text) if opponent_source_text else None

    own_teams = own.get("teams", [])
    if len(own_teams) > 1:
        own["valid"] = False
        own["errors"].append("Pole Box Score mojej drużyny musi zawierać tylko jedną drużynę.")

    combined_teams: list[dict[str, Any]] = []
    for team in own_teams[:1]:
        normalized = dict(team)
        normalized["side"] = "own"
        normalized["team_index"] = 0
        normalized["player_key_prefix"] = "own"
        for player_index, player in enumerate(normalized["players"]):
            player["player_key"] = f"own:{player_index}"
        combined_teams.append(normalized)

    if opponent is not None:
        opponent_teams = opponent.get("teams", [])
        if len(opponent_teams) > 1:
            opponent["valid"] = False
            opponent["errors"].append("Pole Box Score przeciwnika musi zawierać tylko jedną drużynę.")
        for team in opponent_teams[:1]:
            normalized = dict(team)
            normalized["side"] = "opponent"
            normalized["team_index"] = 1
            normalized["player_key_prefix"] = "opponent"
            for player_index, player in enumerate(normalized["players"]):
                player["player_key"] = f"opponent:{player_index}"
            combined_teams.append(normalized)

    def prefix_errors(source: dict[str, Any], label: str) -> list[str]:
        return [f"{label}: {error}" for error in source.get("errors", [])]

    errors = prefix_errors(own, "Moja drużyna")
    warnings = [
        f"Moja drużyna: {warning}"
        for warning in own.get("warnings", [])
        if "Zaimportowano dane jednej drużyny" not in warning
    ]
    discrepancies = [
        dict(item, side="own", team_name=item.get("team_name"))
        for item in own.get("discrepancies", [])
    ]
    if opponent is not None:
        errors.extend(prefix_errors(opponent, "Przeciwnik"))
        warnings.extend(
            f"Przeciwnik: {warning}"
            for warning in opponent.get("warnings", [])
            if "Zaimportowano dane jednej drużyny" not in warning
        )
        discrepancies.extend([
            dict(item, side="opponent")
            for item in opponent.get("discrepancies", [])
        ])
    else:
        warnings.append("Nie zaimportowano Box Score przeciwnika.")

    own_team = combined_teams[0] if combined_teams else None
    player_match = _profile_match(user, [own_team]) if own_team else {
        "confidence": "none",
        "suggested_player_key": None,
        "candidate_player_keys": [],
        "reason": "Brak danych swojej drużyny.",
    }
    return {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "discrepancies": discrepancies,
        "requires_confirmation": bool(discrepancies),
        "teams": combined_teams,
        "player_match": player_match,
    }


@router.get("/games")
def list_basketball_games(
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
    limit: int = Query(default=100, ge=1, le=200),
):
    games = list(session.exec(
        select(BasketballGameDB)
        .where(BasketballGameDB.user_id == user.id)
        .order_by(BasketballGameDB.game_date.desc(), BasketballGameDB.created_at.desc())
        .limit(limit)
    ).all())
    game_ids = [game.id for game in games]
    rows_by_game: dict[str, list[BasketballBoxScoreDB]] = {}
    if game_ids:
        rows = session.exec(
            select(BasketballBoxScoreDB)
            .where(
                BasketballBoxScoreDB.user_id == user.id,
                BasketballBoxScoreDB.game_id.in_(game_ids),
            )
            .order_by(BasketballBoxScoreDB.team_side, BasketballBoxScoreDB.row_index)
        ).all()
        for row in rows:
            rows_by_game.setdefault(row.game_id, []).append(row)
    return {"games": [_game_summary(game, rows_by_game.get(game.id, [])) for game in games]}


@router.post("/games")
def create_basketball_game(
    payload: BasketballGameCreateRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    game = BasketballGameDB(
        user_id=user.id,
        opponent=payload.opponent,
        game_date=payload.game_date,
        venue=payload.venue,
        competition=payload.competition,
        team_name=payload.team_name,
        category=payload.category,
        opponent_observations_json=json.dumps(payload.opponent_observations, ensure_ascii=False),
        notes=payload.notes,
        status=payload.status,
        own_score=payload.own_score,
        opponent_score=payload.opponent_score,
        source="manual",
    )
    session.add(game)
    try:
        session.commit()
        session.refresh(game)
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail="Nie udało się zapisać meczu.") from exc
    return _game_detail(game, [])


@router.post("/games/dalk-preview")
def preview_dalk_box_score(
    payload: BasketballDalkPreviewRequest,
    user: UserDB = Depends(get_current_user),
):
    own_source_text = payload.own_source_text or payload.source_text
    if not own_source_text:
        raise HTTPException(status_code=422, detail="Wklej Box Score mojej drużyny.")
    if payload.source_text and not payload.own_source_text and not payload.opponent_source_text:
        return _parse_preview(user, payload.source_text)
    return _parse_two_team_preview(user, own_source_text, payload.opponent_source_text)


@router.post("/games/dalk-import")
def import_dalk_box_score(
    payload: BasketballDalkImportRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    own_source_text = payload.own_source_text or payload.source_text
    if not own_source_text:
        raise HTTPException(status_code=422, detail="Wklej Box Score mojej drużyny.")
    legacy_import = bool(payload.source_text and not payload.own_source_text and not payload.opponent_source_text)
    parsed = (
        _parse_preview(user, payload.source_text)
        if legacy_import
        else _parse_two_team_preview(user, own_source_text, payload.opponent_source_text)
    )
    if not parsed["valid"]:
        raise HTTPException(
            status_code=422,
            detail={"message": "Import zawiera błędy. Popraw tabelę przed zapisem.", "errors": parsed["errors"]},
        )
    if parsed["requires_confirmation"] and not payload.confirm_totals_discrepancies:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Potwierdź rozbieżności względem Totals przed zapisem.",
                "discrepancies": parsed["discrepancies"],
            },
        )

    selected = next(
        (
            (team, player)
            for team in parsed["teams"]
            for player in team["players"]
            if player["player_key"] == payload.own_player_key
        ),
        None,
    )
    if selected is None:
        raise HTTPException(status_code=422, detail="Wybierz zawodnika z podglądu jako swój profil.")
    own_team = selected[0]
    if legacy_import:
        opponent_team = next((team for team in parsed["teams"] if team is not own_team), None)
    else:
        opponent_team = next(
            (team for team in parsed["teams"] if team.get("side") == "opponent"),
            None,
        )
    opponent = payload.opponent or (opponent_team.get("name") if opponent_team else None)

    fingerprint_data = payload.model_dump(
        mode="json",
        exclude={"client_id", "confirm_totals_discrepancies"},
    )
    fingerprint = hashlib.sha256(
        json.dumps(fingerprint_data, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    existing_import = session.exec(
        select(BasketballGameDB).where(
            BasketballGameDB.user_id == user.id,
            BasketballGameDB.client_id == payload.client_id,
        )
    ).first()
    if existing_import:
        if existing_import.source_fingerprint != fingerprint:
            raise HTTPException(status_code=409, detail="Identyfikator importu został już użyty dla innych danych.")
        return _game_detail(existing_import, _game_rows(session, user.id, existing_import.id))

    existing_game = None
    if payload.existing_game_id:
        existing_game = _owned_game(session, user.id, payload.existing_game_id)
        if existing_game is None:
            raise HTTPException(status_code=404, detail="Nie znaleziono zaplanowanego meczu.")
        if existing_game.status != "scheduled":
            raise HTTPException(status_code=409, detail="Można zaimportować wynik tylko do zaplanowanego meczu.")
        existing_rows = _game_rows(session, user.id, existing_game.id)
        if existing_rows:
            raise HTTPException(status_code=409, detail="Mecz ma już zapisany Box Score.")
    elif payload.game_date is None or not opponent:
        raise HTTPException(
            status_code=422,
            detail="Podaj datę i przeciwnika albo wybierz istniejący zaplanowany mecz.",
        )

    own_score = sum(player["stats"]["points"] for player in own_team["players"])
    opponent_score = (
        sum(player["stats"]["points"] for player in opponent_team["players"])
        if opponent_team else None
    )
    now = datetime.now()
    source_totals = [
        {
            "team_side": "own" if team is own_team else "opponent",
            "team_name": team.get("name"),
            "stats": team.get("totals"),
        }
        for team in parsed["teams"]
        if team.get("totals") is not None
    ]
    if existing_game:
        game = existing_game
        game.status = "played"
        game.own_score = own_score
        game.opponent_score = opponent_score
        game.source = "dalk"
        game.source_fingerprint = fingerprint
        game.team_name = game.team_name or payload.team_name or own_team.get("name")
        game.client_id = payload.client_id
        game.updated_at = now
        game.source_totals_json = json.dumps(source_totals, ensure_ascii=False)
    else:
        game = BasketballGameDB(
            user_id=user.id,
            opponent=opponent or "",
            game_date=payload.game_date,
            venue=payload.venue,
            competition=payload.competition,
            team_name=payload.team_name or own_team.get("name"),
            category=payload.category,
            opponent_observations_json=json.dumps(payload.opponent_observations, ensure_ascii=False),
            notes=payload.notes,
            status="played",
            own_score=own_score,
            opponent_score=opponent_score,
            source="dalk",
            client_id=payload.client_id,
            source_fingerprint=fingerprint,
            source_totals_json=json.dumps(source_totals, ensure_ascii=False),
        )
        session.add(game)

    try:
        session.flush()
        for team in parsed["teams"]:
            side = "own" if team is own_team else "opponent"
            team_name = team.get("name") or (
                (payload.team_name or game.team_name) if side == "own" else (opponent or game.opponent)
            )
            for row_index, player in enumerate(team["players"]):
                stats = player["stats"]
                session.add(BasketballBoxScoreDB(
                    user_id=user.id,
                    game_id=game.id,
                    team_side=side,
                    team_name=team_name,
                    row_index=row_index,
                    jersey_number=player["jersey_number"],
                    player_name=player["player_name"],
                    is_user=player["player_key"] == payload.own_player_key,
                    minutes_seconds=stats["minutes_seconds"],
                    **{field: stats[field] for field in _STAT_FIELDS},
                    efficiency=stats["efficiency"],
                ))
        session.commit()
        session.refresh(game)
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail="Ten import został już zapisany lub dane są niezgodne.") from exc
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail="Nie udało się zapisać importu Box Score.") from exc
    return _game_detail(game, _game_rows(session, user.id, game.id))


@router.get("/games/{game_id}")
def get_basketball_game(
    game_id: str,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    game = _owned_game(session, user.id, game_id)
    if game is None:
        raise HTTPException(status_code=404, detail="Nie znaleziono meczu.")
    return _game_detail(game, _game_rows(session, user.id, game.id))


@router.put("/games/{game_id}/result")
def record_basketball_game_result(
    game_id: str,
    payload: BasketballGameResultRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    game = _owned_game(session, user.id, game_id)
    if game is None:
        raise HTTPException(status_code=404, detail="Nie znaleziono meczu.")
    if game.status != "scheduled":
        raise HTTPException(status_code=409, detail="Wynik można dodać tylko do zaplanowanego meczu.")
    game.status = "played"
    game.own_score = payload.own_score
    game.opponent_score = payload.opponent_score
    game.updated_at = datetime.now()
    try:
        session.add(game)
        session.commit()
        session.refresh(game)
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail="Nie udało się zapisać wyniku meczu.") from exc
    return _game_detail(game, _game_rows(session, user.id, game.id))
