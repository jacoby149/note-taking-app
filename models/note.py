"""Note — a piece of content, personal (team_id NULL) or team-shared.

This nullable `team_id` foreign key IS the sharing model (see knowledge-base
ADR-1): NULL means "personal, creator only"; set means "shared with that team".
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base


class Note(Base):
    __tablename__ = "notes"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(255))
    content: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    team_id: Mapped[int | None] = mapped_column(ForeignKey("teams.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    creator: Mapped["User"] = relationship(
        "User", back_populates="notes", foreign_keys=[created_by]
    )
    team: Mapped["Team | None"] = relationship(
        "Team", back_populates="notes", foreign_keys=[team_id]
    )
