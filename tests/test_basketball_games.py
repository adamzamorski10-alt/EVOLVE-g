from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.auth.jwt_utils import create_access_token
from app.database import engine
from app.fitness.dalk_box_score import parse_dalk_box_score, suggest_user_player_match
from app.models import BasketballBoxScoreDB, BasketballGameDB, UserDB
from main import app


client = TestClient(app)

_HEADER = "No, Player, Mins, Pts, 2PM, 2PA, 2P%, 3PM, 3PA, 3P%, FTM, FTA, FT%, DEF, OFF, REB, AST, BLK, STL, TO, PF, Eff"
_DALK = f"""North Stars
{_HEADER}
4,Alex Example,20:00,12,3,5,60,1,2,50,3,4,75,4,2,6,3,1,2,1,2,18
8,Teammate,15:00,8,3,4,75,0,0,,2,2,100,2,1,3,2,0,1,2,1,9
Totals,,35:00,20,6,9,66.7,1,2,50,5,6,83.3,6,3,9,5,1,3,3,3,27
River Club
{_HEADER}
11,Opponent One,18:00,15,2,4,50,3,5,60,2,2,100,3,1,4,4,0,1,2,3,20
12,Opponent Two,12:00,5,2,3,66.7,0,0,,1,1,100,2,1,3,1,1,0,1,2,8
Totals,,30:00,20,4,7,57.1,3,5,60,3,3,100,5,2,7,5,1,1,3,5,28
"""


def _seed_user(name: str = "Alex Example"):
    suffix = uuid.uuid4().hex[:12]
    user = UserDB(
        user_key=f"test-basketball-games:{suffix}",
        email=f"games-{suffix}@example.com",
        nickname=f"games_{suffix}",
        name=name,
        hashed_password="x",
        is_active=True,
        token_version=1,
        role="free_user",
        plan="free",
    )
    with Session(engine) as session:
        session.add(user)
        session.commit()
        session.refresh(user)
        token = create_access_token(user.id, user.email or "", user.role)
    return user.id, {"Authorization": f"Bearer {token}"}


def _import_payload(**updates):
    payload = {
        "source_text": _DALK,
        "client_id": uuid.uuid4().hex,
        "own_player_key": "0:0",
        "game_date": "2026-03-15T18:30:00",
    }
    payload.update(updates)
    return payload


def test_dalk_parser_maps_both_teams_and_calculates_percentages():
    parsed = parse_dalk_box_score(_DALK)

    assert parsed["valid"] is True
    assert len(parsed["teams"]) == 2
    assert parsed["teams"][0]["name"] == "North Stars"
    first, second = parsed["teams"][0]["players"]
    assert first["stats"]["two_pct"] == 60.0
    assert first["stats"]["ft_pct"] == 75.0
    assert second["stats"]["three_pct"] is None
    assert parsed["teams"][0]["totals"]["points"] == 20
    assert parsed["teams"][1]["totals"]["rebounds"] == 7
    assert suggest_user_player_match(parsed["teams"], "Alex Example")["confidence"] == "high"


def test_dalk_parser_rejects_inconsistent_stats_and_reports_ambiguous_name():
    invalid = _DALK.replace(
        "4,Alex Example,20:00,12,3,5,60,1,2,50,3,4,75,4,2,6",
        "4,Alex Example,20:00,13,3,5,60,1,2,50,3,4,75,4,2,7",
        1,
    )
    parsed = parse_dalk_box_score(invalid)
    assert parsed["valid"] is False
    assert any("Pts nie zgadza" in error for error in parsed["errors"])
    assert any("REB musi" in error for error in parsed["errors"])

    duplicate_name = _DALK.replace("Opponent One", "Alex Example")
    ambiguous = parse_dalk_box_score(duplicate_name)
    match = suggest_user_player_match(ambiguous["teams"], "Alex Example")
    assert match["confidence"] == "ambiguous"
    assert match["suggested_player_key"] is None


def test_dalk_parser_reports_totals_disagreement_instead_of_rewriting_values():
    inconsistent_totals = _DALK.replace("Totals,,35:00,20,6,9", "Totals,,35:00,21,6,9", 1)

    parsed = parse_dalk_box_score(inconsistent_totals)

    assert parsed["valid"] is False
    assert any("Totals" in error and "nie zgadza się" in error for error in parsed["errors"])


