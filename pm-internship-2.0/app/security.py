import hmac
import secrets

from pwdlib import PasswordHash
from starlette.requests import Request

password_hasher = PasswordHash.recommended()


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, stored_hash: str) -> bool:
    return password_hasher.verify(password, stored_hash)


def get_csrf_token(request: Request) -> str:
    token = request.session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf_token"] = token
    return token


def verify_csrf_token(request: Request, submitted_token: str) -> bool:
    expected_token = request.session.get("csrf_token")
    return bool(
        expected_token
        and submitted_token
        and hmac.compare_digest(expected_token, submitted_token)
    )