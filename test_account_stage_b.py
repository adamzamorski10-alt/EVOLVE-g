import hashlib
import os
import uuid
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlmodel import Session, select

from app.auth import routes as auth_routes
from app.auth import create_access_token, hash_password, verify_password
from app.database import engine
from app.models import (
    AdaptivePlanRevisionDB,
    AssessmentDB,
    BasketballBoxScoreDB,
    BasketballDevelopmentPlanDB,
    BasketballGameDB,
    BasketballMeasurementDB,
    DailyLogDB,
    DiagnosticTraceDB,
    DiagnosticTraceEventDB,
    DiagnosticTraceInputSnapshotDB,
    DrillResultDB,
    ExerciseProgressionDB,
    ExerciseResultDB,
    GoalDB,
    NutritionAdaptationDB,
    NutritionEntryDB,
    RefreshTokenDB,
    SportAttemptDB,
    TrainingSessionDB,
    TrainingSetResultDB,
    UserDB,
    UserNumberSequenceDB,
)
from main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def _disable_rate_limits():
    prev_auth = auth_routes.limiter.enabled
    auth_routes.limiter.enabled = False
    yield
    auth_routes.limiter.enabled = prev_auth


def _create_user(email: str, password: str = "SuperSecret123!", name: str = "Test User") -> UserDB:
    with Session(engine) as session:
        user = UserDB(
            user_key=f"native:user:pending-{uuid.uuid4().hex[:8]}",
            email=email.lower().strip(),
            name=name,
            hashed_password=hash_password(password),
            is_active=True,
            age=25,
            height=180.0,
            weight=80.0,
            start_weight=80.0,
            target_weight=80.0,
            gender="mężczyzna",
            goal="performance",
            frequency="3",
            diet="balanced",
            role="free_user",
            plan="free",
        )
        session.add(user)
        session.flush()
        seq = UserNumberSequenceDB(user_id=user.id)
        session.add(seq)
        session.flush()
        user.user_number = seq.id
        user.user_key = f"native:user:{seq.id}"
        session.commit()
        session.refresh(user)
        return user


# ─── B1: Reset Hasła ──────────────────────────────────────────────────────────

def test_b1_password_reset_request_identical_response_prevents_user_enumeration():
    """
    Żądanie resetu hasła zwraca dokładnie taką samą odpowiedź
    zarówno dla istniejącego, jak i nieistniejącego emaila (brak user enumeration).
    Dla istniejącego użytkownika zapisuje hash tokena i datę ważności w bazie.
    """
    existing_email = f"user-{uuid.uuid4().hex[:6]}@example.com"
    user = _create_user(existing_email)

    res_existing = client.post("/auth/password-reset/request", json={"email": existing_email})
    assert res_existing.status_code == 200, f"Expected 200, got {res_existing.status_code}: {res_existing.text}"
    data_existing = res_existing.json()
    assert "status" in data_existing

    res_missing = client.post("/auth/password-reset/request", json={"email": "nonexistent_email_404@example.com"})
    assert res_missing.status_code == 200
    data_missing = res_missing.json()

    assert data_existing["message"] == data_missing["message"], "Komunikaty muszą być identyczne (ochrona przed enumeracją)"

    # Sprawdzamy stan w bazie dla istniejącego usera
    with Session(engine) as session:
        db_user = session.get(UserDB, user.id)
        assert db_user.password_reset_token_hash is not None
        assert db_user.password_reset_expires_at is not None
        assert db_user.password_reset_expires_at > datetime.utcnow()


