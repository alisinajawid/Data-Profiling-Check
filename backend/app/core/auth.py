"""Checks Supabase access tokens (A1).

The browser signs in with Supabase (Google or an email link) and sends its access
token as `Authorization: Bearer <token>`. The backend never sees a password: it only
checks that the token was signed by the project, is meant for this API
("authenticated" audience), has not expired, and names a user (`sub`).
"""

from __future__ import annotations

import logging
import ssl
import uuid
from dataclasses import dataclass

import certifi
import jwt

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode

logger = logging.getLogger("app.auth")

_jwks_clients: dict[str, jwt.PyJWKClient] = {}


@dataclass(frozen=True)
class CurrentUser:
    id: uuid.UUID
    email: str | None = None


def _jwks_client(supabase_url: str) -> jwt.PyJWKClient:
    url = supabase_url.rstrip("/") + "/auth/v1/.well-known/jwks.json"
    if url not in _jwks_clients:  # keys are cached, not fetched on every request
        _jwks_clients[url] = jwt.PyJWKClient(
            url,
            cache_keys=True,
            lifespan=3600,
            timeout=10,
            # certifi's certificate list: Python from python.org on macOS does not use the
            # system's certificates, so HTTPS downloads would fail certificate checks.
            ssl_context=ssl.create_default_context(cafile=certifi.where()),
        )
    return _jwks_clients[url]


def _unauthorized(message: str = "Please sign in again.") -> AppError:
    return AppError(ErrorCode.NOT_AUTHENTICATED, message)


def verify_token(token: str, settings: Settings) -> CurrentUser:
    options = {"require": ["exp", "sub"]}
    try:
        if settings.supabase_jwt_secret is not None:
            claims = jwt.decode(
                token,
                settings.supabase_jwt_secret.get_secret_value(),
                algorithms=["HS256"],
                audience="authenticated",
                options=options,
            )
        else:
            try:
                key = _jwks_client(settings.supabase_url).get_signing_key_from_jwt(token)
            except jwt.PyJWKClientConnectionError as exc:
                logger.error("Could not fetch Supabase signing keys from %s: %s", settings.supabase_url, exc)
                raise AppError(
                    ErrorCode.AUTH_UNAVAILABLE, "Sign-in cannot be checked right now. Try again shortly."
                ) from exc
            claims = jwt.decode(
                token,
                key.key,
                algorithms=["RS256", "ES256"],
                audience="authenticated",
                issuer=settings.supabase_url.rstrip("/") + "/auth/v1",
                options=options,
            )
    except jwt.ExpiredSignatureError as exc:
        raise _unauthorized("Your session has expired. Please sign in again.") from exc
    except (jwt.InvalidTokenError, jwt.PyJWKClientError) as exc:
        raise _unauthorized() from exc
    try:
        user_id = uuid.UUID(str(claims["sub"]))
    except ValueError as exc:
        raise _unauthorized() from exc
    return CurrentUser(id=user_id, email=claims.get("email"))


def user_from_header(authorization: str | None, settings: Settings) -> CurrentUser:
    if settings.auth_mode == "dev":
        return CurrentUser(id=settings.dev_user_id, email="dev@localhost")
    if not authorization or not authorization.lower().startswith("bearer "):
        raise _unauthorized("Please sign in to continue.")
    return verify_token(authorization[7:].strip(), settings)
