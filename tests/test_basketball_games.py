from __future__ import annotations

import csv
import html
import json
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

_SPLIT_DALK_PLAYERS = (
    (1, "**[Adam Zamorski](https://dalk.invalid/player/1)**",
     "33:47\t4\t1\t10\t10\t0\t0\t0\t2\t12\t16.7\t4\t1\t5\t3\t0\t0\t7\t2\t-14"),
    (11, "Player 11",
     "29:38\t1\t0\t6\t0\t0\t2\t0\t1\t2\t50\t1\t1\t2\t0\t0\t1\t4\t4\t-9"),
    (6, "Player 6",
     "28:10\t9\t4\t7\t57.1\t0\t0\t0\t1\t2\t50\t10\t4\t14\t0\t3\t2\t4\t5\t20"),
    (99, "Player 99",
     "4:42\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t1\t1\t0\t0\t0\t0\t0\t1"),
    (5, "Player 5",
     "10:20\t4\t2\t2\t100\t0\t0\t0\t0\t0\t0\t1\t1\t2\t0\t0\t0\t1\t0\t5"),
    (0, "Player 0",
     "9:29\t0\t0\t1\t0\t0\t0\t0\t0\t0\t0\t2\t0\t2\t0\t0\t0\t1\t1\t0"),
    (88, "Player 88",
     "3:43\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0"),
    (3, "Player 3",
     "10:04\t0\t0\t2\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t1\t-2"),
    (33, "Player 33",
     "29:38\t4\t2\t6\t33.3\t0\t0\t0\t0\t1\t0\t2\t2\t4\t0\t0\t1\t6\t4\t-2"),
)
_SPLIT_DALK_TOTALS = (
    "Totals\t\t\t24\t10\t42\t23.8\t0\t3\t0.0\t4\t19\t21.1"
    "\t31\t11\t42\t6\t3\t6\t31\t18\t0.0"
)


def _split_dalk_text() -> str:
    lines = [_HEADER.replace(", ", "\t")]
    for number, name, stats in _SPLIT_DALK_PLAYERS:
        lines.extend((f"{number}\t", "", name, stats))
    lines.append(_SPLIT_DALK_TOTALS)
    return "\r\n".join(lines)


def _seed_user(name: str = "Alex Example", jersey_number: int | None = None):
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
        basketball_profile_json=json.dumps(
            {"jersey_number": jersey_number} if jersey_number is not None else {}
        ),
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


def _opponent_dalk_with_players(count: int = 11) -> str:
    lines = ["River Club", _HEADER]
    totals_points = sum(2 if number % 2 else 0 for number in range(1, count + 1))
    totals_two_pm = (count + 1) // 2
    totals_two_pct = round(totals_two_pm / (count * 2) * 100, 1)
    for number in range(1, count + 1):
        points = 2 if number % 2 else 0
        two_pm = 1 if number % 2 else 0
        two_pct = 50 if number % 2 else 0
        lines.append(
            f"{number},Opponent {number},10:00,{points},{two_pm},2,{two_pct},0,0,,"
            f"0,0,,1,1,2,1,0,0,1,1,{points}"
        )
    lines.append(
        f"Totals,,110:00,{totals_points},"
        f"{totals_two_pm},{count * 2},{totals_two_pct},0,0,,0,0,,"
        f"{count},{count},{count * 2},{count},0,0,{count},{count},12"
    )
    return "\n".join(lines)


def _with_rebound_total_mismatch(source_text: str) -> str:
    lines = []
    for line in source_text.splitlines():
        delimiter = "\t" if "\t" in line else ","
        cells = next(csv.reader([line], delimiter=delimiter, skipinitialspace=True))
        if len(cells) == 22 and any(cell.strip().casefold() == "totals" for cell in cells[:2]):
            cells[15] = str(int(cells[13]) + int(cells[14]) + 1)
            line = delimiter.join(cells)
        lines.append(line)
    return "\n".join(lines)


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