def test_b1_password_reset_confirm_resets_password_and_invalidates_old_tokens():
    """
    Potwierdzenie resetu hasła nowym hasłem (min 8 znaków):
    1. Zmienia hasło (nowe działa, stare nie).
    2. Podbija token_version i unieważnia stare tokeny.
    3. Usuwa jednorazowy token z bazy (brak ponownego użycia).
    """
    email = f"resetme-{uuid.uuid4().hex[:6]}@example.com"
    old_pw = "OldSecretPassword123!"
    new_pw = "BrandNewPassword2026!"
    user = _create_user(email, password=old_pw)

    old_token = create_access_token(user.id, user.email, user.role, token_version=user.token_version)

    # Ustawiamy jawny token resetu w bazie dla testu
    raw_token = f"test-reset-token-{uuid.uuid4().hex}"
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    with Session(engine) as session:
        db_u = session.get(UserDB, user.id)
        db_u.password_reset_token_hash = token_hash
        db_u.password_reset_expires_at = datetime.utcnow() + timedelta(hours=1)
        session.add(db_u)
        session.commit()

    # Wywołujemy confirm
    res = client.post(
        "/auth/password-reset/confirm",
        json={"token": raw_token, "new_password": new_pw},
    )
    assert res.status_code == 200, f"Expected 200, got {res.status_code}: {res.text}"

    # Stary access token nie działa (token_version wzrosła)
    res_me_old = client.get("/auth/me", headers={"Authorization": f"Bearer {old_token}"})
    assert res_me_old.status_code == 401

    # Logowanie starym hasłem odpada
    res_login_old = client.post("/auth/login", json={"email": email, "password": old_pw})
    assert res_login_old.status_code == 401

    # Logowanie nowym hasłem działa
    res_login_new = client.post("/auth/login", json={"email": email, "password": new_pw})
    assert res_login_new.status_code == 200

    # Ponowne użycie tego samego tokena resetującego musi zostać odrzucone
    res_reuse = client.post(
        "/auth/password-reset/confirm",
        json={"token": raw_token, "new_password": "AnotherPassword999!"},
    )
    assert res_reuse.status_code in {400, 404, 422}


def test_b1_password_reset_confirm_rejects_expired_token():
    """Wygasły token resetu hasła zostaje odrzucony."""
    email = f"expired-{uuid.uuid4().hex[:6]}@example.com"
    user = _create_user(email)
    raw_token = f"expired-token-{uuid.uuid4().hex}"
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    with Session(engine) as session:
        db_u = session.get(UserDB, user.id)
        db_u.password_reset_token_hash = token_hash
        db_u.password_reset_expires_at = datetime.utcnow() - timedelta(minutes=5)
        session.add(db_u)
        session.commit()

    res = client.post(
        "/auth/password-reset/confirm",
        json={"token": raw_token, "new_password": "NewSecretPass123!"},
    )
    assert res.status_code in {400, 422}


def test_b1_password_reset_request_production_caplog_never_contains_token_or_email(monkeypatch, caplog):
    """2.1: W konfiguracji produkcyjnej caplog po żądaniu resetu NIE ZAWIERA
    ani tokenu resetu hasła, ani pełnego adresu e-mail."""
    import logging
    monkeypatch.setenv("ENV", "production")
    monkeypatch.delenv("LOG_RESET_TOKENS", raising=False)

    unique_email = f"prod-reset-{uuid.uuid4().hex[:8]}@example.com"
    user = _create_user(unique_email)

    with caplog.at_level(logging.DEBUG):
        res = client.post("/auth/password-reset/request", json={"email": unique_email})
        assert res.status_code == 200

        with Session(engine) as session:
            db_user = session.get(UserDB, user.id)
            assert db_user.password_reset_token_hash is not None

        captured = caplog.text
        assert unique_email not in captured, "Bezpieczeństwo: pełny adres e-mail trafił do logów!"
        assert "[AUTH_PASSWORD_RESET]" not in captured, "Bezpieczeństwo: znacznik logowania tokena w produkcji!"
        assert "Brak skonfigurowanego dostawcy e-mail" in captured


def test_b1_password_reset_request_dev_logs_token_only_with_explicit_flag(monkeypatch, caplog):
    """2.1: W dev token logowany jest tylko, gdy flaga LOG_RESET_TOKENS=true jest jawna."""
    import logging
    monkeypatch.setenv("ENV", "development")
    monkeypatch.setenv("LOG_RESET_TOKENS", "true")

    dev_email = f"dev-reset-{uuid.uuid4().hex[:8]}@example.com"
    _create_user(dev_email)

    with caplog.at_level(logging.INFO):
        res = client.post("/auth/password-reset/request", json={"email": dev_email})
        assert res.status_code == 200
        assert "[AUTH_PASSWORD_RESET_DEV] Token resetu:" in caplog.text


