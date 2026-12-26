from dataclasses import replace
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from lcomfine.app import auth, main


@pytest.mark.parametrize("headers", [
    {}, {"Origin": "null"}, {"Origin": "https://other.invalid"},
    {"Origin": "http://testserver", "Sec-Fetch-Site": "cross-site"},
    {"Origin": "http://other.invalid", "X-CSRF-Protection": "1"},
])
def test_reject_untrusted_writes(headers):
    client = TestClient(main.app)
    for path in ("/login", "/logout", "/mat/receipts/month-close"):
        response = client.post(path, headers=headers)
        assert response.status_code == 403 and response.json()["code"] == "csrf"


def test_logout_and_headers():
    client = TestClient(main.app, follow_redirects=False)
    assert client.get("/logout").status_code == 405
    for headers in ({"Origin": "http://testserver"}, {"X-CSRF-Protection": "1"}):
        assert client.post("/logout", headers=headers).status_code == 303
    headers = client.get("/login").headers
    assert "script-src 'self'" in headers["content-security-policy"]
    assert "camera=()" in headers["permissions-policy"]
    assert "strict-transport-security" not in headers


def test_https_production(monkeypatch):
    settings = replace(main.get_settings(), env="prod")
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    app = main.create_app()

    @app.post("/test-session")
    def session(request: Request):
        request.session["test"] = True
        return {}

    client = TestClient(app, base_url="https://mes.test:8441")
    assert client.post("/test-session", headers={"Origin": "http://mes.test:8441"}).status_code == 403
    response = client.post("/test-session", headers={"Origin": "https://mes.test:8441"})
    assert response.status_code == 200
    assert "max-age=" in response.headers["strict-transport-security"]
    cookie = response.headers["set-cookie"].lower()
    assert all(flag in cookie for flag in ("secure", "httponly", "samesite=lax", "max-age=28800"))


@pytest.mark.parametrize("role,idle,total,expired", [
    ("ADM", 14, 20, False), ("ADM", 15, 20, True), ("PR", 29, 40, False),
    ("PR", 30, 40, True), ("PR", 1, 480, True),
])
def test_expiry(monkeypatch, role, idle, total, expired):
    monkeypatch.setattr(auth, "get_settings", lambda: SimpleNamespace(session_idle_minutes=30))
    now = datetime.now()
    seen = (now - timedelta(minutes=idle)).isoformat()
    request = SimpleNamespace(session={"user": {"role_code": role}, "last_seen": seen,
        "login_at": (now - timedelta(minutes=total)).isoformat()},
        headers={"x-requested-with": "progress-refresh"})
    assert auth.session_expired(request) is expired
    auth.touch_session(request)
    assert request.session["last_seen"] == seen
    del request.session["login_at"]
    assert auth.session_expired(request)


def test_dev_representative_rejected_in_production(monkeypatch):
    settings = replace(main.get_settings(), env="prod")
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    monkeypatch.setattr(auth.conn, "q1", lambda *args: {
        "created_by": "dev-representative", "role_code": "SL", "status": "정상",
        "login_id": "admin_sales", "password_hash": auth.hash_password("example"),
    })
    monkeypatch.setattr(auth, "_log", lambda *args: None)
    assert not auth.authenticate("admin_sales", "example").ok
    client = TestClient(main.create_app(), base_url="https://mes.test")
    page = client.get("/login")
    assert page.status_code == 200 and "admin_sales" not in page.text