def test_dalk_parser_reassembles_split_tsv_rows_and_reports_all_source_discrepancies():
    parsed = parse_dalk_box_score(_split_dalk_text())

    assert parsed["valid"] is True, parsed["errors"]
    assert parsed["requires_confirmation"] is True
    assert len(parsed["teams"]) == 1
    team = parsed["teams"][0]
    assert len(team["players"]) == 9
    assert team["players"][0]["player_name"] == "Adam Zamorski"
    assert team["players"][0]["jersey_number"] == 1
    assert team["players"][0]["stats"]["points"] == 4
    assert team["players"][0]["stats"]["two_pct"] == 10.0
    assert team["totals"]["points"] == 24

    discrepancies = {
        item["field"]: (item["totals_value"], item["players_sum"])
        for item in parsed["discrepancies"]
    }
    assert discrepancies == {
        "points": (24, 22),
        "two_pm": (10, 9),
        "two_pa": (42, 34),
        "three_pa": (3, 2),
        "fta": (19, 17),
        "def_rebounds": (31, 20),
        "off_rebounds": (11, 10),
        "rebounds": (42, 30),
        "assists": (6, 3),
        "steals": (6, 4),
        "turnovers": (31, 23),
        "fouls": (18, 17),
        "efficiency": (0, -1),
    }
    assert suggest_user_player_match(parsed["teams"], "Adam Zamorski", 1)["confidence"] == "high"

    mismatch = suggest_user_player_match(parsed["teams"], "Adam Zamorski", 11)
    assert mismatch["confidence"] == "medium"
    assert mismatch["suggested_player_key"] is None


def test_dalk_parser_handles_markdown_tables_and_html_player_links():
    first_team_lines = _DALK.split("River Club", 1)[0].splitlines()
    rows = [next(csv.reader([line])) for line in first_team_lines if "," in line]

    markdown_lines = ["North Stars"]
    markdown_rows = [list(row) for row in rows]
    for row in markdown_rows:
        if row[1] == "Alex Example":
            row[1] = "**[Alex Example](https://dalk.invalid/player/4)**"
        markdown_lines.append("| " + " | ".join(row) + " |")
        if row == rows[0]:
            markdown_lines.append("| " + " | ".join(["---"] * len(row)) + " |")
    markdown = "\n".join(markdown_lines)

    parsed_markdown = parse_dalk_box_score(markdown)
    assert parsed_markdown["valid"] is True, parsed_markdown["errors"]
    assert parsed_markdown["teams"][0]["players"][0]["player_name"] == "Alex Example"

    html_rows = [rows[0], rows[1], rows[2], rows[3]]
    html_lines = ["<table><caption>North Stars</caption><thead><tr>"]
    html_lines.extend(f"<th>{html.escape(value)}</th>" for value in html_rows[0])
    html_lines.append("</tr></thead><tbody>")
    for row in html_rows[1:]:
        html_lines.append("<tr>")
        for index, value in enumerate(row):
            cell = (
                '<a href="https://dalk.invalid/player/4"><b>Alex Example</b></a>'
                if index == 1 and value == "Alex Example"
                else html.escape(value)
            )
            html_lines.append(f"<td>{cell}</td>")
        html_lines.append("</tr>")
    html_lines.append("</tbody></table>")

    parsed_html = parse_dalk_box_score("\n".join(html_lines))
    assert parsed_html["valid"] is True, parsed_html["errors"]
    assert parsed_html["teams"][0]["name"] == "North Stars"
    assert parsed_html["teams"][0]["players"][0]["player_name"] == "Alex Example"
    assert parsed_html["teams"][0]["totals"]["points"] == 20


def test_dalk_parser_rejects_missing_players_and_incomplete_rows():
    header = _HEADER.replace(", ", "\t")
    totals_only = f"{header}\n{_SPLIT_DALK_TOTALS}"
    missing_players = parse_dalk_box_score(totals_only)
    assert missing_players["valid"] is False
    assert any("brak wierszy zawodników" in error for error in missing_players["errors"])
    assert missing_players["discrepancies"] == []

    malformed = parse_dalk_box_score(f"{header}\n1\t\nOnly a name\n20:00\t4\t1")
    assert malformed["valid"] is False
    assert any("niekompletny wiersz zawodnika" in error for error in malformed["errors"])
    assert any("oczekiwano 22 kolumn" in error for error in malformed["errors"])


