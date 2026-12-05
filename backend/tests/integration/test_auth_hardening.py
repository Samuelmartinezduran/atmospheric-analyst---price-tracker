"""Endurecimiento de la autenticación (repaso de diciembre de 2026)."""

from datetime import datetime, timedelta, timezone

import jwt
from sqlalchemy import select

from app.api.routes import auth as auth_routes
from app.core.config import get_settings
from app.db.models import User, UserSession
from tests.integration.test_api import PASSWORD, csrf, sign_up

NEW_PASSWORD = "otra-contraseña-larga-2026"


def test_a_500_does_not_leak_database_details(client, monkeypatch) -> None:
    def broken(*_args, **_kwargs):
        raise RuntimeError('No se pudo registrar la cuenta: (psycopg2.errors.UndefinedTable) relation "users"')

    monkeypatch.setattr(auth_routes, "register_user", broken)
    response = client.post("/api/auth/register", json={"email": "nueva@example.com", "password": PASSWORD})
    assert response.status_code == 500
    assert "psycopg2" not in response.text
    assert "users" not in response.text
    assert response.json()["detail"] == auth_routes.SERVER_ERROR_MESSAGE


def test_wrong_current_password_is_rate_limited_per_account(client) -> None:
    sign_up(client)
    limit = get_settings().auth_recovery_max_attempts
    for _ in range(limit):
        response = client.post(
            "/api/auth/change-password",
            json={"current_password": "no-es-la-buena-1234", "new_password": NEW_PASSWORD},
            headers=csrf(client),
        )
        assert response.status_code == 400
    blocked = client.post(
        "/api/auth/change-password",
        json={"current_password": PASSWORD, "new_password": NEW_PASSWORD},
        headers=csrf(client),
    )
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0


def test_a_successful_change_does_not_count_as_an_attempt(client) -> None:
    sign_up(client)
    for current, new in ((PASSWORD, NEW_PASSWORD), (NEW_PASSWORD, PASSWORD)) * 3:
        response = client.post(
            "/api/auth/change-password",
            json={"current_password": current, "new_password": new},
            headers=csrf(client),
        )
        assert response.status_code == 200, response.text


def test_access_token_without_expiry_is_rejected(client, session_factory) -> None:
    sign_up(client)
    with session_factory() as db:
        user_id = db.scalar(select(User.id))
        session_id = db.scalar(select(UserSession.id))
    forever = jwt.encode(
        {"sub": str(user_id), "sid": str(session_id), "typ": "access", "iat": 0},
        get_settings().auth_jwt_secret,
        algorithm="HS256",
    )
    client.cookies.clear()
    client.cookies.set("access_token", forever)
    assert client.get("/api/auth/me").status_code == 401


def test_expired_sessions_are_not_listed_as_open(client, session_factory) -> None:
    sign_up(client)
    with session_factory() as db:
        user_id = db.scalar(select(User.id))
        stale = UserSession(
            user_id=user_id,
            refresh_token_hash="caducada",
            expires_at=datetime.now(timezone.utc) - timedelta(days=1),
        )
        db.add(stale)
        db.commit()
        stale_id = stale.id
    sessions = client.get("/api/auth/sessions").json()["sessions"]
    assert stale_id not in [s["id"] for s in sessions]
    assert [s["is_current"] for s in sessions] == [True]
