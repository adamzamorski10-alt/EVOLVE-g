from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.auth.jwt_utils import create_access_token
from app.database import engine
from app.models import UserDB
from main import app

client = TestClient(app)


def _seed_user(*, basketball_profile: dict | None = None, basketball_position: str | None = None):
    suffix = uuid.uuid4().hex[:12]
    user = UserDB(
        user_key=f"test-basketball:{suffix}", email=f"basketball-{suffix}@example.com",
        nickname=f"basketball_{suffix}", name="Basketball Test", hashed_password="x",
        is_active=True, token_version=1, role="free_user", plan="free",
        basketball_position=basketball_position,
    )
    if basketball_profile is not None:
        user.set_dict("basketball_profile_json", basketball_profile)
    with Session(engine) as session:
        session.add(user)
        session.commit()
        session.refresh(user)
        token = create_access_token(user.id, user.email or "", user.role)
    return user.id, {"Authorization": f"Bearer {token}"}


def test_basketball_profile_maps_legacy_and_partial_update_preserves_unknown_data():
    user_id, headers = _seed_user(
        basketball_profile={"position": "SG — Rzucający obrońca", "hand": "Lewa", "verticalJump": 42, "old_custom": "preserve"},
        basketball_position="PG",
    )

    initial = client.get("/app/basketball/profile", headers=headers)
    assert initial.status_code == 200
    profile = initial.json()["basketball_profile"]
    assert profile["primary_position"] == "SG"
    assert profile["dominant_hand"] == "left"
    assert profile["verticalJump"] == 42

    saved = client.put("/app/basketball/profile", headers=headers, json={
        "primary_position": "SF", "team": "Test Basket", "secondary_positions": ["SG"],
    })
    assert saved.status_code == 200, saved.text
    assert saved.json()["basketball_profile"]["primary_position"] == "SF"
    with Session(engine) as session:
        user = session.get(UserDB, user_id)
        persisted = user.get_dict("basketball_profile_json")
        assert persisted["old_custom"] == "preserve"
        assert persisted["verticalJump"] == 42
        assert user.basketball_position == "SF"


def test_basketball_measurement_history_is_append_only_idempotent_and_grouped():
    _, headers = _seed_user()
    first = {
        "date": "2026-02-01", "test_run_id": "test-run-one",
        "measurements": [
            {"measurement_type": "standing_reach", "value": 230, "unit": "cm", "client_id": "test-one-standing"},
            {"measurement_type": "standing_jump_reach", "value": 280, "unit": "cm", "client_id": "test-one-vertical"},
            {"measurement_type": "approach_jump_reach", "value": 290, "unit": "cm", "client_id": "test-one-approach"},
        ],
    }
    saved_first = client.post("/app/basketball/measurements", headers=headers, json=first)
    assert saved_first.status_code == 200, saved_first.text
    replay = client.post("/app/basketball/measurements", headers=headers, json=first)
    assert replay.status_code == 200, replay.text

    second = {
        "date": "2026-03-01", "test_run_id": "test-run-two",
        "measurements": [
            {"measurement_type": "standing_reach", "value": 231, "unit": "cm", "client_id": "test-two-standing"},
            {"measurement_type": "standing_jump_reach", "value": 284, "unit": "cm", "client_id": "test-two-vertical"},
        ],
    }
    saved_second = client.post("/app/basketball/measurements", headers=headers, json=second)
    assert saved_second.status_code == 200, saved_second.text

    history = client.get("/app/basketball/measurements", headers=headers)
    assert history.status_code == 200
    body = history.json()
    assert len(body["measurements"]) == 5
    old_jump = next(row for row in body["measurements"] if row["client_id"] == "test-one-vertical")
    new_jump = next(row for row in body["measurements"] if row["client_id"] == "test-two-vertical")
    assert old_jump["jump_height_cm"] == 50
    assert new_jump["jump_height_cm"] == 53
    assert body["latest"]["standing_reach"]["value"] == 231


def test_basketball_profile_and_measurements_are_user_scoped_and_validated():
    _, headers = _seed_user()
    _, other_headers = _seed_user()
    payload = {
        "date": "2026-02-01", "test_run_id": "private-test-run",
        "measurements": [{"measurement_type": "standing_reach", "value": 220, "unit": "cm", "client_id": "private-measurement"}],
    }
    assert client.post("/app/basketball/measurements", headers=headers, json=payload).status_code == 200
    other_history = client.get("/app/basketball/measurements", headers=other_headers)
    assert other_history.status_code == 200
    assert other_history.json()["measurements"] == []

    invalid = {
        "date": "2026-02-02", "test_run_id": "invalid",
        "measurements": [{"measurement_type": "standing_jump_reach", "value": 451, "unit": "cm", "client_id": "invalid-measurement"}],
    }
    assert client.post("/app/basketball/measurements", headers=headers, json=invalid).status_code == 422

    jump_without_basis = {
        "date": "2026-02-02", "test_run_id": "missing-basis",
        "measurements": [{"measurement_type": "standing_jump_reach", "value": 280, "unit": "cm", "client_id": "missing-basis-jump"}],
    }
    assert client.post("/app/basketball/measurements", headers=headers, json=jump_without_basis).status_code == 422

    inconsistent = {
        "date": "2026-02-02", "test_run_id": "inconsistent",
        "measurements": [
            {"measurement_type": "standing_reach", "value": 230, "unit": "cm", "client_id": "inconsistent-standing"},
            {"measurement_type": "standing_jump_reach", "value": 220, "unit": "cm", "client_id": "inconsistent-jump"},
        ],
    }
    assert client.post("/app/basketball/measurements", headers=headers, json=inconsistent).status_code == 422