def test_dalk_stat_disagreements_are_warnings_and_impossible_attempts_still_block():
    invalid = _DALK.replace(
        "4,Alex Example,20:00,12,3,5,60,1,2,50,3,4,75,4,2,6",
        "4,Alex Example,20:00,13,3,5,60,1,2,50,3,4,75,4,2,7",
        1,
    )
    parsed = parse_dalk_box_score(invalid)
    assert parsed["valid"] is True, parsed["errors"]
    assert parsed["errors"] == []
    assert parsed["requires_confirmation"] is True
    assert any("Pts (13)" in warning for warning in parsed["warnings"])
    assert any("REB (7)" in warning and "DEF + OFF (4 + 2 = 6)" in warning for warning in parsed["warnings"])
    assert any(
        item["row_type"] == "player"
        and item["player_name"] == "Alex Example"
        and item["field"] == "points"
        and item["reported_value"] == 13
        and item["expected_value"] == 12
        for item in parsed["discrepancies"]
    )

    impossible_attempts = parse_dalk_box_score(
        _DALK.replace(
            "4,Alex Example,20:00,12,3,5,60",
            "4,Alex Example,20:00,12,6,5,60",
            1,
        )
    )
    assert impossible_attempts["valid"] is False
    assert any("2PM nie może przekraczać" in error for error in impossible_attempts["errors"])

    duplicate_name = _DALK.replace("Opponent One", "Alex Example")
    ambiguous = parse_dalk_box_score(duplicate_name)
    match = suggest_user_player_match(ambiguous["teams"], "Alex Example")
    assert match["confidence"] == "ambiguous"
    assert match["suggested_player_key"] is None


def test_dalk_parser_reports_totals_disagreement_instead_of_rewriting_values():
    inconsistent_totals = _DALK.replace(
        "Totals,,35:00,20,6,9,66.7,1,2,50,5,6,83.3",
        "Totals,,35:00,21,6,9,66.7,1,2,50,6,6,100",
        1,
    )

    parsed = parse_dalk_box_score(inconsistent_totals)

    assert parsed["valid"] is True
    assert parsed["requires_confirmation"] is True
    disagreements = {
        item["field"]: (item["totals_value"], item["players_sum"])
        for item in parsed["discrepancies"]
    }
    assert disagreements["points"] == (21, 20)
    assert disagreements["ftm"] == (6, 5)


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
        assert session.exec(select(BasketballGameDB).where(BasketballGameDB.user_id == user_id)).all() == []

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


def test_dalk_import_requires_totals_ack_and_preserves_source_totals_for_one_team():
    user_id, headers = _seed_user("Adam Zamorski", jersey_number=1)
    _, other_headers = _seed_user("Another User")
    source_text = _split_dalk_text()
    preview = client.post(
        "/app/basketball/games/dalk-preview",
        headers=headers,
        json={"source_text": source_text},
    )
    assert preview.status_code == 200
    assert preview.json()["player_match"]["confidence"] == "high"
    assert preview.json()["player_match"]["suggested_player_key"] == "0:0"
    assert len(preview.json()["teams"][0]["players"]) == 9
    assert preview.json()["requires_confirmation"] is True

    payload = _import_payload(
        source_text=source_text,
        own_player_key="0:0",
        opponent="Opponent",
    )
    requires_ack = client.post(
        "/app/basketball/games/dalk-import",
        headers=headers,
        json=payload,
    )
    assert requires_ack.status_code == 422
    assert "discrepancies" in requires_ack.json()["detail"]
    with Session(engine) as session:
        assert session.exec(
            select(BasketballGameDB).where(BasketballGameDB.user_id == user_id)
        ).all() == []

    payload["confirm_totals_discrepancies"] = True
    imported = client.post(
        "/app/basketball/games/dalk-import",
        headers=headers,
        json=payload,
    )
    assert imported.status_code == 200, imported.text
    game = imported.json()
    assert game["own_score"] == 22
    assert game["opponent_score"] is None
    assert len(game["box_score"]["teams"][0]["players"]) == 9
    assert game["box_score"]["teams"][0]["totals"]["points"] == 22
    assert game["box_score"]["teams"][0]["source_totals"]["stats"]["points"] == 24
    assert game["box_score"]["teams"][0]["source_totals"]["stats"]["two_pa"] == 42

    replay = client.post(
        "/app/basketball/games/dalk-import",
        headers=headers,
        json=payload,
    )
    assert replay.status_code == 200
    assert replay.json()["id"] == game["id"]
    assert client.get(f"/app/basketball/games/{game['id']}", headers=other_headers).status_code == 404

    with Session(engine) as session:
        stored_game = session.exec(
            select(BasketballGameDB).where(BasketballGameDB.user_id == user_id)
        ).one()
        stored_totals = json.loads(stored_game.source_totals_json or "[]")
        assert stored_totals[0]["stats"]["points"] == 24
        assert stored_totals[0]["stats"]["two_pa"] == 42
        assert len(session.exec(
            select(BasketballBoxScoreDB).where(
                BasketballBoxScoreDB.user_id == user_id,
                BasketballBoxScoreDB.game_id == game["id"],
            )
        ).all()) == 9


