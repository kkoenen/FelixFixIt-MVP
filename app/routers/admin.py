"""Admin HTML routes (protected)."""
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from config import get_translator, settings
from database import get_db
from models.admin_user import AdminUser
from services import export_service, game_service, issue_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/admin")
templates = Jinja2Templates(directory="templates")
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


# ── Auth helpers ──────────────────────────────────────────────────────────────

class AdminRequired(Exception):
    pass


def get_admin(request: Request, db: Session = Depends(get_db)) -> AdminUser | None:
    admin_id = request.session.get("admin_id")
    if not admin_id:
        return None
    return db.query(AdminUser).filter(AdminUser.id == admin_id, AdminUser.active == True).first()


def require_admin(request: Request, db: Session = Depends(get_db)) -> AdminUser:
    admin = get_admin(request, db)
    if not admin:
        raise AdminRequired()
    return admin


def _lang(request: Request) -> str:
    return request.cookies.get("lang", settings.default_language)


def _ctx(request: Request, lang: str, **kwargs):
    t = get_translator(lang)
    return {
        "request": request,
        "t": t,
        "lang": lang,
        "config": settings.as_template_context(),
        "is_admin": True,
        **kwargs,
    }


# ── Login / logout ────────────────────────────────────────────────────────────

@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    if request.session.get("admin_id"):
        return RedirectResponse("/admin", status_code=303)
    lang = _lang(request)
    return templates.TemplateResponse("admin/login.html", {
        "request": request, "t": get_translator(lang), "lang": lang,
        "config": settings.as_template_context(), "is_admin": False,
    })


@router.post("/login")
async def login(
    request: Request,
    username: Annotated[str, Form()],
    password: Annotated[str, Form()],
    db: Session = Depends(get_db),
):
    lang = _lang(request)
    user = db.query(AdminUser).filter(AdminUser.username == username, AdminUser.active == True).first()
    if user and pwd_context.verify(password, user.password_hash):
        request.session["admin_id"] = user.id
        logger.info("Admin login: %s", username)
        return RedirectResponse("/admin", status_code=303)

    logger.warning("Failed login attempt for: %s", username)
    return templates.TemplateResponse(
        "admin/login.html",
        {
            "request": request, "t": get_translator(lang), "lang": lang,
            "config": settings.as_template_context(), "is_admin": False,
            "error": get_translator(lang)("admin_login_error"),
        },
        status_code=401,
    )


@router.get("/logout")
async def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/admin/login", status_code=303)


# ── Dashboard ─────────────────────────────────────────────────────────────────