def test_dalk_parser_requires_the_named_headers_and_handles_tabular_input():
    missing_header = parse_dalk_box_score(_DALK.replace("2PM", "2Made", 1))
    assert missing_header["valid"] is False
    assert any("kompletu wymaganych kolumn" in error for error in missing_header["errors"])

    tabular = "\n".join(line.replace(",", "\t") for line in _DALK.strip().splitlines())
    parsed = parse_dalk_box_score(tabular)
    assert parsed["valid"] is True
    assert len(parsed["teams"]) == 2

    reordered = _DALK.replace("No, Player", "Player, No")
    for row in ("4,Alex Example", "8,Teammate", "11,Opponent One", "12,Opponent Two"):
        first, second = row.split(",", 1)
        reordered = reordered.replace(row, second + "," + first)
    reordered_parse = parse_dalk_box_score(reordered)
    assert reordered_parse["valid"] is True
    assert reordered_parse["teams"][0]["players"][0]["player_name"] == "Alex Example"


def test_dalk_import_requires_preview_confirmation_and_scopes_all_data_to_user():
    user_id, headers = _seed_user()
    _, other_headers = _seed_user("Other Player")

    preview = client.post(
        "/app/basketball/games/dalk-preview",
        headers=headers,
        json={"source_text": _DALK},
    )
    assert preview.status_code == 200
    assert preview.json()["valid"] is True
    assert preview.json()["player_match"]["suggested_player_key"] == "0:0"
    with Session(engine) as session:
        assert session.exec(select(BasketballGameDB)).all() == []

    payload = _import_payload()
    imported = client.post("/app/basketball/games/dalk-import", headers=headers, json=payload)
    assert imported.status_code == 200, imported.text
    game = imported.json()
    assert game["status"] == "played"
    assert game["own_score"] == 20
    assert game["opponent_score"] == 20
    assert game["user_stats"]["two_pct"] == 60.0
    assert game["box_score"]["teams"][1]["totals"]["points"] == 20
    assert sum(player["is_user"] for team in game["box_score"]["teams"] for player in team["players"]) == 1

    replay = client.post("/app/basketball/games/dalk-import", headers=headers, json=payload)
    assert replay.status_code == 200
    assert replay.json()["id"] == game["id"]
    assert client.get(f"/app/basketball/games/{game['id']}", headers=other_headers).status_code == 404
    assert client.get("/app/basketball/games", headers=other_headers).json()["games"] == []

    invalid_payload = _import_payload(
        source_text=_DALK.replace(",12,3,5,60,", ",13,3,5,60,", 1),
    )
    invalid_response = client.post(
        "/app/basketball/games/dalk-import",
        headers=headers,
        json=invalid_payload,
    )
    assert invalid_response.status_code == 422
    with Session(engine) as session:
        assert len(session.exec(select(BasketballGameDB).where(BasketballGameDB.user_id == user_id)).all()) == 1
        assert len(session.exec(select(BasketballBoxScoreDB).where(BasketballBoxScoreDB.user_id == user_id)).all()) == 4


def test_manual_schedule_and_result_flow_is_validated_and_user_scoped():
    _, headers = _seed_user()
    _, other_headers = _seed_user("Other Player")
    scheduled = client.post("/app/basketball/games", headers=headers, json={
        "opponent": "Riverside",
        "game_date": "2026-04-04T17:00:00",
        "venue": "Hala główna",
        "competition": "Liga",
        "opponent_observations": ["zone_defense", "fast_breaks"],
        "status": "scheduled",
    })
    assert scheduled.status_code == 200, scheduled.text
    game_id = scheduled.json()["id"]
    assert scheduled.json()["opponent_observation_source"] == "user_observed"
    assert client.get("/app/basketball/games", headers=other_headers).json()["games"] == []

    invalid_played = client.post("/app/basketball/games", headers=headers, json={
        "opponent": "Riverside",
        "game_date": "2026-04-04T17:00:00",
        "status": "played",
    })
    assert invalid_played.status_code == 422

    result = client.put(
        f"/app/basketball/games/{game_id}/result",
        headers=headers,
        json={"own_score": 78, "opponent_score": 71},
    )
    assert result.status_code == 200
    assert result.json()["status"] == "played"
    assert result.json()["result"] == "win"
    assert client.put(
        f"/app/basketball/games/{game_id}/result",
        headers=other_headers,
        json={"own_score": 1, "opponent_score": 0},
    ).status_code == 404
