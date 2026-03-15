import enum
from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Enum, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from database import Base


class Severity(str, enum.Enum):
    cosmetic = "cosmetic"
    annoying = "annoying"
    unplayable = "unplayable"


class IssueStatus(str, enum.Enum):
    open = "open"
    fixed = "fixed"
    wont_fix = "wont_fix"
    not_an_issue = "not_an_issue"


class Issue(Base):
    __tablename__ = "issues"

    id = Column(Integer, primary_key=True, index=True)
    game_id = Column(Integer, ForeignKey("games.id"), nullable=False, index=True)
    severity = Column(Enum(Severity), nullable=False)
    status = Column(Enum(IssueStatus), default=IssueStatus.open, nullable=False)
    description_text = Column(String, nullable=True)
    speech_transcript = Column(String, nullable=True)
    reporter_email = Column(String, nullable=True)
    keep_me_posted = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    resolved_at = Column(DateTime, nullable=True)
    created_via = Column(String, default="qr_code", nullable=False)  # qr_code | search
    language = Column(String, default="nl", nullable=False)

    game = relationship("Game", back_populates="issues")
    media = relationship("IssueMedia", back_populates="issue", cascade="all, delete-orphan")
