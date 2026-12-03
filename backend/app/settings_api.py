"""Settings: store the OpenAI key locally. The key is written only to the local .env file
(git-ignored; %LOCALAPPDATA% for the .exe), is never returned by any endpoint, and never logged."""
import os
import re
from pathlib import Path
from typing import Optional

from fastapi import Request
from pydantic import BaseModel

LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}
KEY_RE = re.compile(r"^sk-[A-Za-z0-9_\-]{20,}$")


class KeyIn(BaseModel):
    key: str


def write_env_value(path: Path, name: str, value: Optional[str]) -> None:
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    out, found = [], False
    for ln in lines:
        if ln.strip().startswith(name + "="):
            found = True
            if value is not None:
                out.append(f"{name}={value}")
            continue
        out.append(ln)
    if not found and value is not None:
        out.append(f"{name}={value}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def hint(key: str) -> str:
    return f"{key[:3]}…{key[-4:]}" if len(key) > 10 else "set"


def register(app, settings, ai, err):
    def guard(req: Request):
        # With a password the auth middleware has already authenticated the caller.
        # Without one, only this computer may change the key.
        remote = bool(req.headers.get("x-forwarded-for")) or (req.client and req.client.host not in LOCAL_HOSTS)
        if not settings.app_password and remote:
            raise err(403, "local_only", "Set APP_PASSWORD to change settings from another device.")

    @app.get("/api/settings")
    def get_settings(request: Request):
        guard(request)
        k = settings.openai_api_key
        return {"key_set": bool(k), "key_hint": hint(k) if k else None, "env_file": str(settings.env_path),
                "storage": "This computer only (git-ignored). The key is never shown again after saving."}

    @app.put("/api/settings/key")
    def put_key(body: KeyIn, request: Request):
        guard(request)
        key = body.key.strip()
        if not KEY_RE.match(key):
            raise err(422, "bad_format", "That does not look like an OpenAI key (it starts with sk-).")
        state, detail = ai.verify_key(key)
        if state == "invalid":
            raise err(422, "invalid_key", detail)
        write_env_value(settings.env_path, "OPENAI_API_KEY", key)
        ai.set_key(key)
        return {"key_set": True, "key_hint": hint(key), "verified": state == "valid",
                "warning": detail or None, "env_file": str(settings.env_path)}

    @app.delete("/api/settings/key")
    def delete_key(request: Request):
        guard(request)
        write_env_value(settings.env_path, "OPENAI_API_KEY", None)
        ai.set_key("")
        return {"key_set": False}
