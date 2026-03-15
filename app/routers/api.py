"""Public and admin REST API endpoints."""
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from passlib.context import CryptContext
from pydantic import BaseModel
from sqlalchemy.orm import Session

from config import settings
from database import get_db
from models.admin_user import AdminUser
from models.game import Game
from models.issue import Issue, IssueStatus, Severity
from services import export_service, game_service, issue_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


# ── Auth helpers ──────────────────────────────────────────────────────────────

def _require_api_admin(request: Request, db: Session = Depends(get_db)) -> AdminUser:
    admin_id = request.session.get("admin_id")
    if not admin_id:
        raise HTTPException(status_code=401, detail="Not authenticated")
    user = db.query(AdminUser).filter(AdminUser.id == admin_id, AdminUser.active == True).first()
    if not user:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return user


# ── Pydantic schemas ──────────────────────────────────────────────────────────

class GameOut(BaseModel):
    id: int
    identifier: str
    title: str
    primary_image: str | None
    secondary_image: str | None
    active: bool

    model_config = {"from_attributes": True}


class IssueOut(BaseModel):
    id: int
    game_id: int
    severity: str
    status: str
    description_text: str | None
    reporter_email: str | None
    keep_me_posted: bool
    created_at: str
    created_via: str
    language: str

    model_config = {"from_attributes": True}

    @classmethod
    def from_orm_custom(cls, issue: Issue) -> "IssueOut":
        return cls(
            id=issue.id,
            game_id=issue.game_id,
            severity=issue.severity.value,
            status=issue.status.value,
            description_text=issue.description_text,
            reporter_email=issue.reporter_email,
            keep_me_posted=issue.keep_me_posted,
            created_at=issue.created_at.isoformat(),
            created_via=issue.created_via,
            language=issue.language,
        )


# ── Public: Games ─────────────────────────────────────────────────────────────

@router.get("/games", response_model=list[GameOut])
def api_list_games(q: str = "", db: Session = Depends(get_db)):
    games = game_service.search_games(q, db) if q else game_service.list_games(db)
    return games


@router.get("/games/{identifier}", response_model=GameOut)
def api_get_game(identifier: str, db: Session = Depends(get_db)):
    game = game_service.get_game_by_identifier(identifier, db)
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")
    return game


@router.get("/games/{identifier}/issues")
def api_get_open_issues(identifier: str, db: Session = Depends(get_db)):
    game = game_service.get_game_by_identifier(identifier, db)
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")
    issues = issue_service.get_open_issues(game.id, db)
    return [IssueOut.from_orm_custom(i) for i in issues]


# ── Public: Create issue ──────────────────────────────────────────────────────

class CreateIssueBody(BaseModel):
    severity: str
    description_text: str | None = None
    speech_transcript: str | None = None
    reporter_email: str | None = None
    keep_me_posted: bool = False
    created_via: str = "qr_code"
    language: str = "nl"


@router.post("/games/{identifier}/issues")
def api_create_issue(identifier: str, body: CreateIssueBody, db: Session = Depends(get_db)):
    game = game_service.get_game_by_identifier(identifier, db)
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")
    if body.severity not in ["cosmetic", "annoying", "unplayable"]:
        raise HTTPException(status_code=422, detail="Invalid severity")
    issue = issue_service.create_issue(
        game_id=game.id,
        severity=body.severity,
        description_text=body.description_text,
        speech_transcript=body.speech_transcript,
        reporter_email=body.reporter_email,
        keep_me_posted=body.keep_me_posted,
        created_via=body.created_via,
        language=body.language,
        db=db,
    )
    return IssueOut.from_orm_custom(issue)


# ── Admin: Login ──────────────────────────────────────────────────────────────

class LoginBody(BaseModel):
    username: str
    password: str


@router.post("/admin/login")
def api_admin_login(body: LoginBody, request: Request, db: Session = Depends(get_db)):
    user = db.query(AdminUser).filter(AdminUser.username == body.username, AdminUser.active == True).first()
    if not user or not pwd_context.verify(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    request.session["admin_id"] = user.id
    return {"ok": True, "username": user.username}


@router.post("/admin/logout")
def api_admin_logout(request: Request):
    request.session.clear()
    return {"ok": True}


# ── Admin: Games ──────────────────────────────────────────────────────────────

class UpdateGameBody(BaseModel):
    title: str | None = None
    identifier: str | None = None
    active: bool | None = None


@router.patch("/admin/games/{game_id}", response_model=GameOut)
def api_update_game(
    game_id: int,
    body: UpdateGameBody,
    admin: AdminUser = Depends(_require_api_admin),
    db: Session = Depends(get_db),
):
    game = game_service.get_game_by_id(game_id, db)
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")
    game = game_service.update_game(game, db, title=body.title, identifier=body.identifier, active=body.active)
    return game


@router.post("/admin/games", response_model=GameOut)
def api_create_game(
    title: str,
    identifier: str | None = None,
    admin: AdminUser = Depends(_require_api_admin),
    db: Session = Depends(get_db),
):
    if not identifier:
        identifier = game_service.generate_identifier(title, db)
    game = game_service.create_game(title, identifier, db)
    return game


# ── Admin: Issues ─────────────────────────────────────────────────────────────

class UpdateSeverityBody(BaseModel):
    severity: str


class UpdateStatusBody(BaseModel):
    status: str


@router.patch("/admin/issues/{issue_id}/severity")
def api_update_severity(
    issue_id: int,
    body: UpdateSeverityBody,
    admin: AdminUser = Depends(_require_api_admin),
    db: Session = Depends(get_db),
):
    issue = issue_service.get_issue_by_id(issue_id, db)
    if not issue:
        raise HTTPException(status_code=404, detail="Issue not found")
    if body.severity not in ["cosmetic", "annoying", "unplayable"]:
        raise HTTPException(status_code=422, detail="Invalid severity")
    issue = issue_service.update_severity(issue, body.severity, db)
    return IssueOut.from_orm_custom(issue)


@router.patch("/admin/issues/{issue_id}/status")
def api_update_status(
    issue_id: int,
    body: UpdateStatusBody,
    admin: AdminUser = Depends(_require_api_admin),
    db: Session = Depends(get_db),
):
    issue = issue_service.get_issue_by_id(issue_id, db)
    if not issue:
        raise HTTPException(status_code=404, detail="Issue not found")
    if body.status not in ["open", "fixed", "wont_fix", "not_an_issue"]:
        raise HTTPException(status_code=422, detail="Invalid status")
    issue = issue_service.update_status(issue, body.status, db)
    return IssueOut.from_orm_custom(issue)


# ── Admin: Export ─────────────────────────────────────────────────────────────

@router.get("/admin/export")
def api_export(
    admin: AdminUser = Depends(_require_api_admin),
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


# ── Admin: QR code ────────────────────────────────────────────────────────────

@router.get("/admin/games/{game_id}/qr")
def api_game_qr(
    game_id: int,
    admin: AdminUser = Depends(_require_api_admin),
    db: Session = Depends(get_db),
):
    game = game_service.get_game_by_id(game_id, db)
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")
    png_bytes = game_service.generate_qr_png(game.identifier)
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Content-Disposition": f'inline; filename="qr-{game.identifier}.png"'},
    )
