"""FastAPI entry point for DCS Portal (Corporate Editorial Portal & Team Workspace)."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from core.config import BASE_DIR, get_settings
from core.database import database, initialize_database
from routers import auth, public, workspace

settings = get_settings()

@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize_database()
    yield


app = FastAPI(
    title=settings.APP_TITLE,
    version="3.0.0",
    docs_url="/api/docs" if not settings.is_prod else None,
    redoc_url=None,
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

app.include_router(public.router)
app.include_router(auth.router)
app.include_router(workspace.router)


@app.get("/health")
async def health_check():
    with database() as connection:
        connection.execute("SELECT 1 FROM users LIMIT 1").fetchone()
    return JSONResponse({
        "status": "ok",
        "app": settings.APP_TITLE,
        "gas_configured": settings.has_gas,
        "auth_storage": "sqlite",
    })
