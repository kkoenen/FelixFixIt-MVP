from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Integer, String
from sqlalchemy.orm import relationship

from database import Base


class Game(Base):
    __tablename__ = "games"

    id = Column(Integer, primary_key=True, index=True)
    identifier = Column(String, unique=True, index=True, nullable=False)
    title = Column(String, nullable=False)
    primary_image = Column(String, nullable=True)    # relative path from uploads root
    secondary_image = Column(String, nullable=True)  # relative path from uploads root
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    active = Column(Boolean, default=True, nullable=False)

    issues = relationship("Issue", back_populates="game", cascade="all, delete-orphan")
