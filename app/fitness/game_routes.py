"""User-scoped basketball schedule, game details, and DALK import routes."""

import hashlib
import json
from datetime import datetime
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlmodel import Session, select

from app.auth.dependencies import get_current_user
from app.database import get_session
from app.fitness.dalk_box_score import parse_dalk_box_score, suggest_user_player_match
from app.models import BasketballBoxScoreDB, BasketballDevelopmentPlanDB, BasketballGameDB, UserDB
from app.schemas import (
    BasketballBoxScorePlayerUpdateRequest,
    BasketballDalkImportRequest,
    BasketballDalkPreviewRequest,
    BasketballDevPlanAdaptationDecisionRequest,
    BasketballDevPlanDrillPatchRequest,
    BasketballDevPlanGenerateRequest,
    BasketballDevPlanUpdateRequest,
    BasketballGameCreateRequest,
    BasketballGameResultRequest,
    BasketballGameUpdateRequest,
)
from app.sports.basketball_analytics import build_basketball_analytics
from app.sports.development_plan import (
    build_basketball_plan_diagnostic_export,
    build_basketball_plan_diagnostic_txt,
    build_weekly_adaptation_proposal,
    build_wizard_context,
    compute_execution_summary,
    generate_basketball_development_plan,
    reconcile_development_plan_view,
    suggest_basketball_drill_alternatives,
    update_single_drill_in_plan,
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
        "updated_at": game.updated_at.isoformat(),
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
    point_totals: dict[str, Optional[int]] = {}
    score_discrepancies = []
    for side, match_score in (
        ("own", game.own_score),
        ("opponent", game.opponent_score),
    ):
        side_rows = [row for row in rows if row.team_side == side]
        points = sum(row.points for row in side_rows) if side_rows else None
        point_totals[side] = points
        if points is not None and match_score is not None and points != match_score:
            score_discrepancies.append({
                "team_side": side,
                "match_score": match_score,
                "box_score_points": points,
            })
    result["box_score_point_totals"] = point_totals
    result["score_discrepancies"] = score_discrepancies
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
        totals = _totals(team_rows)
        source_total = source_totals_by_side.get(side)
        source_stats = (source_total or {}).get("stats") or {}
        source_discrepancies = [
            {
                "field": field,
                "source_value": source_stats[field],
                "current_value": totals[field],
            }
            for field in _STAT_FIELDS
            if field in source_stats
            and source_stats[field] is not None
            and totals.get(field) is not None
            and source_stats[field] != totals[field]
        ]
        teams.append({
            "side": side,
            "team_name": team_rows[0].team_name,
            "players": [_serialize_player(row) for row in team_rows],
            "totals": totals,
            "source_totals": source_total,
            "source_discrepancies": source_discrepancies,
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


@router.get("/analytics")
def get_basketball_analytics(
    period_start: Optional[str] = Query(default=None),
    period_end: Optional[str] = Query(default=None),
    comparison_start: Optional[str] = Query(default=None),
    comparison_end: Optional[str] = Query(default=None),
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Read-only basketball progress analytics from canonical game, drill, and measurement data."""
    try:
        return build_basketball_analytics(
            session=session,
            user_id=user.id,
            period_start=period_start,
            period_end=period_end,
            comparison_start=comparison_start,
            comparison_end=comparison_end,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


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


@router.patch("/games/{game_id}")
def update_basketball_game(
    game_id: str,
    payload: BasketballGameUpdateRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    game = _owned_game(session, user.id, game_id)
    if game is None:
        raise HTTPException(status_code=404, detail="Nie znaleziono meczu.")
    if payload.expected_updated_at != game.updated_at:
        raise HTTPException(status_code=409, detail="Mecz został zmieniony w innym widoku. Odśwież szczegóły i spróbuj ponownie.")
    changes = payload.model_dump(exclude_unset=True, exclude={"expected_updated_at"})
    if not changes:
        raise HTTPException(status_code=422, detail="Nie podano zmian meczu.")
    if "opponent" in changes and changes["opponent"] is None:
        raise HTTPException(status_code=422, detail="Podaj nazwę przeciwnika.")
    if "notes" in changes and changes["notes"] is None:
        changes["notes"] = ""
    if "opponent_observations" in changes:
        changes["opponent_observations_json"] = json.dumps(
            changes.pop("opponent_observations") or [],
            ensure_ascii=False,
        )

    next_status = changes.get("status", game.status)
    own_score = changes.get("own_score", game.own_score)
    opponent_score = changes.get("opponent_score", game.opponent_score)
    if next_status == "played" and (own_score is None or opponent_score is None):
        raise HTTPException(status_code=422, detail="Dla rozegranego meczu podaj wynik obu drużyn.")
    if next_status == "scheduled" and (own_score is not None or opponent_score is not None):
        raise HTTPException(status_code=422, detail="Zaplanowany mecz nie może mieć zapisanego wyniku.")

    for field, value in changes.items():
        setattr(game, field, value)
    game.updated_at = datetime.now()
    try:
        session.add(game)
        session.commit()
        session.refresh(game)
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail="Mecz został równolegle zmieniony lub dane są niezgodne.") from exc
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail="Nie udało się zaktualizować meczu.") from exc
    return _game_detail(game, _game_rows(session, user.id, game.id))


@router.patch("/games/{game_id}/box-score/{player_id}")
def update_basketball_box_score_player(
    game_id: str,
    player_id: str,
    payload: BasketballBoxScorePlayerUpdateRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    game = _owned_game(session, user.id, game_id)
    if game is None:
        raise HTTPException(status_code=404, detail="Nie znaleziono meczu.")
    player = session.exec(
        select(BasketballBoxScoreDB).where(
            BasketballBoxScoreDB.id == player_id,
            BasketballBoxScoreDB.game_id == game.id,
            BasketballBoxScoreDB.user_id == user.id,
        )
    ).first()
    if player is None:
        raise HTTPException(status_code=404, detail="Nie znaleziono zawodnika Box Score.")
    if payload.expected_updated_at != game.updated_at:
        raise HTTPException(status_code=409, detail="Mecz został zmieniony w innym widoku. Odśwież szczegóły i spróbuj ponownie.")
    changes = payload.model_dump(exclude_unset=True, exclude={"expected_updated_at"})
    if not changes:
        raise HTTPException(status_code=422, detail="Nie podano zmian zawodnika.")

    stat_fields = {
        "points", "two_pm", "two_pa", "three_pm", "three_pa", "ftm", "fta",
        "def_rebounds", "off_rebounds", "assists", "blocks", "steals",
        "turnovers", "fouls", "efficiency",
    }
    candidate = {field: getattr(player, field) for field in stat_fields}
    candidate.update({field: value for field, value in changes.items() if field in stat_fields})
    if stat_fields.intersection(changes):
        if candidate["two_pm"] > candidate["two_pa"]:
            raise HTTPException(status_code=422, detail="Trafione rzuty za 2 nie mogą przekraczać prób.")
        if candidate["three_pm"] > candidate["three_pa"]:
            raise HTTPException(status_code=422, detail="Trafione rzuty za 3 nie mogą przekraczać prób.")
        if candidate["ftm"] > candidate["fta"]:
            raise HTTPException(status_code=422, detail="Trafione rzuty wolne nie mogą przekraczać prób.")
        expected_points = candidate["two_pm"] * 2 + candidate["three_pm"] * 3 + candidate["ftm"]
        if candidate["points"] != expected_points:
            raise HTTPException(
                status_code=422,
                detail=f"Punkty zawodnika muszą odpowiadać trafieniom (oczekiwano {expected_points}).",
            )
        changes["rebounds"] = candidate["def_rebounds"] + candidate["off_rebounds"]

    for field, value in changes.items():
        setattr(player, field, value)
    game.updated_at = datetime.now()
    try:
        session.add(player)
        session.add(game)
        session.commit()
        session.refresh(player)
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail="Wiersz Box Score został równolegle zmieniony lub dane są niezgodne.") from exc
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail="Nie udało się zaktualizować statystyk zawodnika.") from exc
    return _game_detail(game, _game_rows(session, user.id, game.id))


@router.delete("/games/{game_id}")
def delete_basketball_game(
    game_id: str,
    expected_updated_at: datetime = Query(...),
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    game = _owned_game(session, user.id, game_id)
    if game is None:
        raise HTTPException(status_code=404, detail="Nie znaleziono meczu.")
    if expected_updated_at != game.updated_at:
        raise HTTPException(status_code=409, detail="Mecz został zmieniony w innym widoku. Odśwież szczegóły przed usunięciem.")
    rows = list(session.exec(
        select(BasketballBoxScoreDB).where(BasketballBoxScoreDB.game_id == game.id)
    ).all())
    if any(row.user_id != user.id for row in rows):
        raise HTTPException(
            status_code=409,
            detail="Powiązane dane mają niezgodnego właściciela; mecz nie został usunięty.",
        )
    try:
        for row in rows:
            session.delete(row)
        session.flush()
        session.delete(game)
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail="Mecz ma powiązane dane, których nie można bezpiecznie usunąć.") from exc
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail="Nie udało się usunąć meczu.") from exc
    return {"deleted": True, "id": game_id}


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


# ─── Basketball Development Plan (Stage 4) ────────────────────────────────────

def _safe_json_dict(raw: Optional[str]) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}


def _safe_json_list(raw: Optional[str]) -> list[Any]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, list) else []
    except (TypeError, ValueError, json.JSONDecodeError):
        return []


def _active_dev_plan(session: Session, user_id: str) -> Optional[BasketballDevelopmentPlanDB]:
    return session.exec(
        select(BasketballDevelopmentPlanDB)
        .where(BasketballDevelopmentPlanDB.user_id == user_id)
        .where(BasketballDevelopmentPlanDB.status == "active")
        .order_by(BasketballDevelopmentPlanDB.updated_at.desc())
    ).first()


def _serialize_dev_plan(
    row: BasketballDevelopmentPlanDB,
    session: Session,
    user_id: str,
) -> dict[str, Any]:
    plan_payload = reconcile_development_plan_view(session, user_id, _safe_json_dict(row.plan_json))
    pending = _safe_json_dict(row.pending_adaptation_json) if row.pending_adaptation_json else None
    history = _safe_json_list(row.adaptation_history_json)
    execution = compute_execution_summary(session, user_id, plan_payload)
    return {
        "id": row.id,
        "status": row.status,
        "version": row.version,
        "horizon_weeks": row.horizon_weeks,
        "current_week": row.current_week,
        "primary_goal": row.primary_goal,
        "plan": plan_payload,
        "execution": execution,
        "pending_adaptation": pending,
        "adaptation_history": history,
        "last_reviewed_at": row.last_reviewed_at.isoformat() if row.last_reviewed_at else None,
        "created_at": row.created_at.isoformat(),
        "updated_at": row.updated_at.isoformat(),
    }


@router.get("/development-plan/wizard-context")
def get_basketball_dev_plan_wizard_context(
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    return build_wizard_context(session, user)


@router.get("/development-plan")
def get_basketball_development_plan(
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    row = _active_dev_plan(session, user.id)
    if row is None:
        return {"has_plan": False, "development_plan": None}
    return {"has_plan": True, "development_plan": _serialize_dev_plan(row, session, user.id)}


@router.get("/development-plan/export")
def export_basketball_development_plan(
    format: str = Query("json", pattern="^(json|txt)$"),
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Eksportuje kompletny, niemodyfikujący raport diagnostyczny aktualnego planu koszykarskiego."""
    row = _active_dev_plan(session, user.id)
    if row is None:
        raise HTTPException(status_code=404, detail="Brak aktywnego planu rozwoju do eksportu.")

    report = build_basketball_plan_diagnostic_export(session, user, row)
    today_str = datetime.now().date().isoformat()
    if format == "txt":
        txt_content = build_basketball_plan_diagnostic_txt(report)
        filename = f"EVOLVE_Basketball_Plan_Diagnostic_{today_str}.txt"
        return Response(
            content=txt_content.encode("utf-8"),
            media_type="text/plain; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Access-Control-Expose-Headers": "Content-Disposition",
            },
        )

    filename = f"EVOLVE_Basketball_Plan_Diagnostic_{today_str}.json"
    return Response(
        content=json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8"),
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


@router.post("/development-plan/generate")
def generate_and_save_basketball_development_plan(
    payload: BasketballDevPlanGenerateRequest = BasketballDevPlanGenerateRequest(),
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    existing = list(
        session.exec(
            select(BasketballDevelopmentPlanDB)
            .where(BasketballDevelopmentPlanDB.user_id == user.id)
            .where(BasketballDevelopmentPlanDB.status == "active")
        ).all()
    )
    saved_manual_ratings: dict[str, int] = {}
    if payload.priority_ratings is None and existing:
        prev_payload = _safe_json_dict(existing[0].plan_json)
        raw_ov = prev_payload.get("user_priority_overrides")
        if isinstance(raw_ov, dict):
            saved_manual_ratings.update({
                str(k): int(v) for k, v in raw_ov.items() if isinstance(v, (int, float))
            })

    try:
        generated = generate_basketball_development_plan(
            session,
            user,
            horizon_weeks=payload.horizon_weeks,
            primary_goal=payload.primary_goal,
            priority_overrides=payload.priority_overrides,
            priority_ratings=payload.priority_ratings,
            saved_manual_ratings=saved_manual_ratings or None,
            preferred_locations=payload.preferred_locations,
            day_modes=payload.day_modes,
            day_activities=payload.day_activities,
            day_participants=payload.day_participants,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    plan_payload = generated["plan"]
    next_version = 1
    for item in existing:
        next_version = max(next_version, int(item.version or 1) + 1)
        item.status = "archived"
        item.updated_at = datetime.now()
        session.add(item)

    row = BasketballDevelopmentPlanDB(
        user_id=user.id,
        status="active",
        version=next_version,
        horizon_weeks=int(plan_payload["horizon_weeks"]),
        current_week=int(plan_payload.get("current_week", 1)),
        primary_goal=str(plan_payload.get("primary_goal") or "")[:240],
        plan_json=json.dumps(plan_payload, ensure_ascii=False),
        pending_adaptation_json=None,
        adaptation_history_json="[]",
        source_fingerprint=generated["source_fingerprint"],
    )
    try:
        session.add(row)
        session.commit()
        session.refresh(row)
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail="Nie udało się zapisać planu rozwoju.") from exc

    return {"has_plan": True, "development_plan": _serialize_dev_plan(row, session, user.id)}


@router.patch("/development-plan")
def update_basketball_development_plan(
    payload: BasketballDevPlanUpdateRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    row = _active_dev_plan(session, user.id)
    if row is None:
        raise HTTPException(status_code=404, detail="Brak aktywnego planu rozwoju.")

    patch = payload.model_dump(exclude_unset=True)
    if not patch:
        raise HTTPException(status_code=422, detail="Nie podano zmian do zapisania.")

    if (
        "priority_overrides" in patch and patch["priority_overrides"] is not None
        or "priority_ratings" in patch and patch["priority_ratings"] is not None
        or "day_activities" in patch and patch["day_activities"] is not None
        or "day_participants" in patch and patch["day_participants"] is not None
    ):
        existing_payload = _safe_json_dict(row.plan_json)
        effective_priorities = (
            patch.get("priority_overrides")
            if "priority_overrides" in patch and patch["priority_overrides"] is not None
            else None
        )
        effective_ratings = (
            patch.get("priority_ratings")
            if "priority_ratings" in patch and patch["priority_ratings"] is not None
            else None
        )
        saved_manual = existing_payload.get("user_priority_overrides") if isinstance(existing_payload.get("user_priority_overrides"), dict) else None
        effective_day_activities = (
            patch.get("day_activities")
            if "day_activities" in patch and patch["day_activities"] is not None
            else existing_payload.get("day_activities")
        )
        effective_day_participants = (
            patch.get("day_participants")
            if "day_participants" in patch and patch["day_participants"] is not None
            else existing_payload.get("day_participants")
        )
        try:
            generated = generate_basketball_development_plan(
                session,
                user,
                horizon_weeks=row.horizon_weeks,
                primary_goal=patch.get("primary_goal") or row.primary_goal,
                priority_overrides=effective_priorities,
                priority_ratings=effective_ratings,
                saved_manual_ratings=saved_manual,
                day_modes=existing_payload.get("day_modes") or None,
                day_activities=effective_day_activities,
                day_participants=effective_day_participants,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        plan_payload = generated["plan"]
        plan_payload["current_week"] = patch.get("current_week") or row.current_week
        row.plan_json = json.dumps(plan_payload, ensure_ascii=False)
        row.primary_goal = str(plan_payload.get("primary_goal") or row.primary_goal)[:240]
        row.source_fingerprint = generated["source_fingerprint"]
    else:
        plan_payload = _safe_json_dict(row.plan_json)
        if "primary_goal" in patch and patch["primary_goal"]:
            row.primary_goal = patch["primary_goal"].strip()[:240]
            plan_payload["primary_goal"] = row.primary_goal
        if "current_week" in patch and patch["current_week"] is not None:
            clamped_week = max(1, min(row.horizon_weeks, int(patch["current_week"])))
            row.current_week = clamped_week
            plan_payload["current_week"] = clamped_week
        if "five_on_five_note" in patch and isinstance(patch["five_on_five_note"], dict):
            target_day = str(patch["five_on_five_note"].get("day") or "").strip()
            obs_note = str(patch["five_on_five_note"].get("note") or "").strip()[:1000]
            for item in plan_payload.get("weekly_schedule") or []:
                if item.get("day") == target_day and item.get("activity_type") == "five_on_five":
                    item["observation_note"] = obs_note
        row.plan_json = json.dumps(plan_payload, ensure_ascii=False)

    row.updated_at = datetime.now()
    try:
        session.add(row)
        session.commit()
        session.refresh(row)
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail="Nie udało się zaktualizować planu rozwoju.") from exc

    return {"has_plan": True, "development_plan": _serialize_dev_plan(row, session, user.id)}


@router.get("/development-plan/drill-alternatives")
def get_basketball_drill_alternatives(
    activity_id: str = Query(..., min_length=1),
    drill_index: int = Query(0, ge=0),
    drill_id: Optional[str] = Query(None),
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Proponuje zgodne alternatywy dla pojedynczego drilla w aktywnym planie."""
    row = _active_dev_plan(session, user.id)
    if row is None:
        raise HTTPException(status_code=404, detail="Brak aktywnego planu rozwoju.")
    plan_payload = reconcile_development_plan_view(session, user.id, _safe_json_dict(row.plan_json))
    try:
        return suggest_basketball_drill_alternatives(
            plan_payload,
            activity_id=activity_id,
            drill_index=drill_index,
            drill_id=drill_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.patch("/development-plan/drill")
def patch_basketball_plan_drill(
    payload: BasketballDevPlanDrillPatchRequest,
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Edytuje parametry lub wymienia pojedynczy drill w aktywnym planie bez naruszania historii i innych dni."""
    row = _active_dev_plan(session, user.id)
    if row is None:
        raise HTTPException(status_code=404, detail="Brak aktywnego planu rozwoju.")
    plan_payload = reconcile_development_plan_view(session, user.id, _safe_json_dict(row.plan_json))
    try:
        updated_plan = update_single_drill_in_plan(
            plan_payload,
            activity_id=payload.activity_id,
            drill_index=payload.drill_index,
            drill_id=payload.drill_id,
            variant=payload.variant,
            sets=payload.sets,
            repetitions=payload.repetitions,
            estimated_duration_minutes=payload.estimated_duration_minutes,
            replace_with_drill_id=payload.replace_with_drill_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    row.plan_json = json.dumps(updated_plan, ensure_ascii=False)
    row.updated_at = datetime.now()
    try:
        session.add(row)
        session.commit()
        session.refresh(row)
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail="Nie udało się zapisać zmian drilla.") from exc

    return {"has_plan": True, "development_plan": _serialize_dev_plan(row, session, user.id)}


@router.post("/development-plan/review")
def review_basketball_development_plan(
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    row = _active_dev_plan(session, user.id)
    if row is None:
        raise HTTPException(status_code=404, detail="Brak aktywnego planu rozwoju do przeglądu.")

    proposal = build_weekly_adaptation_proposal(session, user, row)
    row.last_reviewed_at = datetime.now()
    if proposal.get("has_changes"):
        row.pending_adaptation_json = json.dumps(proposal, ensure_ascii=False)
    else:
        row.pending_adaptation_json = None
        next_week = min(row.horizon_weeks, int(row.current_week or 1) + 1)
        if next_week != row.current_week:
            row.current_week = next_week
            plan_payload = _safe_json_dict(row.plan_json)
            plan_payload["current_week"] = next_week
            row.plan_json = json.dumps(plan_payload, ensure_ascii=False)
        history = _safe_json_list(row.adaptation_history_json)
        history.insert(0, {
            "decision": "week_advanced",
            "decided_at": datetime.now().isoformat(),
            "summary": proposal.get("summary"),
            "reasons": proposal.get("reasons") or [],
            "changes": [],
            "note": f"Przejście do tygodnia {next_week} bez zmian kierunku.",
        })
        row.adaptation_history_json = json.dumps(history[:30], ensure_ascii=False)
    row.updated_at = datetime.now()
    try:
        session.add(row)
        session.commit()
        session.refresh(row)
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail="Nie udało się zapisać przeglądu tygodniowego.") from exc

    return {
        "review": proposal,
        "development_plan": _serialize_dev_plan(row, session, user.id),
    }


@router.post("/development-plan/adaptation/approve")
def approve_basketball_plan_adaptation(
    payload: BasketballDevPlanAdaptationDecisionRequest = BasketballDevPlanAdaptationDecisionRequest(),
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    row = _active_dev_plan(session, user.id)
    if row is None or not row.pending_adaptation_json:
        raise HTTPException(status_code=404, detail="Brak oczekującej adaptacji planu do zatwierdzenia.")

    pending = _safe_json_dict(row.pending_adaptation_json)
    proposed_plan = pending.get("proposed_plan")
    if not isinstance(proposed_plan, dict):
        raise HTTPException(status_code=422, detail="Propozycja adaptacji nie zawiera poprawnego planu.")

    history = _safe_json_list(row.adaptation_history_json)
    history.insert(0, {
        "decision": "approved",
        "decided_at": datetime.now().isoformat(),
        "summary": pending.get("summary"),
        "reasons": pending.get("reasons") or [],
        "changes": pending.get("proposed_changes") or [],
        "note": payload.note,
    })

    row.plan_json = json.dumps(proposed_plan, ensure_ascii=False)
    row.current_week = int(proposed_plan.get("current_week") or row.current_week)
    row.pending_adaptation_json = None
    row.adaptation_history_json = json.dumps(history[:30], ensure_ascii=False)
    row.updated_at = datetime.now()
    try:
        session.add(row)
        session.commit()
        session.refresh(row)
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail="Nie udało się zatwierdzić adaptacji.") from exc

    return {"status": "approved", "development_plan": _serialize_dev_plan(row, session, user.id)}


@router.post("/development-plan/adaptation/reject")
def reject_basketball_plan_adaptation(
    payload: BasketballDevPlanAdaptationDecisionRequest = BasketballDevPlanAdaptationDecisionRequest(),
    user: UserDB = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    row = _active_dev_plan(session, user.id)
    if row is None or not row.pending_adaptation_json:
        raise HTTPException(status_code=404, detail="Brak oczekującej adaptacji planu do odrzucenia.")

    pending = _safe_json_dict(row.pending_adaptation_json)
    history = _safe_json_list(row.adaptation_history_json)
    history.insert(0, {
        "decision": "rejected",
        "decided_at": datetime.now().isoformat(),
        "summary": pending.get("summary"),
        "reasons": pending.get("reasons") or [],
        "changes": pending.get("proposed_changes") or [],
        "note": payload.note,
    })

    row.pending_adaptation_json = None
    row.adaptation_history_json = json.dumps(history[:30], ensure_ascii=False)
    row.updated_at = datetime.now()
    try:
        session.add(row)
        session.commit()
        session.refresh(row)
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail="Nie udało się odrzucić adaptacji.") from exc

    return {"status": "rejected", "development_plan": _serialize_dev_plan(row, session, user.id)}

