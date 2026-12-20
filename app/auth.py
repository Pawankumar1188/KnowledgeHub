"""Password hashing, JWT validation, and reusable authorization dependencies."""
import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone

import jwt
from dotenv import load_dotenv
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from pwdlib import PasswordHash

from app.auth_db import get_user_by_id, get_user_by_username, init_auth_db
from app.paths import PROJECT_DIR


load_dotenv(PROJECT_DIR / ".env", override=False)
logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["authentication"])
password_hasher = PasswordHash.recommended()
bearer_scheme = HTTPBearer(auto_error=False)
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{3,64}$")


class LoginRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=1, max_length=1024)


class AuthConfigurationError(RuntimeError):
    """Raised when mandatory JWT configuration is absent or invalid."""


def get_jwt_settings():
    secret = os.getenv("JWT_SECRET_KEY", "")
    if len(secret.encode("utf-8")) < 32 or len(set(secret)) < 12 or secret.strip().lower() in {
        "change-me", "replace-me", "your-secret-key", "secret", "changeme"
    }:
        raise AuthConfigurationError(
            "JWT_SECRET_KEY must be set to a strong random value of at least 32 bytes."
        )
    raw_expiration = os.getenv("JWT_EXPIRE_MINUTES", "60")
    try:
        expiration = int(raw_expiration)
    except ValueError as error:
        raise AuthConfigurationError("JWT_EXPIRE_MINUTES must be a positive integer.") from error
    if expiration < 1:
        raise AuthConfigurationError("JWT_EXPIRE_MINUTES must be a positive integer.")
    return secret, expiration


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return password_hasher.verify(password, password_hash)
    except Exception:
        return False


def create_access_token(user: dict, expires_minutes: int | None = None) -> str:
    secret, configured_expiration = get_jwt_settings()
    now = datetime.now(timezone.utc)
    expiration = expires_minutes if expires_minutes is not None else configured_expiration
    claims = {
        "sub": str(user["id"]),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=expiration)).timestamp()),
    }
    return jwt.encode(claims, secret, algorithm="HS256")


def _auth_event(request: Request, event: str, status_code: int):
    logger.info("auth_event %s", json.dumps({
        "request_id": getattr(request.state, "request_id", None),
        "event": event,
        "response_status": status_code,
    }, separators=(",", ":")))


def _unauthorized(request: Request, event="unauthorized_request"):
    request.state.error_category = event
    _auth_event(request, event, 401)
    return HTTPException(status_code=401, detail="Authentication required or token is invalid.",
                         headers={"WWW-Authenticate": "Bearer"})


@router.post("/login")
def login(payload: LoginRequest, request: Request):
    if not USERNAME_PATTERN.fullmatch(payload.username):
        request.state.error_category = "authentication_failed"
        _auth_event(request, "login_failed", 401)
        raise HTTPException(status_code=401, detail="Invalid username or password.")
    try:
        get_jwt_settings()
        init_auth_db()
        user = get_user_by_username(payload.username)
        valid = bool(user and user["is_active"] and verify_password(payload.password, user["password_hash"]))
        if not valid:
            request.state.error_category = "authentication_failed"
            _auth_event(request, "login_failed", 401)
            raise HTTPException(status_code=401, detail="Invalid username or password.",
                                headers={"WWW-Authenticate": "Bearer"})
        _, expires_minutes = get_jwt_settings()
        token = create_access_token(user, expires_minutes=expires_minutes)
    except AuthConfigurationError:
        request.state.error_category = "authentication_configuration_error"
        raise HTTPException(status_code=503, detail="Authentication is not configured correctly.")
    except HTTPException:
        raise
    except Exception:
        request.state.error_category = "authentication_database_unavailable"
        logger.warning("auth_event %s", json.dumps({
            "request_id": getattr(request.state, "request_id", None),
            "event": "authentication_service_unavailable", "response_status": 503,
        }, separators=(",", ":")))
        raise HTTPException(status_code=503, detail="Authentication service is temporarily unavailable.")
    request.state.prompt_version = None
    _auth_event(request, "login_succeeded", 200)
    return {"access_token": token, "token_type": "bearer", "expires_in": expires_minutes * 60,
            "username": user["username"], "role": user["role"]}


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
):
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized(request)
    try:
        secret, _ = get_jwt_settings()
    except AuthConfigurationError:
        request.state.error_category = "authentication_configuration_error"
        raise HTTPException(status_code=503, detail="Authentication is not configured correctly.")
    try:
        claims = jwt.decode(
            credentials.credentials,
            secret,
            algorithms=["HS256"],
            options={"require": ["sub", "iat", "exp"]},
        )
        user_id = int(claims["sub"])
        if user_id < 1:
            raise ValueError("Invalid subject")
    except jwt.ExpiredSignatureError:
        raise _unauthorized(request, "expired_token")
    except (jwt.InvalidTokenError, KeyError, TypeError, ValueError):
        raise _unauthorized(request, "invalid_token")
    try:
        user = get_user_by_id(user_id)
    except Exception:
        request.state.error_category = "authentication_database_unavailable"
        logger.warning("auth_event %s", json.dumps({
            "request_id": getattr(request.state, "request_id", None),
            "event": "authentication_database_unavailable", "response_status": 503,
        }, separators=(",", ":")))
        raise HTTPException(status_code=503, detail="Authentication service is temporarily unavailable.")
    if not user or not user["is_active"]:
        raise _unauthorized(request, "inactive_or_missing_user")
    return user


@router.get("/me")
def who_am_i(user: dict = Depends(get_current_user)):
    return {"id": user["id"], "username": user["username"], "role": user["role"],
            "is_active": bool(user["is_active"])}


def require_admin(request: Request, user: dict = Depends(get_current_user)):
    if user["role"] != "admin":
        request.state.error_category = "permission_denied"
        _auth_event(request, "permission_denied", 403)
        raise HTTPException(status_code=403, detail="Administrator permission is required.")
    return user
