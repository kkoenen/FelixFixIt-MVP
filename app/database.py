"""SQLAlchemy database setup with SQLite."""
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from config import settings


def _get_db_url() -> str:
    db_path = settings.data_dir / "felix.db"
    return f"sqlite:///{db_path}"


engine = create_engine(
    _get_db_url(),
    connect_args={"check_same_thread": False},
)


# Enable WAL mode for better concurrent read performance
@event.listens_for(engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """Create all tables. Called on application startup."""
    from models import game, issue, issue_media, admin_user  # noqa: F401
    # Ensure data directory exists before creating DB
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    # Re-create engine now that data_dir exists
    Base.metadata.create_all(bind=engine)
