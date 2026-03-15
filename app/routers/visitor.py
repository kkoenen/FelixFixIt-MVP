"""Visitor-facing HTML routes."""
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from config import get_translator, settings
from database import get_db
from services import game_service, issue_service

logger = logging.getLogger(__name__)
router = APIRouter()
templates = Jinja2Templates(directory="templates")


def _ctx(request: Request, lang: str, **kwargs):
    t = get_translator(lang)
    return {
        "request": request,
        "t": t,
        "lang": lang,
        "config": settings.as_template_context(),
        "is_admin": bool(request.session.get("admin_id")),
        **kwargs,
    }


def _lang(request: Request) -> str:
    return request.cookies.get("lang", settings.default_language)


# ── Language switch ───────────────────────────────────────────────────────────

@router.get("/lang/{code}")
async def set_language(code: str, request: Request):
    supported = ["nl", "en"]
    if code not in supported:
        code = settings.default_language
    referer = request.headers.get("referer", "/")
    response = RedirectResponse(referer, status_code=303)
    response.set_cookie("lang", code, max_age=60 * 60 * 24 * 365, httponly=False)
    return response


# ── Home / game list ──────────────────────────────────────────────────────────

@router.get("/", response_class=HTMLResponse)
async def index(request: Request):
    lang = _lang(request)
    return templates.TemplateResponse("visitor/index.html", _ctx(request, lang))


@router.get("/games", response_class=HTMLResponse)
async def game_list(request: Request, q: str = "", db: Session = Depends(get_db)):
    lang = _lang(request)
    games = game_service.search_games(q, db) if q else game_service.list_games(db)
    return templates.TemplateResponse(
        "visitor/game_list.html",
        _ctx(request, lang, games=games, query=q),
    )


# ── HTMX game search partial ──────────────────────────────────────────────────

@router.get("/games/search", response_class=HTMLResponse)
async def game_search_partial(request: Request, q: str = "", db: Session = Depends(get_db)):
    lang = _lang(request)
    games = game_service.search_games(q, db) if q else game_service.list_games(db)
    return templates.TemplateResponse(
        "visitor/_game_results.html",
        _ctx(request, lang, games=games, query=q),
    )


# ── Game detail page ──────────────────────────────────────────────────────────

@router.get("/game/{identifier}", response_class=HTMLResponse)
async def game_detail(identifier: str, request: Request, db: Session = Depends(get_db)):
    lang = _lang(request)
    game = game_service.get_game_by_identifier(identifier, db)
    if not game:
        return templates.TemplateResponse(
            "visitor/not_found.html",
            _ctx(request, lang, identifier=identifier),
            status_code=404,
        )
    open_issues = issue_service.get_open_issues(game.id, db)
    return templates.TemplateResponse(
        "visitor/game.html",
        _ctx(request, lang, game=game, open_issues=open_issues, created_via="qr_code"),
    )


# ── Issue submission ──────────────────────────────────────────────────────────

@router.post("/game/{identifier}/report", response_class=HTMLResponse)
async def report_issue(
    identifier: str,
    request: Request,
    severity: Annotated[str, Form()],
    description_text: Annotated[str | None, Form()] = None,
    speech_transcript: Annotated[str | None, Form()] = None,
    keep_me_posted: Annotated[str | None, Form()] = None,
    reporter_email: Annotated[str | None, Form()] = None,
    created_via: Annotated[str, Form()] = "qr_code",
    photos: list[UploadFile] | None = None,
    audio_recording: UploadFile | None = None,
    db: Session = Depends(get_db),
):
    lang = _lang(request)
    t = get_translator(lang)

    game = game_service.get_game_by_identifier(identifier, db)
    if not game:
        return templates.TemplateResponse(
            "visitor/not_found.html",
            _ctx(request, lang, identifier=identifier),
            status_code=404,
        )

    # Validate severity
    valid_severities = ["cosmetic", "annoying", "unplayable"]
    if severity not in valid_severities:
        open_issues = issue_service.get_open_issues(game.id, db)
        return templates.TemplateResponse(
            "visitor/game.html",
            _ctx(request, lang, game=game, open_issues=open_issues,
                 created_via=created_via, error=t("severity_required")),
            status_code=422,
        )

    keep_posted_bool = keep_me_posted == "on" or keep_me_posted == "true"

    # Create issue
    issue = issue_service.create_issue(
        game_id=game.id,
        severity=severity,
        description_text=description_text or None,
        speech_transcript=speech_transcript or None,
        reporter_email=reporter_email if keep_posted_bool else None,
        keep_me_posted=keep_posted_bool,
        created_via=created_via,
        language=lang,
        db=db,
    )

    # Save photos
    if photos:
        for upload in photos[:settings.max_issue_photos]:
            if not upload.filename or not upload.size:
                continue
            content = await upload.read()
            if not content:
                continue
            if upload.content_type not in settings.allowed_image_types:
                continue
            if len(content) > settings.max_file_size_bytes:
                continue
            issue_service.add_media(issue, content, upload.content_type, "image", db)

    # Save audio
    if audio_recording and audio_recording.filename and audio_recording.size:
        content = await audio_recording.read()
        if content and audio_recording.content_type in settings.allowed_audio_types:
            issue_service.add_media(issue, content, audio_recording.content_type, "audio", db)

    # HTMX: return success partial
    is_htmx = request.headers.get("HX-Request") == "true"
    if is_htmx:
        return templates.TemplateResponse(
            "visitor/_success.html",
            _ctx(request, lang, game=game),
        )

    return RedirectResponse(f"/game/{identifier}/success", status_code=303)


@router.get("/game/{identifier}/success", response_class=HTMLResponse)
async def report_success(identifier: str, request: Request, db: Session = Depends(get_db)):
    lang = _lang(request)
    game = game_service.get_game_by_identifier(identifier, db)
    return templates.TemplateResponse(
        "visitor/success.html",
        _ctx(request, lang, game=game),
    )