def test_b1_password_reset_confirm_revokes_all_refresh_tokens_and_increments_version():
    """2.2: Potwierdzenie resetu hasła podbija token_version i unieważnia wszystkie refresh tokeny."""
    email = f"revokeall-{uuid.uuid4().hex[:6]}@example.com"
    user = _create_user(email, password="InitialPassword123!")
    initial_version = user.token_version or 1

    with Session(engine) as session:
        rt1 = RefreshTokenDB(
            user_id=user.id,
            jti=f"jti_token_1_{uuid.uuid4().hex}",
            expires_at=datetime.utcnow() + timedelta(days=30),
            revoked=False
        )
        rt2 = RefreshTokenDB(
            user_id=user.id,
            jti=f"jti_token_2_{uuid.uuid4().hex}",
            expires_at=datetime.utcnow() + timedelta(days=30),
            revoked=False
        )
        session.add(rt1)
        session.add(rt2)
        session.commit()

    raw_token = f"reset-token-{uuid.uuid4().hex}"
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    with Session(engine) as session:
        db_u = session.get(UserDB, user.id)
        db_u.password_reset_token_hash = token_hash
        db_u.password_reset_expires_at = datetime.utcnow() + timedelta(hours=1)
        session.add(db_u)
        session.commit()

    res = client.post(
        "/auth/password-reset/confirm",
        json={"token": raw_token, "new_password": "NewConfirmedPassword123!"},
    )
    assert res.status_code == 200

    with Session(engine) as session:
        db_u = session.get(UserDB, user.id)
        # 1. token_version rośnie
        assert db_u.token_version > initial_version
        # 2. Wszystkie refresh tokeny są unieważnione
        rts = session.exec(select(RefreshTokenDB).where(RefreshTokenDB.user_id == user.id)).all()
        assert len(rts) >= 2
        for rt in rts:
            assert rt.revoked is True
        # 3. Token resetu usunięty z bazy
        assert db_u.password_reset_token_hash is None
        assert db_u.password_reset_expires_at is None

    # 4. Drugie użycie tokenu daje błąd (jednorazowy)
    res_reuse = client.post(
        "/auth/password-reset/confirm",
        json={"token": raw_token, "new_password": "YetAnotherPassword123!"},
    )
    assert res_reuse.status_code == 400



# ─── B3: Usuwanie Konta ───────────────────────────────────────────────────────