def test_dalk_two_team_preview_import_and_optional_opponent():
    user_id, headers = _seed_user("Adam Zamorski", jersey_number=1)
    _, other_headers = _seed_user("Other Player")
    own_source = _split_dalk_text()
    opponent_source = _opponent_dalk_with_players(11)

    preview = client.post(
        "/app/basketball/games/dalk-preview",
        headers=headers,
        json={
            "own_source_text": own_source,
            "opponent_source_text": opponent_source,
        },
    )
    assert preview.status_code == 200
    body = preview.json()
    assert body["valid"] is True
    assert body["player_match"]["confidence"] == "high"
    assert body["player_match"]["suggested_player_key"] == "own:0"
    own_team = next(team for team in body["teams"] if team["side"] == "own")
    opponent_team = next(team for team in body["teams"] if team["side"] == "opponent")
    assert len(own_team["players"]) == 9
    assert len(opponent_team["players"]) == 11
    assert own_team["totals"]["points"] == 24
    assert opponent_team["totals"]["points"] == 12

    payload = _import_payload(
        own_source_text=own_source,
        opponent_source_text=opponent_source,
        own_player_key="own:0",
        opponent="River Club",
        confirm_totals_discrepancies=False,
    )
    payload.pop("source_text", None)
    requires_ack = client.post(
        "/app/basketball/games/dalk-import",
        headers=headers,
        json=payload,
    )
    assert requires_ack.status_code == 422
    assert "discrepancies" in requires_ack.json()["detail"]

    payload["confirm_totals_discrepancies"] = True
    imported = client.post(
        "/app/basketball/games/dalk-import",
        headers=headers,
        json=payload,
    )
    assert imported.status_code == 200, imported.text
    game = imported.json()
    assert game["opponent"] == "River Club"
    assert game["own_score"] == 22
    assert game["opponent_score"] == 12
    assert len(game["box_score"]["teams"]) == 2
    assert len(next(team for team in game["box_score"]["teams"] if team["side"] == "own")["players"]) == 9
    assert len(next(team for team in game["box_score"]["teams"] if team["side"] == "opponent")["players"]) == 11
    assert sum(player["is_user"] for team in game["box_score"]["teams"] for player in team["players"]) == 1

    replay = client.post(
        "/app/basketball/games/dalk-import",
        headers=headers,
        json=payload,
    )
    assert replay.status_code == 200
    assert replay.json()["id"] == game["id"]
    assert client.get(f"/app/basketball/games/{game['id']}", headers=other_headers).status_code == 404

    with Session(engine) as session:
        stored = session.exec(
            select(BasketballGameDB).where(BasketballGameDB.user_id == user_id)
        ).all()
        assert len(stored) == 1
        rows = session.exec(
            select(BasketballBoxScoreDB).where(BasketballBoxScoreDB.game_id == game["id"])
        ).all()
        assert len(rows) == 20
        assert sum(row.team_side == "own" for row in rows) == 9
        assert sum(row.team_side == "opponent" for row in rows) == 11

    missing_opponent = client.post(
        "/app/basketball/games/dalk-preview",
        headers=headers,
        json={"own_source_text": own_source},
    )
    assert missing_opponent.status_code == 200
    assert any("Nie zaimportowano Box Score przeciwnika" in warning for warning in missing_opponent.json()["warnings"])


