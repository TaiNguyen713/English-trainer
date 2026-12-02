"""Single-user password gate for when the app is reachable from other devices.
Disabled when APP_PASSWORD is empty (fine for localhost). Cookie = HMAC of a random server secret."""
import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse

from .db import connect

COOKIE = "edt_session"
OPEN_PATHS = {"/api/auth/login", "/api/auth/logout", "/api/auth/me"}
MAX_FAILS, WINDOW_S = 5, 60


def install(app, settings):
    enabled = bool(settings.app_password)
    fails: dict[str, deque] = defaultdict(deque)

    def secret() -> bytes:
        with connect(settings.db_path) as c:
            r = c.execute("SELECT value FROM kv WHERE key='session_secret'").fetchone()
            if r:
                return r["value"].encode()
            v = secrets.token_hex(32)
            c.execute("INSERT OR IGNORE INTO kv(key,value) VALUES ('session_secret',?)", (v,))
            return c.execute("SELECT value FROM kv WHERE key='session_secret'").fetchone()["value"].encode()

    def token() -> str:
        # Changing APP_PASSWORD invalidates every existing cookie.
        return hmac.new(secret(), b"session:" + settings.app_password.encode(), hashlib.sha256).hexdigest()

    def authed(req: Request) -> bool:
        return (not enabled) or hmac.compare_digest(req.cookies.get(COOKIE, ""), token())

    @app.middleware("http")
    async def gate(request: Request, call_next):
        p = request.url.path
        if enabled and p.startswith("/api/") and p not in OPEN_PATHS and not authed(request):
            return JSONResponse({"detail": {"code": "auth_required", "message": "Please sign in."}}, status_code=401)
        return await call_next(request)

    def ip(req: Request) -> str:
        return (req.headers.get("x-forwarded-for", "").split(",")[0].strip()) or (req.client.host if req.client else "?")

    @app.get("/api/auth/me")
    def me(request: Request):
        return {"auth_required": enabled, "authenticated": authed(request)}

    @app.post("/api/auth/login")
    async def login(request: Request):
        if not enabled:
            return {"authenticated": True, "auth_required": False}
        who, now = ip(request), time.time()
        q = fails[who]
        while q and now - q[0] > WINDOW_S:
            q.popleft()
        if len(q) >= MAX_FAILS:
            return JSONResponse({"detail": {"code": "rate_limited", "message": "Too many attempts. Wait a minute."}}, status_code=429)
        body = await request.json() if request.headers.get("content-length") not in (None, "0") else {}
        if not hmac.compare_digest(str(body.get("password", "")).encode(), settings.app_password.encode()):
            q.append(now)
            return JSONResponse({"detail": {"code": "bad_password", "message": "Wrong password."}}, status_code=401)
        q.clear()
        resp = JSONResponse({"authenticated": True, "auth_required": True})
        secure = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
        resp.set_cookie(COOKIE, token(), max_age=60 * 60 * 24 * 30, httponly=True, samesite="lax", secure=secure)
        return resp

    @app.post("/api/auth/logout")
    def logout():
        resp = JSONResponse({"authenticated": False})
        resp.delete_cookie(COOKIE)
        return resp