def test_b3_delete_account_requires_password_and_cleans_up_all_data():
    """
    DELETE /auth/me wymaga podania aktualnego hasła w payloadzie.
    Po usunięciu:
    1. Użytkownik i wszystkie jego dane (sesje, logi, cele itp.) są usunięte.
    2. Dane innego użytkownika w bazie pozostają nienaruszone.
    3. Logowanie usuniętego użytkownika zwraca 401.
    """
    password = "CorrectDeletePassword123!"
    user1 = _create_user(f"delete1-{uuid.uuid4().hex[:6]}@example.com", password=password)
    user2 = _create_user(f"keep2-{uuid.uuid4().hex[:6]}@example.com", password=password)

    token1 = create_access_token(user1.id, user1.email, user1.role, token_version=user1.token_version)

    # Dodajemy powiązane rekordy dla user1 i user2
    with Session(engine) as session:
        session.add(DailyLogDB(user_id=user1.id, log_date=date(2026, 11, 7), mood=5))
        session.add(DailyLogDB(user_id=user2.id, log_date=date(2026, 11, 7), mood=4))
        session.add(TrainingSessionDB(user_id=user1.id, session_date=date(2026, 11, 7), status="completed", planned_snapshot_json="{}"))
        session.add(TrainingSessionDB(user_id=user2.id, session_date=date(2026, 11, 7), status="completed", planned_snapshot_json="{}"))
        session.add(GoalDB(user_id=user1.id, title="User1 Goal", goal_type="strength", target_value=100.0))
        session.add(GoalDB(user_id=user2.id, title="User2 Goal", goal_type="strength", target_value=120.0))
        session.commit()

    # Błędne hasło -> 401
    res_wrong_pw = client.request(
        "DELETE",
        "/auth/me",
        headers={"Authorization": f"Bearer {token1}"},
        json={"password": "WrongPassword999!"},
    )
    assert res_wrong_pw.status_code == 401

    # Poprawne hasło -> 200
    res_ok = client.request(
        "DELETE",
        "/auth/me",
        headers={"Authorization": f"Bearer {token1}"},
        json={"password": password},
    )
    assert res_ok.status_code == 200, f"Expected 200, got {res_ok.status_code}: {res_ok.text}"

    # Weryfikacja usunięcia danych user1 i nienaruszenia user2
    with Session(engine) as session:
        assert session.get(UserDB, user1.id) is None
        assert session.get(UserDB, user2.id) is not None

        u1_logs = session.exec(select(DailyLogDB).where(DailyLogDB.user_id == user1.id)).all()
        assert len(u1_logs) == 0
        u2_logs = session.exec(select(DailyLogDB).where(DailyLogDB.user_id == user2.id)).all()
        assert len(u2_logs) == 1

        u1_sessions = session.exec(select(TrainingSessionDB).where(TrainingSessionDB.user_id == user1.id)).all()
        assert len(u1_sessions) == 0
        u2_sessions = session.exec(select(TrainingSessionDB).where(TrainingSessionDB.user_id == user2.id)).all()
        assert len(u2_sessions) == 1

    # Logowanie user1 odpada
    res_relogin = client.post("/auth/login", json={"email": user1.email, "password": password})
    assert res_relogin.status_code == 401


def test_b3b_delete_account_with_session_linked_sport_attempt_respects_fk():
    """DELETE /auth/me usuwa SportAttemptDB przed TrainingSessionDB przy wymuszonych FK."""
    password = "CorrectDeletePassword123!"
    user = _create_user(f"delete-sport-{uuid.uuid4().hex[:6]}@example.com", password=password)
    token = create_access_token(user.id, user.email, user.role, token_version=user.token_version)

    with Session(engine) as session:
        ts = TrainingSessionDB(
            user_id=user.id,
            session_date=date(2026, 12, 26),
            status="completed",
            planned_snapshot_json="{}",
        )
        session.add(ts)
        session.flush()
        attempt = SportAttemptDB(
            user_id=user.id,
            session_id=ts.id,
            drill_id="free_throws",
            result_type="shots",
            attempt_date=date(2026, 12, 26),
            source="session",
            category="shooting",
            made=8,
            attempts=10,
            client_id=f"c-{uuid.uuid4().hex[:8]}",
        )
        session.add(attempt)
        session.commit()
        ts_id = ts.id
        attempt_id = attempt.id

    def _enable_sqlite_fk(dbapi_conn, _connection_record):
        if engine.dialect.name == "sqlite":
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

    event.listen(engine, "connect", _enable_sqlite_fk)
    try:
        res = client.request(
            "DELETE",
            "/auth/me",
            headers={"Authorization": f"Bearer {token}"},
            json={"password": password},
        )
        assert res.status_code == 200, f"Expected 200, got {res.status_code}: {res.text}"
    finally:
        event.remove(engine, "connect", _enable_sqlite_fk)

    with Session(engine) as session:
        assert session.get(UserDB, user.id) is None
        assert session.get(TrainingSessionDB, ts_id) is None
        assert session.get(SportAttemptDB, attempt_id) is None


# ─── B4: Eksport Danych ───────────────────────────────────────────────────────