def test_dalk_two_team_stat_warnings_allow_selection_and_confirmed_import_without_rewriting_source():
    user_id, headers = _seed_user("Adam Zamorski", jersey_number=1)
    _, other_headers = _seed_user("Other Player")
    own_source = _with_rebound_total_mismatch(_split_dalk_text())
    opponent_source = _with_rebound_total_mismatch(_opponent_dalk_with_players(11))

    preview = client.post(
        "/app/basketball/games/dalk-preview",
        headers=headers,
        json={
            "own_source_text": own_source,
            "opponent_source_text": opponent_source,
        },
    )
    assert preview.status_code == 200
    body = preview.json()
    assert body["valid"] is True
    assert body["errors"] == []
    assert body["requires_confirmation"] is True
    assert len(next(team for team in body["teams"] if team["side"] == "own")["players"]) == 9
    assert len(next(team for team in body["teams"] if team["side"] == "opponent")["players"]) == 11
    assert body["player_match"]["confidence"] == "high"
    assert body["player_match"]["suggested_player_key"] == "own:0"
    own_team = next(team for team in body["teams"] if team["side"] == "own")
    opponent_team = next(team for team in body["teams"] if team["side"] == "opponent")
    assert [player["player_key"] for player in own_team["players"]] == [
        f"own:{index}" for index in range(9)
    ]
    assert all(player["player_key"].startswith("opponent:") for player in opponent_team["players"])
    assert any("REB (43)" in warning and "DEF + OFF (31 + 11 = 42)" in warning for warning in body["warnings"])
    assert any("REB (23)" in warning and "DEF + OFF (11 + 11 = 22)" in warning for warning in body["warnings"])
    assert {item["side"] for item in body["discrepancies"]} == {"own", "opponent"}

    payload = _import_payload(
        source_text=None,
        own_source_text=own_source,
        opponent_source_text=opponent_source,
        own_player_key="own:0",
        opponent="River Club",
    )
    payload.pop("source_text", None)
    needs_confirmation = client.post(
        "/app/basketball/games/dalk-import",
        headers=headers,
        json=payload,
    )
    assert needs_confirmation.status_code == 422
    assert needs_confirmation.json()["detail"]["discrepancies"]
    with Session(engine) as session:
        assert session.exec(
            select(BasketballGameDB).where(BasketballGameDB.user_id == user_id)
        ).all() == []

    payload["confirm_totals_discrepancies"] = True
    imported = client.post(
        "/app/basketball/games/dalk-import",
        headers=headers,
        json=payload,
    )
    assert imported.status_code == 200, imported.text
    game = imported.json()
    assert game["own_score"] == 22
    assert game["opponent_score"] == 12
    own_team = next(team for team in game["box_score"]["teams"] if team["side"] == "own")
    opponent_team = next(team for team in game["box_score"]["teams"] if team["side"] == "opponent")
    assert len(own_team["players"]) == 9
    assert len(opponent_team["players"]) == 11
    assert own_team["players"][0]["player_name"] == "Adam Zamorski"
    assert own_team["players"][0]["points"] == 4
    assert opponent_team["players"][0]["points"] == 2
    assert own_team["source_totals"]["stats"]["points"] == 24
    assert own_team["source_totals"]["stats"]["rebounds"] == 43
    assert own_team["source_totals"]["stats"]["two_pa"] == 42
    assert opponent_team["source_totals"]["stats"]["rebounds"] == 23

    assert client.get(
        f"/app/basketball/games/{game['id']}",
        headers=other_headers,
    ).status_code == 404
    with Session(engine) as session:
        stored_game = session.exec(
            select(BasketballGameDB).where(BasketballGameDB.user_id == user_id)
        ).one()
        stored_totals = json.loads(stored_game.source_totals_json or "[]")
        assert [(item["team_side"], item["stats"]["rebounds"]) for item in stored_totals] == [
            ("own", 43),
            ("opponent", 23),
        ]
        rows = session.exec(
            select(BasketballBoxScoreDB).where(
                BasketballBoxScoreDB.user_id == user_id,
                BasketballBoxScoreDB.game_id == game["id"],
            )
        ).all()
        assert len(rows) == 20
        assert sum(row.team_side == "own" for row in rows) == 9
        assert sum(row.team_side == "opponent" for row in rows) == 11


