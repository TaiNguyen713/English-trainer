from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app
from .conftest import FakeAI


def client(tmp_path, pw="s3cret"):
    s = Settings(data_dir=tmp_path, openai_api_key="x", app_password=pw)
    return TestClient(create_app(s, FakeAI(s)))


def test_api_requires_login_when_password_set(tmp_path):
    c = client(tmp_path)
    assert c.get("/api/progress").status_code == 401
    assert c.get("/api/progress").json()["detail"]["code"] == "auth_required"
    assert c.get("/api/auth/me").json() == {"auth_required": True, "authenticated": False}
    assert c.get("/").status_code == 200            # the login screen itself must load
    assert c.get("/manifest.webmanifest").status_code == 200


def test_login_flow_and_cookie_flags(tmp_path):
    c = client(tmp_path)
    assert c.post("/api/auth/login", json={"password": "nope"}).status_code == 401
    r = c.post("/api/auth/login", json={"password": "s3cret"}, headers={"x-forwarded-proto": "https"})
    assert r.status_code == 200
    sc = r.headers["set-cookie"].lower()
    assert "httponly" in sc and "samesite=lax" in sc and "secure" in sc   # behind HTTPS the cookie is Secure
    c.cookies.clear()
    assert "secure" not in c.post("/api/auth/login", json={"password": "s3cret"}).headers["set-cookie"].lower()  # plain http (localhost)
    assert c.get("/api/progress").status_code == 200
    assert c.get("/api/auth/me").json()["authenticated"] is True
    c.post("/api/auth/logout")
    c.cookies.clear()
    assert c.get("/api/progress").status_code == 401


def test_forged_cookie_rejected_and_password_change_invalidates(tmp_path):
    c = client(tmp_path)
    c.cookies.set("edt_session", "forged")
    assert c.get("/api/progress").status_code == 401
    c.cookies.clear()
    c.post("/api/auth/login", json={"password": "s3cret"})
    cookie = c.cookies.get("edt_session")
    other = client(tmp_path, pw="different")        # same database, new password
    other.cookies.set("edt_session", cookie)
    assert other.get("/api/progress").status_code == 401


def test_login_rate_limited(tmp_path):
    c = client(tmp_path)
    codes = [c.post("/api/auth/login", json={"password": "x"}).status_code for _ in range(7)]
    assert codes[:5] == [401] * 5 and codes[5:] == [429, 429]
    assert c.post("/api/auth/login", json={"password": "s3cret"}).status_code == 429   # even the right one while locked


def test_no_password_means_open(env):
    client_, *_ = env
    assert client_.get("/api/progress").status_code == 200
    assert client_.get("/api/auth/me").json() == {"auth_required": False, "authenticated": True}


def test_web_mode_refuses_to_start_without_password(tmp_path):
    import pytest
    s = Settings(data_dir=tmp_path, require_auth=True, app_password="")
    with pytest.raises(RuntimeError, match="APP_PASSWORD"):
        create_app(s, FakeAI(s))
    ok = create_app(Settings(data_dir=tmp_path, require_auth=True, app_password="x"), FakeAI(s))
    c = TestClient(ok)
    assert c.get("/healthz").json() == {"ok": True}          # health checks work without logging in
    assert c.get("/api/progress").status_code == 401
