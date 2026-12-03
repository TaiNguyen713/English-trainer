import os
import re
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.ai import AIService
from backend.app.config import Settings
from backend.app.main import create_app
from .conftest import FakeAI

KEY = "sk-test1234567890abcdefghijWXYZ"


def make(tmp_path, pw=""):
    s = Settings(data_dir=tmp_path, env_file=tmp_path / "local.env", app_password=pw)
    ai = FakeAI(s, up=False)
    return TestClient(create_app(s, ai)), ai, s


def test_without_key_status_points_to_settings(tmp_path):
    s = Settings(data_dir=tmp_path)
    c = TestClient(create_app(s, AIService(s)))
    st = c.get("/api/status").json()["ai"]
    assert st["llm"] is False and "Settings" in st["reason"]
    assert c.get("/api/settings").json()["key_set"] is False


def test_save_key_writes_local_file_and_never_returns_it(tmp_path):
    c, ai, s = make(tmp_path)
    (tmp_path / "local.env").write_text("# my settings\nLLM_MODEL=x\nOPENAI_API_KEY=\n")
    r = c.put("/api/settings/key", json={"key": KEY})
    assert r.status_code == 200 and r.json()["verified"] is True
    assert KEY not in r.text and r.json()["key_hint"] == "sk-…WXYZ"
    env = (tmp_path / "local.env").read_text()
    assert f"OPENAI_API_KEY={KEY}" in env and "LLM_MODEL=x" in env and "# my settings" in env and env.count("OPENAI_API_KEY") == 1
    if os.name != "nt":
        assert oct((tmp_path / "local.env").stat().st_mode & 0o777) == "0o600"
    for path in ("/api/settings", "/api/status"):          # no endpoint ever echoes the key
        assert KEY not in c.get(path).text
    assert c.get("/api/status").json()["ai"]["llm"] is True   # takes effect immediately, no restart


def test_invalid_key_is_rejected_and_not_saved(tmp_path):
    c, ai, s = make(tmp_path)
    ai.verify_result = ("invalid", "OpenAI rejected this key.")
    assert c.put("/api/settings/key", json={"key": KEY}).status_code == 422
    assert not (tmp_path / "local.env").exists() and c.get("/api/settings").json()["key_set"] is False
    assert c.put("/api/settings/key", json={"key": "not-a-key"}).json()["detail"]["code"] == "bad_format"


def test_unverifiable_key_saved_with_warning(tmp_path):
    c, ai, s = make(tmp_path)
    ai.verify_result = ("unverified", "Could not reach OpenAI to check it (ConnectError).")
    r = c.put("/api/settings/key", json={"key": KEY}).json()
    assert r["verified"] is False and "Could not reach" in r["warning"] and c.get("/api/settings").json()["key_set"]


def test_remove_key(tmp_path):
    c, ai, s = make(tmp_path)
    c.put("/api/settings/key", json={"key": KEY})
    assert c.delete("/api/settings/key").json() == {"key_set": False}
    assert "OPENAI_API_KEY" not in (tmp_path / "local.env").read_text()
    assert c.get("/api/status").json()["ai"]["llm"] is False


def test_remote_device_cannot_change_key_without_password(tmp_path):
    c, ai, s = make(tmp_path)
    r = c.put("/api/settings/key", json={"key": KEY}, headers={"x-forwarded-for": "203.0.113.9"})
    assert r.status_code == 403 and not (tmp_path / "local.env").exists()
    assert c.get("/api/settings", headers={"x-forwarded-for": "203.0.113.9"}).status_code == 403


def test_with_password_requires_login_then_allows_remote(tmp_path):
    c, ai, s = make(tmp_path, pw="pw12345")
    assert c.put("/api/settings/key", json={"key": KEY}).status_code == 401
    c.post("/api/auth/login", json={"password": "pw12345"})
    assert c.put("/api/settings/key", json={"key": KEY}, headers={"x-forwarded-for": "203.0.113.9"}).status_code == 200


def test_repository_contains_no_api_key_and_ignores_env_files():
    root = Path(__file__).resolve().parents[1]
    pat = re.compile(r"sk-[A-Za-z0-9_\-]{20,}")
    skip = {".git", "data", "build", "dist", "__pycache__", ".pytest_cache", "node_modules"}
    hits = []
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in skip]
        for f in fn:
            p = Path(dp) / f
            if p.suffix in {".py", ".js", ".md", ".txt", ".yml", ".yaml", ".json", ".html", ".css", ".spec", ".example"} or f == ".env.example":
                if pat.search(p.read_text(errors="ignore")) and p.name != "test_settings.py":
                    hits.append(str(p.relative_to(root)))
    assert hits == []
    ignore = (root / ".gitignore").read_text().split()
    assert ".env" in ignore and "data/" in ignore