def test_dalk_missing_opponent_import_is_allowed():
    user_id, headers = _seed_user("Adam Zamorski", jersey_number=1)
    own_source = _split_dalk_text()
    payload = _import_payload(
        source_text=None,
        own_source_text=own_source,
        opponent_source_text=None,
        own_player_key="own:0",
        opponent="Nieznany przeciwnik",
        confirm_totals_discrepancies=True,
    )
    payload.pop("source_text", None)

    imported = client.post(
        "/app/basketball/games/dalk-import",
        headers=headers,
        json=payload,
    )
    assert imported.status_code == 200, imported.text
    game = imported.json()
    assert game["own_score"] == 22
    assert game["opponent_score"] is None
    assert len(game["box_score"]["teams"]) == 1
    assert game["box_score"]["teams"][0]["side"] == "own"
    assert len(game["box_score"]["teams"][0]["players"]) == 9

    with Session(engine) as session:
        assert len(session.exec(
            select(BasketballGameDB).where(BasketballGameDB.user_id == user_id)
        ).all()) == 1
        assert len(session.exec(
            select(BasketballBoxScoreDB).where(BasketballBoxScoreDB.game_id == game["id"])
        ).all()) == 9


def test_dalk_two_team_independent_counts_and_opponent_discrepancy():
    _, headers = _seed_user("Adam Zamorski", jersey_number=1)
    own_source = _split_dalk_text()

    for count in (10, 12, 15):
        preview = client.post(
            "/app/basketball/games/dalk-preview",
            headers=headers,
            json={
                "own_source_text": own_source,
                "opponent_source_text": _opponent_dalk_with_players(count),
            },
        )
        assert preview.status_code == 200
        opponent_team = next(team for team in preview.json()["teams"] if team["side"] == "opponent")
        assert len(opponent_team["players"]) == count

    opponent_source = _opponent_dalk_with_players(11).replace(
        "Totals,,110:00,12,",
        "Totals,,110:00,999,",
        1,
    )
    mismatch_preview = client.post(
        "/app/basketball/games/dalk-preview",
        headers=headers,
        json={
            "own_source_text": own_source,
            "opponent_source_text": opponent_source,
        },
    )
    assert mismatch_preview.status_code == 200
    mismatch_body = mismatch_preview.json()
    assert mismatch_body["requires_confirmation"] is True
    assert any(
        item["side"] == "opponent" and item["field"] == "points"
        for item in mismatch_body["discrepancies"]
    )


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


