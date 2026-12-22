"""HttpOnly SQLite-backed session cookies and RBAC dependencies."""

from typing import Any, Optional

from fastapi import HTTPException, Request, Response, status
from core.config import get_settings
from services.account_store import create_session, session_user, revoke_session

SESSION_COOKIE_NAME = "dcs_session"
SESSION_MAX_AGE = 28800  # 8 jam sesuai PRD Bagian III Bab 11
def create_session_token(user_data: dict[str, Any]) -> str:
    """Create an opaque session linked to the current SQLite account."""
    return create_session(str(user_data["user_id"]), SESSION_MAX_AGE)


def decode_session_token(token: str) -> Optional[dict[str, Any]]:
    """Resolve the session and the user's current role from SQLite."""
    return session_user(token)


def set_session_cookie(response: Response, token: str) -> None:
    """Attach signed HttpOnly session cookie to HTTP response."""
    settings = get_settings()
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=settings.is_prod,
        path="/",
    )


def clear_session_cookie(response: Response, token: str = "") -> None:
    """Remove active session cookie."""
    revoke_session(token)
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")


def get_current_user(request: Request) -> Optional[dict[str, Any]]:
    """Extract current authenticated user from cookie, or None for public visitors."""
    token = request.cookies.get(SESSION_COOKIE_NAME, "")
    return decode_session_token(token)


def require_user(request: Request) -> dict[str, Any]:
    """Dependency enforcing authenticated access on /workspace/* routes."""
    user = get_current_user(request)
    if not user:
        if request.headers.get("HX-Request"):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Sesi berakhir. Silakan login kembali.",
                headers={"HX-Redirect": "/login"},
            )
        raise HTTPException(
            status_code=status.HTTP_302_FOUND,
            detail="Autentikasi diperlukan",
            headers={"Location": "/login"},
        )
    return user


def require_roles(*allowed_roles: str):
    """Dependency factory enforcing RBAC role authorization."""

    def _checker(request: Request) -> dict[str, Any]:
        user = require_user(request)
        if user.get("role") not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Anda tidak memiliki hak akses untuk tindakan ini.",
            )
        return user

    return _checker