def test_b4_export_user_data_returns_sanitized_json_isolated():
    """
    GET /app/export zwraca pełny eksport danych użytkownika:
    1. Zawiera profil, logi, sesje treningowe, cele.
    2. NIE zawiera hashed_password, token_version, password_reset_token_hash.
    3. Nie zawiera danych innych użytkowników (pełna izolacja).
    """
    user_a = _create_user(f"export_a-{uuid.uuid4().hex[:6]}@example.com", name="User A")
    user_b = _create_user(f"export_b-{uuid.uuid4().hex[:6]}@example.com", name="User B")

    with Session(engine) as session:
        session.add(DailyLogDB(user_id=user_a.id, log_date=date(2026, 11, 7), mood=5))
        session.add(DailyLogDB(user_id=user_b.id, log_date=date(2026, 11, 7), mood=3))
        session.commit()

    token_a = create_access_token(user_a.id, user_a.email, user_a.role, token_version=user_a.token_version)

    res = client.get("/app/export", headers={"Authorization": f"Bearer {token_a}"})
    assert res.status_code == 200, f"Expected 200, got {res.status_code}: {res.text}"
    data = res.json()

    assert "profile" in data
    assert data["profile"]["email"] == user_a.email
    assert "hashed_password" not in data["profile"]
    assert "password_reset_token_hash" not in data["profile"]

    # Sprawdzamy daily_logs
    assert "daily_logs" in data
    for log in data["daily_logs"]:
        assert log["user_id"] == user_a.id
        assert log["user_id"] != user_b.id


# ─── B5: Allowlist tras i JSON 404 dla API ─────────────────────────────────────

def test_b5_nonexistent_api_routes_return_json_404_not_html():
    """
    Ścieżki pod /api/*, /auth/*, /app/* w przypadku braku endpointu
    muszą zwracać kod 404 z JSON-em ({"detail": "..."}), a nie HTML fallback SPA.
    """
    for route in ["/api/nonexistent-endpoint-xyz", "/auth/nonexistent-xyz", "/app/nonexistent-xyz"]:
        res = client.get(route)
        assert res.status_code == 404, f"Route {route} expected 404, got {res.status_code}"
        content_type = res.headers.get("content-type", "")
        assert "application/json" in content_type, f"Route {route} expected JSON, got {content_type}"


def test_b5_protected_routes_require_authentication():
    """Trasy chronione bez nagłówka Authorization zwracają 401 Unauthorized."""
    protected_endpoints = [
        ("GET", "/auth/me"),
        ("POST", "/auth/change-password"),
        ("DELETE", "/auth/me"),
        ("GET", "/app/export"),
        ("GET", "/app/today"),
        ("GET", "/app/goals"),
    ]
    for method, path in protected_endpoints:
        res = client.request(method, path)
        assert res.status_code == 401, f"{method} {path} expected 401 Unauthorized, got {res.status_code}"


# ─── B6: Walidacja Rejestracji i Profilu ───────────────────────────────────────

def test_b6_register_duplicate_email_rejected_and_no_hash_in_response():
    """
    Rejestracja z istniejącym emailem zostaje odrzucona (400 lub 409).
    Odpowiedź rejestracji ani profilu nie zawiera pola hashed_password.
    """
    email = f"dupcheck-{uuid.uuid4().hex[:6]}@example.com"
    payload = {
        "email": email,
        "password": "ValidPassword123!",
        "name": "First User",
    }
    res1 = client.post("/auth/register", json=payload)
    assert res1.status_code in {200, 201}
    assert "hashed_password" not in res1.json()

    # Druga rejestracja z tym samym adresem
    res2 = client.post("/auth/register", json=payload)
    assert res2.status_code in {400, 409}, f"Duplicate registration expected 400/409, got {res2.status_code}"