def test_game_metadata_and_both_box_scores_can_be_edited_without_changing_other_rows():
    user_id, headers = _seed_user("Alex Example", jersey_number=4)
    _, other_headers = _seed_user("Other Player")
    imported = client.post(
        "/app/basketball/games/dalk-import",
        headers=headers,
        json=_import_payload(),
    )
    assert imported.status_code == 200, imported.text
    game = imported.json()
    game_id = game["id"]
    before = {
        side: next(team for team in game["box_score"]["teams"] if team["side"] == side)
        for side in ("own", "opponent")
    }
    own_player = before["own"]["players"][0]
    own_teammate = before["own"]["players"][1]
    opponent_player = before["opponent"]["players"][0]
    opponent_teammate = before["opponent"]["players"][1]

    metadata = client.patch(
        f"/app/basketball/games/{game_id}",
        headers=headers,
        json={"expected_updated_at": game["updated_at"], "venue": "Hala B"},
    )
    assert metadata.status_code == 200, metadata.text
    assert metadata.json()["venue"] == "Hala B"
    assert metadata.json()["opponent"] == game["opponent"]
    assert metadata.json()["game_date"] == game["game_date"]
    assert metadata.json()["notes"] == game["notes"]
    stale_edit = client.patch(
        f"/app/basketball/games/{game_id}",
        headers=headers,
        json={"expected_updated_at": game["updated_at"], "category": "Nieaktualne"},
    )
    assert stale_edit.status_code == 409

    own_update = client.patch(
        f"/app/basketball/games/{game_id}/box-score/{own_player['id']}",
        headers=headers,
        json={
            "expected_updated_at": metadata.json()["updated_at"],
            "player_name": "Alex corrected",
            "jersey_number": 5,
            "minutes_seconds": 1260,
            "points": 13,
            "ftm": 4,
            "off_rebounds": 3,
        },
    )
    assert own_update.status_code == 200, own_update.text
    own_body = own_update.json()
    own_team = next(team for team in own_body["box_score"]["teams"] if team["side"] == "own")
    updated_own = next(player for player in own_team["players"] if player["id"] == own_player["id"])
    unchanged_own = next(player for player in own_team["players"] if player["id"] == own_teammate["id"])
    assert updated_own["player_name"] == "Alex corrected"
    assert updated_own["jersey_number"] == 5
    assert updated_own["minutes_seconds"] == 1260
    assert updated_own["points"] == 13
    assert updated_own["ft_pct"] == 100.0
    assert updated_own["rebounds"] == updated_own["off_rebounds"] + updated_own["def_rebounds"] == 7
    assert unchanged_own == own_teammate
    assert own_team["totals"]["points"] == 21
    assert own_team["source_totals"]["stats"]["points"] == 20
    assert any(item["field"] == "points" for item in own_team["source_discrepancies"])
    assert own_body["own_score"] == game["own_score"]
    assert own_body["score_discrepancies"] == [{
        "team_side": "own",
        "match_score": game["own_score"],
        "box_score_points": 21,
    }]

    opponent_update = client.patch(
        f"/app/basketball/games/{game_id}/box-score/{opponent_player['id']}",
        headers=headers,
        json={
            "expected_updated_at": own_body["updated_at"],
            "points": 12,
            "three_pm": 2,
        },
    )
    assert opponent_update.status_code == 200, opponent_update.text
    opponent_body = opponent_update.json()
    opponent_team = next(team for team in opponent_body["box_score"]["teams"] if team["side"] == "opponent")
    updated_opponent = next(
        player for player in opponent_team["players"] if player["id"] == opponent_player["id"]
    )
    unchanged_opponent = next(
        player for player in opponent_team["players"] if player["id"] == opponent_teammate["id"]
    )
    assert updated_opponent["points"] == 12
    assert updated_opponent["three_pct"] == 40.0
    assert unchanged_opponent == opponent_teammate
    assert opponent_team["totals"]["points"] == 17
    assert opponent_body["opponent_score"] == game["opponent_score"]

    listed = client.get("/app/basketball/games", headers=headers)
    assert listed.status_code == 200
    listed_game = next(item for item in listed.json()["games"] if item["id"] == game_id)
    assert listed_game["venue"] == "Hala B"
    assert listed_game["user_stats"]["points"] == 13
    assert listed_game["box_score_point_totals"]["own"] == 21
    assert listed_game["score_discrepancies"][0]["box_score_points"] == 21
    assert client.patch(
        f"/app/basketball/games/{game_id}",
        headers=other_headers,
        json={
            "expected_updated_at": opponent_body["updated_at"],
            "venue": "Nieuprawniona zmiana",
        },
    ).status_code == 404
    assert client.patch(
        f"/app/basketball/games/{game_id}/box-score/{own_player['id']}",
        headers=other_headers,
        json={"expected_updated_at": opponent_body["updated_at"], "points": 0},
    ).status_code == 404

    with Session(engine) as session:
        stored_game = session.exec(
            select(BasketballGameDB).where(
                BasketballGameDB.id == game_id,
                BasketballGameDB.user_id == user_id,
            )
        ).one()
        stored_source_totals = json.loads(stored_game.source_totals_json or "[]")
        assert stored_source_totals[0]["stats"]["points"] == 20


