#!/usr/bin/env python
"""
Demo seeder — creates 2 sample games and exports their QR codes.

Run ONCE after first startup:
  python seed_demo.py

Or inside Docker:
  docker exec felixfixit python seed_demo.py
"""
import io
import sys
from pathlib import Path

# Ensure app root is on path
sys.path.insert(0, str(Path(__file__).parent))

from config import load_config, load_translations, settings

load_config()
load_translations()

# Use a local ./data dir when /data isn't writable (dev mode)
import os
_raw_paths = load_config().get if hasattr(load_config(), 'get') else {}
_data_root = Path("/data")
if not _data_root.exists() or not os.access(_data_root, os.W_OK):
    _local_data = Path(__file__).parent / "data"
    import config as _cfg_module
    _cfg_module._raw.setdefault("paths", {})
    _cfg_module._raw["paths"]["data_dir"] = str(_local_data)
    _cfg_module._raw["paths"]["uploads_dir"] = str(_local_data / "uploads")
    _cfg_module._raw["paths"]["games_dir"] = str(_local_data / "uploads" / "games")
    _cfg_module._raw["paths"]["issues_dir"] = str(_local_data / "uploads" / "issues")
    _cfg_module._raw["paths"]["exports_dir"] = str(_local_data / "exports")

from database import SessionLocal, init_db
from models.game import Game
from passlib.context import CryptContext
from models.admin_user import AdminUser

init_db()

GAMES = [
    {
        "identifier": "pac-man",
        "title": "Pac-Man",
    },
    {
        "identifier": "space-invaders",
        "title": "Space Invaders",
    },
]

QR_OUT_DIR = Path(__file__).parent.parent / "docs" / "qr-codes"


def generate_qr(identifier: str, out_path: Path):
    import qrcode

    url = f"https://{settings.base_url}/game/{identifier}"
    qr = qrcode.QRCode(version=1, box_size=10, border=4)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")
    print(f"  QR code: {out_path}  →  {url}")


def seed():
    db = SessionLocal()
    try:
        for g in GAMES:
            existing = db.query(Game).filter(Game.identifier == g["identifier"]).first()
            if existing:
                print(f"  Skip (exists): {g['title']}")
            else:
                game = Game(identifier=g["identifier"], title=g["title"], active=True)
                db.add(game)
                db.commit()
                print(f"  Created game: {g['title']}  (id={game.id})")

            generate_qr(g["identifier"], QR_OUT_DIR / f"{g['identifier']}.png")

        # Ensure admin user exists
        if db.query(AdminUser).count() == 0:
            pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")
            admin = AdminUser(
                username=settings.admin_username,
                password_hash=pwd.hash(settings.admin_password),
                active=True,
            )
            db.add(admin)
            db.commit()
            print(f"  Created admin: {settings.admin_username}")

    finally:
        db.close()


if __name__ == "__main__":
    print(f"Seeding demo data — base_url: {settings.base_url}")
    seed()
    print("Done.")
