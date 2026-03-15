"""Business logic for games."""
import io
import logging
import uuid
from pathlib import Path

from PIL import Image
from slugify import slugify
from sqlalchemy.orm import Session

from config import settings
from models.game import Game

logger = logging.getLogger(__name__)


def generate_identifier(title: str, db: Session, exclude_id: int | None = None) -> str:
    """Generate a unique slug identifier from a game title."""
    base = slugify(title, max_length=60)
    if not base:
        base = "game"
    candidate = base
    n = 2
    while True:
        query = db.query(Game).filter(Game.identifier == candidate)
        if exclude_id:
            query = query.filter(Game.id != exclude_id)
        if not query.first():
            return candidate
        candidate = f"{base}-{n}"
        n += 1


def identifier_exists(identifier: str, db: Session, exclude_id: int | None = None) -> bool:
    query = db.query(Game).filter(Game.identifier == identifier)
    if exclude_id:
        query = query.filter(Game.id != exclude_id)
    return query.first() is not None


def save_game_image(file_bytes: bytes, mime_type: str) -> str:
    """Save a game image, convert to JPEG. Returns relative path."""
    settings.games_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex}.jpg"
    dest = settings.games_dir / filename

    img = Image.open(io.BytesIO(file_bytes))
    if img.mode in ("RGBA", "LA", "P"):
        bg = Image.new("RGB", img.size, (255, 255, 255))
        if img.mode == "P":
            img = img.convert("RGBA")
        bg.paste(img, mask=img.split()[-1] if img.mode in ("RGBA", "LA") else None)
        img = bg
    elif img.mode != "RGB":
        img = img.convert("RGB")

    img.save(dest, "JPEG", quality=85, optimize=True)
    return f"games/{filename}"


def get_game_by_identifier(identifier: str, db: Session) -> Game | None:
    return db.query(Game).filter(Game.identifier == identifier, Game.active == True).first()


def get_game_by_id(game_id: int, db: Session) -> Game | None:
    return db.query(Game).filter(Game.id == game_id).first()


def list_games(db: Session, include_inactive: bool = False) -> list[Game]:
    q = db.query(Game)
    if not include_inactive:
        q = q.filter(Game.active == True)
    return q.order_by(Game.title).all()


def search_games(query: str, db: Session) -> list[Game]:
    term = f"%{query}%"
    return (
        db.query(Game)
        .filter(Game.active == True, Game.title.ilike(term))
        .order_by(Game.title)
        .limit(50)
        .all()
    )


def create_game(
    title: str,
    identifier: str,
    db: Session,
    primary_image: str | None = None,
    secondary_image: str | None = None,
) -> Game:
    game = Game(
        title=title,
        identifier=identifier,
        primary_image=primary_image,
        secondary_image=secondary_image,
    )
    db.add(game)
    db.commit()
    db.refresh(game)
    logger.info("Game created: id=%s identifier=%s", game.id, game.identifier)
    return game


def update_game(
    game: Game,
    db: Session,
    title: str | None = None,
    identifier: str | None = None,
    primary_image: str | None = None,
    secondary_image: str | None = None,
    active: bool | None = None,
) -> Game:
    if title is not None:
        game.title = title
    if identifier is not None:
        game.identifier = identifier
    if primary_image is not None:
        game.primary_image = primary_image
    if secondary_image is not None:
        game.secondary_image = secondary_image
    if active is not None:
        game.active = active
    db.commit()
    db.refresh(game)
    logger.info("Game updated: id=%s", game.id)
    return game


def generate_qr_png(identifier: str) -> bytes:
    """Return QR code PNG bytes for a game identifier."""
    import io as _io

    import qrcode

    url = f"https://{settings.base_url}/game/{identifier}"
    qr = qrcode.QRCode(version=1, box_size=10, border=4)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = _io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
