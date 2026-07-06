import uuid
from sqlalchemy import Column, String, Text, Boolean, ForeignKey, DateTime, Integer
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from backend.fastapi_app.core.database import Base
from backend.fastapi_app.models.message_deletion import MessageDeletion


class Message(Base):
    __tablename__ = "messages"

    # 🔹 Primary Key
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # 🔹 Conversation Link
    conversation_id = Column(
        UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
    )

    # 🔹 Sender
    sender_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )

    # 🔹 Core Content
    content = Column(Text, nullable=True)
    message_type = Column(String(30), default="text", nullable=False)
    # Values: "text" | "post_share" | "reel_share" | "story_share" | "image" | "audio"

    # 🔹 Reply & Forward
    reply_to_id = Column(
        UUID(as_uuid=True),
        ForeignKey("messages.id", ondelete="SET NULL"),
        nullable=True,
    )

    forwarded_from_id = Column(
        UUID(as_uuid=True),
        ForeignKey("messages.id", ondelete="SET NULL"),
        nullable=True,
    )

    # 🔹 Edit System
    is_edited = Column(Boolean, default=False)
    edited_at = Column(DateTime(timezone=True), nullable=True)

    # 🔹 Delete for Everyone
    is_deleted_for_everyone = Column(Boolean, default=False)

    # 🔹 Pin System
    is_pinned = Column(Boolean, default=False)
    pinned_by = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    # 🔹 Disappearing Messages
    disappears_at = Column(DateTime(timezone=True), nullable=True)

    # 🔹 Extra Metadata (story/reel share data stored here as JSON)
    message_metadata = Column(JSONB, nullable=True)

    # 🔹 Media (simple inline support)
    media_url  = Column(Text,        nullable=True)
    media_type = Column(String(20),  nullable=True)

    # ✅ Voice message duration (seconds)
    duration_seconds = Column(Integer, nullable=True)

    # 🔹 Timestamp
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # 🔹 Shared Post (post_share message type)
    shared_post_id = Column(Integer, ForeignKey("posts.id", ondelete="SET NULL"), nullable=True)

    # =============================
    # Relationships
    # =============================

    conversation = relationship("Conversation", back_populates="messages")

    reactions = relationship(
        "MessageReaction",
        back_populates="message",
        cascade="all, delete-orphan"
    )

    media_attachments = relationship(
        "MediaAttachment",
        back_populates="message",
        cascade="all, delete-orphan"
    )