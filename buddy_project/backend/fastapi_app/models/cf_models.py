# backend/fastapi_app/models/cf_models.py

from sqlalchemy import Column, Integer, Boolean, String, Text, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from datetime import datetime
import uuid

from backend.fastapi_app.core.database import Base


# ── 1. Privacy Settings (per user) ───────────────────────────────────────────

class PrivacySettings(Base):
    __tablename__ = "privacy_settings"

    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)

    close_friends_see_active_status = Column(Boolean, default=True)
    close_friends_see_read_receipts = Column(Boolean, default=True)
    notify_me_when_added            = Column(Boolean, default=False)
    max_close_friends_limit         = Column(Integer, default=50)
    auto_add_close_friend_on_dm     = Column(Boolean, default=False)


# ── 2. Mood Status (CF-only live mood) ───────────────────────────────────────

class MoodStatus(Base):
    __tablename__ = "mood_statuses"

    id         = Column(Integer, primary_key=True, autoincrement=True)
    user_id    = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    mood       = Column(String(20), nullable=False)
    note       = Column(String(80), nullable=True)
    set_at     = Column(DateTime, default=datetime.utcnow)
    expires_at = Column(DateTime, nullable=False)


# ── 3. Exclusive CF Chats ─────────────────────────────────────────────────────

class Chat(Base):
    __tablename__ = "chats"

    id                    = Column(Integer, primary_key=True, autoincrement=True)
    name                  = Column(String(50), nullable=False)
    creator_id            = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    is_close_friends_only = Column(Boolean, default=True)
    created_at            = Column(DateTime, default=datetime.utcnow)

    # FIX: lazy="dynamic" SQLAlchemy 2.x ma removed — "select" use karo
    members  = relationship("ChatMember",  back_populates="chat", lazy="select")
    messages = relationship("ChatMessage", back_populates="chat", lazy="select")


class ChatMember(Base):
    __tablename__ = "chat_members"

    chat_id   = Column(Integer, ForeignKey("chats.id", ondelete="CASCADE"), primary_key=True)
    user_id   = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    joined_at = Column(DateTime, default=datetime.utcnow)

    chat = relationship("Chat", back_populates="members")


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id         = Column(Integer, primary_key=True, autoincrement=True)
    chat_id    = Column(Integer, ForeignKey("chats.id", ondelete="CASCADE"), nullable=False)
    sender_id  = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    content    = Column(Text, nullable=False)
    reply_to   = Column(Integer, ForeignKey("chat_messages.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    chat = relationship("Chat", back_populates="messages")


# ── 4. Notification ───────────────────────────────────────────────────────────

class Notification(Base):
    __tablename__ = "notifications"

    id           = Column(Integer, primary_key=True, autoincrement=True)
    to_user_id   = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    from_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    notif_type   = Column("type", String(60), nullable=False)
    message      = Column(String(300), nullable=False)
    is_priority  = Column(Boolean, default=False)
    is_read      = Column(Boolean, default=False)
    created_at   = Column(DateTime, default=datetime.utcnow)