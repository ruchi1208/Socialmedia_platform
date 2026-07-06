# backend/fastapi_app/models/notification.py
# ✅ Changes: timezone-aware datetime, story_id column added, type values documented

from sqlalchemy import Column, Integer, String, ForeignKey, DateTime, Boolean, Text
from sqlalchemy.orm import relationship
from backend.fastapi_app.core.database import Base
from datetime import datetime, timezone
from sqlalchemy.dialects.postgresql import UUID


class Notification(Base):
    __tablename__ = "notifications"

    id         = Column(Integer, primary_key=True, index=True)
    receiver_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    sender_id   = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True)

    # type values:
    #   follow | follow_request
    #   like | comment
    #   story_reply | story_reaction
    #   mention_request | mention_accepted | mention_declined | mention_back
    type    = Column(String(50), nullable=False)
    content = Column(Text, nullable=True)   # JSON string with extra data (story_id, message, etc.)

    # follow_request / mention_request: "pending" | "accepted" | "declined"
    status  = Column(String(20), nullable=True, default=None)

    is_read  = Column(Boolean, default=False)
    post_id  = Column(Integer, nullable=True)

    # ✅ NEW: direct story_id FK (avoids parsing content JSON for story lookups)
    story_id = Column(Integer, ForeignKey("stories.id", ondelete="CASCADE"), nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)   # ✅ timezone-aware (was datetime.utcnow)
    )

    receiver = relationship("User", foreign_keys=[receiver_id], back_populates="received_notifications")
    sender   = relationship("User", foreign_keys=[sender_id],   back_populates="sent_notifications")