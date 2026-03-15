"""Business logic for issues."""
import logging
import smtplib
import uuid
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from sqlalchemy.orm import Session

from config import settings
from models.issue import Issue, IssueStatus, Severity
from models.issue_media import IssueMedia, MediaType

logger = logging.getLogger(__name__)


def create_issue(
    game_id: int,
    severity: str,
    db: Session,
    description_text: str | None = None,
    speech_transcript: str | None = None,
    reporter_email: str | None = None,
    keep_me_posted: bool = False,
    created_via: str = "qr_code",
    language: str = "nl",
) -> Issue:
    issue = Issue(
        game_id=game_id,
        severity=Severity(severity),
        status=IssueStatus.open,
        description_text=description_text,
        speech_transcript=speech_transcript,
        reporter_email=reporter_email if keep_me_posted else None,
        keep_me_posted=keep_me_posted,
        created_via=created_via,
        language=language,
    )
    db.add(issue)
    db.commit()
    db.refresh(issue)
    logger.info("Issue created: id=%s game_id=%s severity=%s", issue.id, game_id, severity)
    return issue


def add_media(issue: Issue, file_bytes: bytes, mime_type: str, media_type: str, db: Session) -> IssueMedia:
    settings.issues_dir.mkdir(parents=True, exist_ok=True)
    ext = _ext_for_mime(mime_type)
    filename = f"{uuid.uuid4().hex}{ext}"
    dest = settings.issues_dir / filename
    dest.write_bytes(file_bytes)

    m = IssueMedia(
        issue_id=issue.id,
        type=MediaType(media_type),
        file_path=f"issues/{filename}",
        mime_type=mime_type,
    )
    db.add(m)
    db.commit()
    db.refresh(m)
    return m


def _ext_for_mime(mime: str) -> str:
    mapping = {
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
        "image/gif": ".gif",
        "audio/webm": ".webm",
        "audio/ogg": ".ogg",
        "audio/mp4": ".m4a",
        "audio/mpeg": ".mp3",
    }
    return mapping.get(mime, ".bin")


def update_status(issue: Issue, status: str, db: Session) -> Issue:
    old_status = issue.status
    issue.status = IssueStatus(status)
    if status == "fixed" and not issue.resolved_at:
        issue.resolved_at = datetime.utcnow()
    elif status == "open":
        issue.resolved_at = None
    db.commit()
    db.refresh(issue)
    logger.info("Issue status changed: id=%s %s -> %s", issue.id, old_status, status)

    if issue.keep_me_posted and issue.reporter_email:
        _send_status_email(issue)

    return issue


def update_severity(issue: Issue, severity: str, db: Session) -> Issue:
    issue.severity = Severity(severity)
    db.commit()
    db.refresh(issue)
    logger.info("Issue severity changed: id=%s -> %s", issue.id, severity)
    return issue


def get_open_issues(game_id: int, db: Session) -> list[Issue]:
    return (
        db.query(Issue)
        .filter(Issue.game_id == game_id, Issue.status == IssueStatus.open)
        .order_by(Issue.created_at.desc())
        .all()
    )


def list_issues(db: Session, status: str | None = None, game_id: int | None = None) -> list[Issue]:
    q = db.query(Issue)
    if status:
        q = q.filter(Issue.status == IssueStatus(status))
    if game_id:
        q = q.filter(Issue.game_id == game_id)
    return q.order_by(Issue.created_at.desc()).all()


def get_issue_by_id(issue_id: int, db: Session) -> Issue | None:
    return db.query(Issue).filter(Issue.id == issue_id).first()


def _send_status_email(issue: Issue):
    """Send a status update email to the reporter. Failures are logged, not raised."""
    try:
        smtp_cfg = settings.smtp
        templates = settings.email_templates.get("issue_update", {})
        lang = issue.language or "nl"

        status_labels = {
            "nl": {"open": "Open", "fixed": "Opgelost", "wont_fix": "Wordt niet opgelost", "not_an_issue": "Geen probleem"},
            "en": {"open": "Open", "fixed": "Fixed", "wont_fix": "Won't fix", "not_an_issue": "Not an issue"},
        }
        status_label = status_labels.get(lang, status_labels["nl"]).get(issue.status.value, issue.status.value)

        vars = {
            "game_title": issue.game.title if issue.game else "Unknown",
            "status": status_label,
            "museum_name": settings.museum_name,
            "app_name": settings.app_name,
        }

        subject_key = f"subject_{lang}"
        body_key = f"body_{lang}"
        subject = templates.get(subject_key, templates.get("subject_nl", "Update")).format(**vars)
        body = templates.get(body_key, templates.get("body_nl", "")).format(**vars)

        msg = MIMEMultipart()
        msg["From"] = f"{smtp_cfg.get('from_name', settings.app_name)} <{smtp_cfg.get('from_address', '')}>"
        msg["To"] = issue.reporter_email
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain", "utf-8"))

        host = smtp_cfg.get("host", "")
        port = smtp_cfg.get("port", 587)
        use_tls = smtp_cfg.get("use_tls", True)

        if not host:
            logger.warning("SMTP not configured – skipping email for issue %s", issue.id)
            return

        with smtplib.SMTP(host, port) as server:
            if use_tls:
                server.starttls()
            username = smtp_cfg.get("username", "")
            password = smtp_cfg.get("password", "")
            if username:
                server.login(username, password)
            server.send_message(msg)

        logger.info("Status email sent to %s for issue %s", issue.reporter_email, issue.id)
    except Exception as e:
        logger.error("Failed to send status email for issue %s: %s", issue.id, e)