def test_box_score_edits_reject_invalid_stats_without_changing_saved_data():
    _, headers = _seed_user("Alex Example")
    imported = client.post(
        "/app/basketball/games/dalk-import",
        headers=headers,
        json=_import_payload(),
    )
    assert imported.status_code == 200, imported.text
    game = imported.json()
    player = game["box_score"]["teams"][0]["players"][0]

    invalid_attempts = client.patch(
        f"/app/basketball/games/{game['id']}/box-score/{player['id']}",
        headers=headers,
        json={"expected_updated_at": game["updated_at"], "two_pm": 6},
    )
    assert invalid_attempts.status_code == 422
    invalid_points = client.patch(
        f"/app/basketball/games/{game['id']}/box-score/{player['id']}",
        headers=headers,
        json={"expected_updated_at": game["updated_at"], "points": 99},
    )
    assert invalid_points.status_code == 422
    assert invalid_attempts.json()["detail"]
    assert invalid_points.json()["detail"]
    unchanged = client.get(f"/app/basketball/games/{game['id']}", headers=headers).json()
    unchanged_player = unchanged["box_score"]["teams"][0]["players"][0]
    assert unchanged_player["two_pm"] == player["two_pm"]
    assert unchanged_player["points"] == player["points"]


def test_game_delete_removes_box_scores_atomically_and_is_user_scoped():
    user_id, headers = _seed_user("Alex Example")
    _, other_headers = _seed_user("Other Player")
    imported = client.post(
        "/app/basketball/games/dalk-import",
        headers=headers,
        json=_import_payload(),
    )
    assert imported.status_code == 200, imported.text
    game_id = imported.json()["id"]

    delete_url = f"/app/basketball/games/{game_id}"
    delete_params = {"expected_updated_at": imported.json()["updated_at"]}
    denied = client.delete(delete_url, headers=other_headers, params=delete_params)
    assert denied.status_code == 404
    assert client.get(f"/app/basketball/games/{game_id}", headers=headers).status_code == 200

    deleted = client.delete(delete_url, headers=headers, params=delete_params)
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True, "id": game_id}
    assert client.get(f"/app/basketball/games/{game_id}", headers=headers).status_code == 404
    assert all(item["id"] != game_id for item in client.get(
        "/app/basketball/games", headers=headers
    ).json()["games"])
    with Session(engine) as session:
        assert session.exec(
            select(BasketballGameDB).where(BasketballGameDB.id == game_id)
        ).first() is None
        assert session.exec(
            select(BasketballBoxScoreDB).where(BasketballBoxScoreDB.game_id == game_id)
        ).all() == []
        assert session.exec(
            select(BasketballGameDB).where(BasketballGameDB.user_id == user_id)
        ).all() == []


def test_game_detail_without_box_score_and_incomplete_metadata():
    _, headers = _seed_user("Alex Example")
    _, other_headers = _seed_user("Other Player")
    created = client.post(
        "/app/basketball/games",
        headers=headers,
        json={
            "opponent": "Minimal Rywal",
            "game_date": "2026-12-20T18:30:00",
            "status": "played",
            "own_score": 68,
            "opponent_score": 64,
            "notes": "Dobra obrona w 4 kwarcie",
            "opponent_observations": ["zone_defense"],
        },
    )
    assert created.status_code == 200, created.text
    game_id = created.json()["id"]

    detail = client.get(f"/app/basketball/games/{game_id}", headers=headers)
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["opponent"] == "Minimal Rywal"
    assert body["team_name"] is None
    assert body["venue"] is None
    assert body["competition"] is None
    assert body["box_score_available"] is False
    assert body["box_score"] == {"teams": [], "user_stats": None}
    assert body["notes"] == "Dobra obrona w 4 kwarcie"
    assert body["opponent_observations"] == ["zone_defense"]
    assert body["result"] == "win"

    missing = client.get("/app/basketball/games/nonexistent-id", headers=headers)
    assert missing.status_code == 404
    denied = client.get(f"/app/basketball/games/{game_id}", headers=other_headers)
    assert denied.status_code == 404


def test_game_detail_modal_and_preview_button_in_index_html():
    from pathlib import Path

    html_text = Path("index.html").read_text(encoding="utf-8")
    assert 'id="basketballGameDetail"' in html_text
    assert 'role="dialog" aria-modal="true"' in html_text
    assert "data-basketball-detail-panel" in html_text
    assert "data-preview-game-id" in html_text
    assert "Podgląd</button>" in html_text
    assert "data-edit-game-id" in html_text
    assert "Notatki do meczu" in html_text
    assert "Nie udało się pobrać szczegółów meczu" in html_text
    assert "data-retry-game-detail" in html_text
    assert "window.openBasketballGameEdit" in html_text

