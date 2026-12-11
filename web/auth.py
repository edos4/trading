"""Session login for the web UI.

Requires WEB_UI_PASSWORD in .env. Passwords compared with secrets.compare_digest.
Session cookie is HttpOnly + SameSite=Lax, and Secure when WEB_UI_HTTPS=true or
the request arrived over TLS (e.g. via the Cloudflare Tunnel edge).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from typing import Optional
from urllib.parse import urlencode

from fastapi import HTTPException, Request, status
from fastapi.responses import RedirectResponse
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from config import settings

SESSION_COOKIE = "tb_session"
SESSION_MAX_AGE = max(3600, int(settings.web_ui_session_hours) * 3600)


def _secret_key() -> str:
    raw = (settings.web_ui_secret_key or "").strip()
    if raw:
        return raw
    # Deterministic fallback so restarts don't invalidate every session when
    # the operator only set a password. Prefer an explicit WEB_UI_SECRET_KEY.
    material = f"tb-web|{settings.web_ui_username}|{settings.web_ui_password}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def require_password_configured() -> None:
    if not (settings.web_ui_password or "").strip():
        raise RuntimeError(
            "WEB_UI_PASSWORD is empty. Set a strong password in .env before "
            "starting the web UI (refusing to bind an unauthenticated dashboard)."
        )


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(_secret_key(), salt="tb-web-session-v1")


def create_session_token(username: str) -> str:
    return _serializer().dumps({"u": username})


def read_session_token(token: str) -> Optional[str]:
    try:
        data = _serializer().loads(token, max_age=SESSION_MAX_AGE)
    except (BadSignature, SignatureExpired):
        return None
    if not isinstance(data, dict):
        return None
    username = data.get("u")
    return username if isinstance(username, str) and username else None


def _digest_eq(left: str, right: str) -> bool:
    lb, rb = left.encode("utf-8"), right.encode("utf-8")
    if len(lb) != len(rb):
        hmac.compare_digest(lb, lb)
        return False
    return hmac.compare_digest(lb, rb)


def _configured_users() -> list[tuple[str, str]]:
    primary = ((settings.web_ui_username or "").strip(), settings.web_ui_password or "")
    users = [primary]
    raw = getattr(settings, "web_ui_users", "") or ""
    if isinstance(raw, str):  # tolerate mocked settings that are not real strings
        for entry in raw.split(","):
            name, sep, secret = entry.strip().partition(":")
            if sep and name.strip():
                users.append((name.strip(), secret))
    return users


def verify_credentials(username: str, password: str) -> bool:
    ok = False
    for name, secret in _configured_users():
        match = _digest_eq(username, name) and _digest_eq(password, secret)
        ok = match or ok  # compare every candidate; no early return
    return ok


def verify_history_credentials(username: str, password: str) -> bool:
    """History API Basic: WEB_UI_USERNAME / WEB_UI_USERNAME (e.g. admin:admin)."""
    expected = (settings.web_ui_username or "").strip()
    if not expected:
        return False
    return _digest_eq(username, expected) and _digest_eq(password, expected)


def request_is_https(request: Request) -> bool:
    """True when the request arrived over TLS, directly or via a TLS proxy.

    Cloudflare Tunnel terminates TLS at the edge and forwards plain HTTP to
    localhost with ``X-Forwarded-Proto: https`` (uvicorn trusts proxy headers
    from loopback), so the public session cookie still gets the Secure flag.
    """
    if settings.web_ui_https:
        return True
    proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip()
    return request.url.scheme == "https" or proto == "https"


def set_session_cookie(
    response: RedirectResponse, username: str, *, secure: Optional[bool] = None
) -> None:
    response.set_cookie(
        key=SESSION_COOKIE,
        value=create_session_token(username),
        max_age=SESSION_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=bool(settings.web_ui_https) if secure is None else secure,
        path="/",
    )


def clear_session_cookie(response: RedirectResponse) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")


def current_username(request: Request) -> Optional[str]:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    return read_session_token(token)


def _parse_basic_auth(request: Request) -> Optional[tuple[str, str]]:
    header = request.headers.get("authorization") or ""
    if not header.lower().startswith("basic "):
        return None
    try:
        decoded = base64.b64decode(header.split(" ", 1)[1].strip()).decode("utf-8")
    except Exception:
        return None
    if ":" not in decoded:
        return None
    username, password = decoded.split(":", 1)
    return username, password


def username_from_basic_auth(request: Request) -> Optional[str]:
    """HTTP Basic using WEB_UI_USERNAME / WEB_UI_PASSWORD (dashboard APIs)."""
    parsed = _parse_basic_auth(request)
    if parsed is None:
        return None
    username, password = parsed
    if verify_credentials(username, password):
        return username
    return None


def username_from_history_basic(request: Request) -> Optional[str]:
    """HTTP Basic for /api/history: WEB_UI_USERNAME as both user and password."""
    parsed = _parse_basic_auth(request)
    if parsed is None:
        return None
    username, password = parsed
    if verify_history_credentials(username, password):
        return username
    return None


def _unauthorized() -> None:
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": 'Basic realm="stocks-history"'},
    )


async def require_login(request: Request) -> str:
    username = current_username(request) or username_from_basic_auth(request)
    if username:
        return username
    # HTML navigations → redirect to login; API/XHR → 401 JSON.
    accept = request.headers.get("accept", "")
    is_html = "text/html" in accept and "application/json" not in accept
    if is_html and request.method in ("GET", "HEAD"):
        next_url = request.url.path
        if request.url.query:
            next_url += "?" + request.url.query
        raise HTTPException(
            status_code=status.HTTP_303_SEE_OTHER,
            headers={"Location": "/login?" + urlencode({"next": next_url})},
        )
    _unauthorized()


async def require_history(request: Request) -> str:
    """Session cookie or Basic WEB_UI_USERNAME:WEB_UI_USERNAME."""
    username = current_username(request) or username_from_history_basic(request)
    if username:
        return username
    _unauthorized()
