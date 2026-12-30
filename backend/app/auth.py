"""Signed tokens for guests (who owns which chats) and for the dashboard."""
import base64
import hashlib
import hmac
import json
import time

from fastapi import Header, HTTPException

from .config import get_settings
from .db import new_id


def _sign(payload: str) -> str:
    secret = get_settings().session_secret
    if not secret:
        raise HTTPException(503, "SESSION_SECRET is not set on the server.")
    return hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()


def make_token(kind: str, subject: str, seconds: int | None = None) -> str:
    body = {"k": kind, "s": subject, "e": int(time.time()) + seconds if seconds else None}
    payload = base64.urlsafe_b64encode(json.dumps(body).encode()).decode().rstrip("=")
    return f"{payload}.{_sign(payload)}"


def read_token(token: str, kind: str) -> str | None:
    payload, _, signature = token.partition(".")
    if not signature or not hmac.compare_digest(signature.encode(), _sign(payload).encode()):
        return None
    body = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    if body["k"] != kind or (body["e"] and body["e"] < time.time()):
        return None
    return body["s"]


def new_guest() -> str:
    return make_token("guest", new_id())


def _bearer(authorization: str, kind: str) -> str:
    subject = read_token(authorization.removeprefix("Bearer "), kind)
    if subject is None:
        raise HTTPException(401, "Please sign in again.")
    return subject


def current_user(authorization: str = Header("")) -> str:
    return _bearer(authorization, "guest")


def current_admin(authorization: str = Header("")) -> str:
    return _bearer(authorization, "admin")


def check_password(given: str) -> bool:
    expected = get_settings().admin_password
    return bool(expected) and hmac.compare_digest(given.encode(), expected.encode())