@router.get("", response_class=HTMLResponse)
@router.get("/", response_class=HTMLResponse)
async def dashboard(
    request: Request,
    admin: AdminUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    lang = _lang(request)
    from models.game import Game
    from models.issue import Issue, IssueStatus

    total_games = db.query(Game).filter(Game.active == True).count()
    total_issues = db.query(Issue).count()
    open_count = db.query(Issue).filter(Issue.status == IssueStatus.open).count()
    recent_issues = (
        db.query(Issue).order_by(Issue.created_at.desc()).limit(10).all()
    )
    return templates.TemplateResponse(
        "admin/dashboard.html",
        _ctx(request, lang,
             total_games=total_games, total_issues=total_issues,
             open_count=open_count, recent_issues=recent_issues),
    )


# ── Games ─────────────────────────────────────────────────────────────────────

@router.get("/games", response_class=HTMLResponse)
async def games_list(
    request: Request,
    q: str = "",
    admin: AdminUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    lang = _lang(request)
    games = game_service.search_games(q, db) if q else game_service.list_games(db, include_inactive=True)
    return templates.TemplateResponse(
        "admin/games.html",
        _ctx(request, lang, games=games, query=q),
    )


@router.get("/games/new", response_class=HTMLResponse)
async def game_new_form(
    request: Request,
    admin: AdminUser = Depends(require_admin),
):
    lang = _lang(request)
    return templates.TemplateResponse("admin/game_new.html", _ctx(request, lang))


@router.post("/games/new")
async def game_new_submit(
    request: Request,
    title: Annotated[str, Form()],
    identifier: Annotated[str, Form()] = "",
    overwrite: Annotated[str | None, Form()] = None,
    primary_photo: UploadFile | None = None,
    secondary_photo: UploadFile | None = None,
    admin: AdminUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    lang = _lang(request)
    t = get_translator(lang)

    # Resolve identifier
    if not identifier.strip():
        identifier = game_service.generate_identifier(title, db)
    else:
        from slugify import slugify
        identifier = slugify(identifier, max_length=60)

    # Check for duplicate
    from models.game import Game as GameModel
    existing = db.query(GameModel).filter(GameModel.identifier == identifier).first()
    if existing and overwrite != "yes":
        return templates.TemplateResponse(
            "admin/game_new.html",
            _ctx(request, lang,
                 title=title, identifier=identifier,
                 duplicate_warning=t("qr_exists_message", identifier=identifier)),
            status_code=200,
        )

    # Save photos
    primary_path = None
    secondary_path = None
    if primary_photo and primary_photo.filename:
        content = await primary_photo.read()
        if content:
            primary_path = game_service.save_game_image(content, primary_photo.content_type)
    if secondary_photo and secondary_photo.filename:
        content = await secondary_photo.read()
        if content:
            secondary_path = game_service.save_game_image(content, secondary_photo.content_type)

    if existing and overwrite == "yes":
        game_service.update_game(existing, db, title=title, identifier=identifier,
                                  primary_image=primary_path or existing.primary_image,
                                  secondary_image=secondary_path or existing.secondary_image)
        return RedirectResponse(f"/admin/games/{existing.id}", status_code=303)

    game = game_service.create_game(title, identifier, db, primary_path, secondary_path)
    return RedirectResponse(f"/admin/games/{game.id}", status_code=303)


@router.get("/games/{game_id}", response_class=HTMLResponse)
async def game_detail(
    game_id: int,
    request: Request,
    admin: AdminUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    lang = _lang(request)
    game = game_service.get_game_by_id(game_id, db)
    if not game:
        return RedirectResponse("/admin/games", status_code=303)
    issues = issue_service.list_issues(db, game_id=game_id)
    qr_url = f"https://{settings.base_url}/game/{game.identifier}"
    return templates.TemplateResponse(
        "admin/game_detail.html",
        _ctx(request, lang, game=game, issues=issues, qr_url=qr_url),
    )


@router.post("/games/{game_id}/edit")
async def game_edit(
    game_id: int,
    request: Request,
    title: Annotated[str, Form()],
    identifier: Annotated[str, Form()] = "",
    active: Annotated[str | None, Form()] = None,
    primary_photo: UploadFile | None = None,
    secondary_photo: UploadFile | None = None,
    admin: AdminUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    game = game_service.get_game_by_id(game_id, db)
    if not game:
        return RedirectResponse("/admin/games", status_code=303)

    primary_path = None
    secondary_path = None
    if primary_photo and primary_photo.filename:
        content = await primary_photo.read()
        if content:
            primary_path = game_service.save_game_image(content, primary_photo.content_type)
    if secondary_photo and secondary_photo.filename:
        content = await secondary_photo.read()
        if content:
            secondary_path = game_service.save_game_image(content, secondary_photo.content_type)

    from slugify import slugify
    new_identifier = slugify(identifier, max_length=60) if identifier.strip() else game.identifier

    game_service.update_game(
        game, db,
        title=title,
        identifier=new_identifier,
        primary_image=primary_path,
        secondary_image=secondary_path,
        active=active == "on",
    )
    return RedirectResponse(f"/admin/games/{game_id}", status_code=303)


@router.get("/games/{game_id}/qr")
async def game_qr_download(
    game_id: int,
    request: Request,
    admin: AdminUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    game = game_service.get_game_by_id(game_id, db)
    if not game:
        return RedirectResponse("/admin/games", status_code=303)
    png_bytes = game_service.generate_qr_png(game.identifier)
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Content-Disposition": f'attachment; filename="qr-{game.identifier}.png"'},
    )


# ── Issues ────────────────────────────────────────────────────────────────────

@router.get("/issues", response_class=HTMLResponse)
async def issues_list(
    request: Request,
    status: str = "",
    admin: AdminUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    lang = _lang(request)
    issues = issue_service.list_issues(db, status=status or None)
    return templates.TemplateResponse(
        "admin/issues.html",
        _ctx(request, lang, issues=issues, filter_status=status),
    )


@router.get("/issues/{issue_id}", response_class=HTMLResponse)
async def issue_detail(
    issue_id: int,
    request: Request,
    admin: AdminUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    lang = _lang(request)
    issue = issue_service.get_issue_by_id(issue_id, db)
    if not issue:
        return RedirectResponse("/admin/issues", status_code=303)
    return templates.TemplateResponse(
        "admin/issue_detail.html",
        _ctx(request, lang, issue=issue),
    )


@router.post("/issues/{issue_id}/status")
async def update_issue_status(
    issue_id: int,
    request: Request,
    status: Annotated[str, Form()],
    admin: AdminUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    issue = issue_service.get_issue_by_id(issue_id, db)
    if issue:
        issue_service.update_status(issue, status, db)

    is_htmx = request.headers.get("HX-Request") == "true"
    if is_htmx:
        lang = _lang(request)
        return templates.TemplateResponse(
            "admin/_issue_status_badge.html",
            _ctx(request, lang, issue=issue),
        )
    return RedirectResponse(f"/admin/issues/{issue_id}", status_code=303)


@router.post("/issues/{issue_id}/severity")
async def update_issue_severity(
    issue_id: int,
    request: Request,
    severity: Annotated[str, Form()],
    admin: AdminUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    issue = issue_service.get_issue_by_id(issue_id, db)
    if issue:
        issue_service.update_severity(issue, severity, db)

    is_htmx = request.headers.get("HX-Request") == "true"
    if is_htmx:
        lang = _lang(request)
        return templates.TemplateResponse(
            "admin/_issue_severity_badge.html",
            _ctx(request, lang, issue=issue),
        )
    return RedirectResponse(f"/admin/issues/{issue_id}", status_code=303)


# ── Export ────────────────────────────────────────────────────────────────────

@router.get("/export", response_class=HTMLResponse)
async def export_page(
    request: Request,
    admin: AdminUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    lang = _lang(request)
    return templates.TemplateResponse("admin/export.html", _ctx(request, lang))


@router.get("/export/download")
async def export_download(
    request: Request,
    admin: AdminUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    from datetime import datetime
    zip_bytes = export_service.create_export(db)
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="felix_export_{timestamp}.zip"'},
    )