def test_b7_export_and_delete_account_cover_all_new_modules_with_fk_and_isolation():
    """
    Użytkownik z danymi ze wszystkich nowych modułów (mecze koszykarskie, Box Score,
    pomiary, plany rozwoju, próby sportowe, drille, progresja, rewizje adaptacji,
    adaptacje żywieniowe, diagnostic traces):
    1. GET /app/export zwraca wszystkie moduły użytkownika bez wycieku danych user2.
    2. DELETE /auth/me przy PRAGMA foreign_keys=ON usuwa wszystkie rekordy user1
       (w tym tabele zależne przez trace_id / game_id / session_id) bez osieroconych danych
       i nie narusza danych user2.
    """
    password = "FullModulesPassword123!"
    user1 = _create_user(f"full1-{uuid.uuid4().hex[:6]}@example.com", password=password, name="Full User 1")
    user2 = _create_user(f"full2-{uuid.uuid4().hex[:6]}@example.com", password=password, name="Full User 2")

    with Session(engine) as session:
        ts1 = TrainingSessionDB(
            user_id=user1.id,
            session_date=date(2026, 12, 27),
            status="completed",
            planned_snapshot_json="{}",
        )
        ts2 = TrainingSessionDB(
            user_id=user2.id,
            session_date=date(2026, 12, 27),
            status="completed",
            planned_snapshot_json="{}",
        )
        session.add(ts1)
        session.add(ts2)
        session.flush()

        session.add(TrainingSetResultDB(user_id=user1.id, session_id=ts1.id, exercise_key="bench_press", exercise_name="Bench Press", set_number=1, actual_reps=8, actual_weight_kg=60.0))
        session.add(ExerciseResultDB(user_id=user1.id, source_session_id=ts1.id, source_exercise_key="bench_press", exercise_name="Bench Press", session_date=date(2026, 12, 27), sets=3, reps=8, weight_kg=60.0, rpe=8))
        session.add(ExerciseProgressionDB(user_id=user1.id, exercise_key="bench_press", exercise_name="Bench Press", working_weight_kg=60.0, current_reps=8))
        session.add(AdaptivePlanRevisionDB(user_id=user1.id, version=1, previous_plan_json="{}", applied_plan_json="{}"))
        session.add(NutritionEntryDB(user_id=user1.id, name="Oatmeal", calories_kcal=450.0, protein_g=25.0))
        session.add(NutritionAdaptationDB(user_id=user1.id, evidence_days=7, training_sessions=3, base_calories_kcal=2200, proposed_calories_kcal=2300, base_protein_g=140.0, proposed_protein_g=150.0, direction="up", reason="Keep protein high"))
        session.add(AssessmentDB(user_id=user1.id, assessment_version=1, training_level="beginner"))
        session.add(DrillResultDB(user_id=user1.id, drill_name="Free Throws", drill_category="shooting", session_date=date(2026, 12, 27), success_count=8, total_attempts=10, rpe=6))
        session.add(
            SportAttemptDB(
                user_id=user1.id,
                session_id=ts1.id,
                drill_id="free_throws",
                result_type="shots",
                attempt_date=date(2026, 12, 27),
                source="session",
                category="shooting",
                made=9,
                attempts=10,
                client_id=f"sa-{uuid.uuid4().hex[:8]}",
            )
        )
        session.add(
            BasketballMeasurementDB(
                user_id=user1.id,
                test_run_id=f"run-{uuid.uuid4().hex[:8]}",
                measurement_type="standing_reach",
                value=235.0,
                measured_on=date(2026, 12, 27),
                client_id=f"bm-{uuid.uuid4().hex[:8]}",
            )
        )
        game1 = BasketballGameDB(
            user_id=user1.id,
            opponent="KS Rywal",
            game_date=datetime(2026, 12, 27, 18, 0),
            status="played",
            own_score=72,
            opponent_score=65,
            client_id=f"bg1-{uuid.uuid4().hex[:8]}",
        )
        game2 = BasketballGameDB(
            user_id=user2.id,
            opponent="Inny Rywal",
            game_date=datetime(2026, 12, 27, 18, 0),
            status="played",
            own_score=50,
            opponent_score=55,
            client_id=f"bg2-{uuid.uuid4().hex[:8]}",
        )
        session.add(game1)
        session.add(game2)
        session.flush()

        session.add(
            BasketballBoxScoreDB(
                user_id=user1.id,
                game_id=game1.id,
                team_side="own",
                row_index=0,
                player_name="Full User 1",
                is_user=True,
                points=18,
                two_pm=5,
                two_pa=9,
                three_pm=2,
                three_pa=5,
                ftm=2,
                fta=2,
                def_rebounds=4,
                off_rebounds=1,
                rebounds=5,
                assists=4,
                blocks=1,
                steals=2,
                turnovers=2,
                fouls=2,
            )
        )
        session.add(
            BasketballBoxScoreDB(
                user_id=user2.id,
                game_id=game2.id,
                team_side="own",
                row_index=0,
                player_name="Full User 2",
                is_user=True,
                points=10,
                two_pm=4,
                two_pa=8,
                three_pm=0,
                three_pa=2,
                ftm=2,
                fta=2,
                def_rebounds=2,
                off_rebounds=0,
                rebounds=2,
                assists=1,
                blocks=0,
                steals=1,
                turnovers=1,
                fouls=3,
            )
        )
        session.add(
            BasketballDevelopmentPlanDB(
                user_id=user1.id,
                status="active",
                primary_goal="Poprawa rzutu za 3",
                plan_json='{"weeks": []}',
            )
        )
        trace1 = DiagnosticTraceDB(
            user_id=user1.id,
            run_id=f"trace-run-{uuid.uuid4().hex[:8]}",
            trace_type="generation",
            trace_json='{"ok": true}',
        )
        session.add(trace1)
        session.flush()
        trace1_id = trace1.id
        session.add(DiagnosticTraceEventDB(trace_id=trace1_id, stage="select", event_json='{"step": 1}'))
        session.add(DiagnosticTraceInputSnapshotDB(trace_id=trace1_id, snapshot_json='{"profile": {}}'))
        session.commit()

    token1 = create_access_token(user1.id, user1.email, user1.role, token_version=user1.token_version)
    export_res = client.get("/app/export", headers={"Authorization": f"Bearer {token1}"})
    assert export_res.status_code == 200, export_res.text
    exported = export_res.json()

    expected_non_empty_keys = [
        "training_sessions",
        "training_set_results",
        "exercise_results",
        "exercise_progressions",
        "adaptive_plan_revisions",
        "nutrition_entries",
        "nutrition_adaptations",
        "assessments",
        "drill_results",
        "sport_attempts",
        "basketball_measurements",
        "basketball_games",
        "basketball_box_scores",
        "basketball_development_plans",
    ]
    for key in expected_non_empty_keys:
        assert key in exported, f"Brak klucza {key} w eksporcie"
        assert len(exported[key]) >= 1, f"Oczekiwano danych dla {key}"
        for row in exported[key]:
            assert row["user_id"] == user1.id

    def _enable_sqlite_fk(dbapi_conn, _connection_record):
        if engine.dialect.name == "sqlite":
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

    event.listen(engine, "connect", _enable_sqlite_fk)
    try:
        del_res = client.request(
            "DELETE",
            "/auth/me",
            headers={"Authorization": f"Bearer {token1}"},
            json={"password": password},
        )
        assert del_res.status_code == 200, f"Expected 200, got {del_res.status_code}: {del_res.text}"
    finally:
        event.remove(engine, "connect", _enable_sqlite_fk)

    with Session(engine) as session:
        assert session.get(UserDB, user1.id) is None
        assert session.get(UserDB, user2.id) is not None
        for model in (
            TrainingSessionDB,
            TrainingSetResultDB,
            ExerciseResultDB,
            ExerciseProgressionDB,
            AdaptivePlanRevisionDB,
            NutritionEntryDB,
            NutritionAdaptationDB,
            AssessmentDB,
            DrillResultDB,
            SportAttemptDB,
            BasketballMeasurementDB,
            BasketballGameDB,
            BasketballBoxScoreDB,
            BasketballDevelopmentPlanDB,
            DiagnosticTraceDB,
        ):
            assert session.exec(select(model).where(model.user_id == user1.id)).all() == []
        assert session.exec(select(DiagnosticTraceEventDB).where(DiagnosticTraceEventDB.trace_id == trace1_id)).all() == []
        assert session.exec(select(DiagnosticTraceInputSnapshotDB).where(DiagnosticTraceInputSnapshotDB.trace_id == trace1_id)).all() == []
        assert len(session.exec(select(BasketballGameDB).where(BasketballGameDB.user_id == user2.id)).all()) == 1
        assert len(session.exec(select(BasketballBoxScoreDB).where(BasketballBoxScoreDB.user_id == user2.id)).all()) == 1
