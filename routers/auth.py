"""Authentication routes (/login, /logout) for Layer 3 Team Workspace."""

from fastapi import APIRouter, Form, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from core.config import BASE_DIR
from core.security import SESSION_COOKIE_NAME, clear_session_cookie, get_current_user, set_session_cookie
from services.workspace_service import authenticate_user

router = APIRouter()
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


def _login_context(
    request: Request,
    *,
    error: str = "",
    username: str = "",
    next_url: str = "/workspace",
) -> dict:
    return {
        "active_nav": "workspace",
        "is_public_portal": False,
        "current_user": None,
        "error": error,
        "username": username,
        "next_url": next_url if next_url.startswith("/workspace") else "/workspace",
    }


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request, next: str = Query(default="/workspace")):
    """Render Team Workspace login gate (registered accounts only, no self sign-up)."""
    user = get_current_user(request)
    if user:
        return RedirectResponse(url="/workspace", status_code=302)
    return templates.TemplateResponse(
        request=request,
        name="auth/login.html",
        context=_login_context(request, next_url=next),
    )


@router.post("/login", response_class=HTMLResponse)
async def login_submit(
    request: Request,
    username: str = Form(default=""),
    password: str = Form(default=""),
    next_url: str = Form(default="/workspace"),
):
    """Verify team credentials and issue a SQLite-backed HttpOnly session cookie."""
    user = await authenticate_user(username, password)
    if not user:
        return templates.TemplateResponse(
            request=request,
            name="auth/login.html",
            status_code=401,
            context=_login_context(
                request,
                error="Username atau password salah, atau akun sedang nonaktif.",
                username=username.strip(),
                next_url=next_url,
            ),
        )

    target = next_url if next_url.startswith("/workspace") else "/workspace"
    token = user["session_token"]
    response = RedirectResponse(url=target, status_code=303)
    set_session_cookie(response, token)
    return response


@router.post("/logout")
async def logout(request: Request):
    """Clear session cookie and return visitor to Public Portal."""
    response = RedirectResponse(url="/", status_code=303)
    clear_session_cookie(response, request.cookies.get(SESSION_COOKIE_NAME, ""))
    return response
