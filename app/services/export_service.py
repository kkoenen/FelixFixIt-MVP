"""Export all data as a ZIP archive."""
import io
import json
import logging
import zipfile
from datetime import datetime
from pathlib import Path

from sqlalchemy.orm import Session

from config import settings
from models.game import Game
from models.issue import Issue
from models.issue_media import IssueMedia

logger = logging.getLogger(__name__)


def _game_to_dict(game: Game) -> dict:
    return {
        "id": game.id,
        "identifier": game.identifier,
        "title": game.title,
        "primary_image": game.primary_image,
        "secondary_image": game.secondary_image,
        "active": game.active,
        "created_at": game.created_at.isoformat() if game.created_at else None,
        "updated_at": game.updated_at.isoformat() if game.updated_at else None,
    }


def _issue_to_dict(issue: Issue) -> dict:
    return {
        "id": issue.id,
        "game_id": issue.game_id,
        "severity": issue.severity.value if issue.severity else None,
        "status": issue.status.value if issue.status else None,
        "description_text": issue.description_text,
        "speech_transcript": issue.speech_transcript,
        "reporter_email": issue.reporter_email,
        "keep_me_posted": issue.keep_me_posted,
        "created_at": issue.created_at.isoformat() if issue.created_at else None,
        "updated_at": issue.updated_at.isoformat() if issue.updated_at else None,
        "resolved_at": issue.resolved_at.isoformat() if issue.resolved_at else None,
        "created_via": issue.created_via,
        "language": issue.language,
        "media": [
            {
                "id": m.id,
                "type": m.type.value,
                "file_path": m.file_path,
                "mime_type": m.mime_type,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in issue.media
        ],
    }


def create_export(db: Session) -> bytes:
    """Build a ZIP archive in memory and return the bytes."""
    games = db.query(Game).order_by(Game.id).all()
    issues = db.query(Issue).order_by(Issue.id).all()

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        # JSON data
        zf.writestr("data/games.json", json.dumps([_game_to_dict(g) for g in games], indent=2, ensure_ascii=False))
        zf.writestr("data/issues.json", json.dumps([_issue_to_dict(i) for i in issues], indent=2, ensure_ascii=False))

        # Metadata
        meta = {
            "exported_at": datetime.utcnow().isoformat(),
            "app_name": settings.app_name,
            "museum_name": settings.museum_name,
            "total_games": len(games),
            "total_issues": len(issues),
        }
        zf.writestr("metadata.json", json.dumps(meta, indent=2))

        # Media files
        for game in games:
            for attr in ("primary_image", "secondary_image"):
                rel_path = getattr(game, attr)
                if rel_path:
                    abs_path = settings.uploads_dir / rel_path
                    if abs_path.exists():
                        zf.write(abs_path, f"media/{rel_path}")

        for issue in issues:
            for media in issue.media:
                abs_path = settings.uploads_dir / media.file_path
                if abs_path.exists():
                    zf.write(abs_path, f"media/{media.file_path}")

    logger.info("Export generated: %d games, %d issues", len(games), len(issues))
    return buf.getvalue()


def save_export_to_disk(db: Session) -> Path:
    """Save export to the exports directory and return the path."""
    settings.exports_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    filename = f"felix_export_{timestamp}.zip"
    dest = settings.exports_dir / filename
    dest.write_bytes(create_export(db))
    logger.info("Export saved to %s", dest)
    return dest
