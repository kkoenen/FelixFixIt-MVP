"""FelixFixIt – main application entry point."""
import logging
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

import config as cfg
from config import load_config, load_translations, settings
from database import init_db

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s – %(message)s",
)
logger = logging.getLogger(__name__)

# ── Load configuration ────────────────────────────────────────────────────────
load_config()
load_translations()

# ── Create FastAPI app ────────────────────────────────────────────────────────
app = FastAPI(
    title=settings.app_name,
    description=f"{settings.app_name} – Issue reporting for {settings.museum_name}",
    version="1.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
)

# ── Middleware ────────────────────────────────────────────────────────────────
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    session_cookie="felix_session",
    max_age=60 * 60 * 8,  # 8 hours
    same_site="lax",
    https_only=False,  # Set True in production with HTTPS
)


# ── Exception handlers ────────────────────────────────────────────────────────
from routers.admin import AdminRequired


@app.exception_handler(AdminRequired)
async def admin_required_handler(request: Request, exc: AdminRequired):
    return RedirectResponse("/admin/login", status_code=303)


# ── Static files ──────────────────────────────────────────────────────────────
app.mount("/static", StaticFiles(directory="static"), name="static")


# Uploads served from /data/uploads – directory created on startup
@app.on_event("startup")
async def startup():
    # Ensure all required directories exist
    for d in [settings.uploads_dir, settings.games_dir, settings.issues_dir, settings.exports_dir]:
        d.mkdir(parents=True, exist_ok=True)

    # Init DB tables
    init_db()
    logger.info("Database initialised")

    # Seed admin user if none exists
    _seed_admin()

    # Seed demo games if database is empty
    _seed_demo_games()

    # Mount uploads directory (must be done after directory creation)
    try:
        app.mount("/uploads", StaticFiles(directory=str(settings.uploads_dir)), name="uploads")
    except Exception as e:
        logger.warning("Could not mount uploads dir: %s", e)

    logger.info("%s started — base_url=%s", settings.app_name, settings.base_url)


def _seed_admin():
    """Create the default admin user from config if no admin users exist."""
    from passlib.context import CryptContext

    from database import SessionLocal
    from models.admin_user import AdminUser

    db = SessionLocal()
    try:
        count = db.query(AdminUser).count()
        if count == 0:
            pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
            admin = AdminUser(
                username=settings.admin_username,
                password_hash=pwd_context.hash(settings.admin_password),
                active=True,
            )
            db.add(admin)
            db.commit()
            logger.info("Default admin user created: %s", settings.admin_username)
        else:
            logger.info("Admin users already exist (%d), skipping seed", count)
    except Exception as e:
        logger.error("Failed to seed admin user: %s", e)
    finally:
        db.close()


def _seed_demo_games():
    """Create two demo games on first run if the games table is empty."""
    from database import SessionLocal
    from models.game import Game

    db = SessionLocal()
    try:
        if db.query(Game).count() > 0:
            return
        demo_games = [
            Game(identifier="pac-man", title="Pac-Man", active=True),
            Game(identifier="space-invaders", title="Space Invaders", active=True),
        ]
        for g in demo_games:
            db.add(g)
        db.commit()
        logger.info("Demo games seeded: %s", [g.title for g in demo_games])
    except Exception as e:
        logger.error("Failed to seed demo games: %s", e)
    finally:
        db.close()


# ── Routers ───────────────────────────────────────────────────────────────────
from routers import admin, api, visitor

app.include_router(visitor.router)
app.include_router(admin.router)
app.include_router(api.router)


# ── Health check ──────────────────────────────────────────────────────────────
@app.get("/health")
async def health():
    return {"status": "ok", "app": settings.app_name}


# ── Dev entrypoint ────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
