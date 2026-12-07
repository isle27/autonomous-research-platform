"""Opt-in lifecycle test using disposable credentials in the configured Neon database."""
import hashlib
import hmac
import os
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update

from axiom.api import COOKIE, SESSION_LIFETIME, create_app
from axiom.config import settings
from axiom.db import engine, sessions, users


@pytest.mark.skipif(not os.getenv("AXIOM_NEON_INTEGRATION"), reason="Requires migrated Neon")
def test_browser_session_cookie_lifecycle(monkeypatch):
    origin = "https://research.example.org"
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("FRONTEND_ORIGIN", "https://example.vercel.app")
    monkeypatch.setenv("CUSTOM_FRONTEND_ORIGIN", origin)
    settings.cache_clear()
    email = f"{uuid4().hex}@example.org"
    credentials = {"email": email, "password": uuid4().hex}
    legacy_token = uuid4().hex
    headers = {"Origin": origin}

    try:
        app = create_app()
        with TestClient(app, base_url=origin) as browser, TestClient(app, base_url=origin) as fresh:
            for path in ("/me", "/projects"):
                assert fresh.get(path).status_code == 401

            signed_in = browser.post("/auth/register", json=credentials, headers=headers)
            assert signed_in.status_code == 201
            user_id = signed_in.json()["id"]
            cookie = SimpleCookie(signed_in.headers["set-cookie"])[COOKIE]
            assert cookie["secure"] and cookie["httponly"] and cookie["samesite"] == "lax"
            assert not cookie["expires"] and not cookie["max-age"]
            assert browser.get("/me").json()["id"] == user_id
            assert browser.get("/projects").status_code == 200
            assert fresh.get("/me").status_code == 401
            restored = {"Cookie": f"{COOKIE}={cookie.value}"}
            assert fresh.get("/me", headers=restored).json()["id"] == user_id

            key = settings().app_secret_key.get_secret_value().encode()
            legacy_digest = hmac.new(key, legacy_token.encode(), hashlib.sha256).hexdigest()
            with engine().begin() as conn:
                expires = conn.scalar(select(sessions.c.expires).where(sessions.c.user_id == user_id))
                assert timedelta(hours=11, minutes=59) < expires - datetime.now(timezone.utc) <= SESSION_LIFETIME
                conn.execute(sessions.insert().values(digest=legacy_digest, user_id=user_id,
                                                      expires=datetime.now(timezone.utc) + timedelta(days=7)))
            assert fresh.get("/me", headers={"Cookie": f"{COOKIE}={legacy_token}"}).status_code == 401

            logout = browser.post("/auth/logout", headers=headers)
            assert logout.status_code == 200
            assert SimpleCookie(logout.headers["set-cookie"])[COOKIE]["max-age"] == "0"
            assert fresh.get("/me", headers=restored).status_code == 401

            assert browser.post("/auth/login", json=credentials, headers=headers).status_code == 200
            with engine().begin() as conn:
                conn.execute(update(sessions).where(sessions.c.user_id == user_id)
                             .values(expires=datetime.now(timezone.utc) - timedelta(seconds=1)))
            assert browser.get("/me").status_code == 401
            assert browser.get("/projects").status_code == 401
    finally:
        try:
            with engine().begin() as conn:
                conn.execute(delete(users).where(users.c.email == email))
        finally:
            settings.cache_clear()
