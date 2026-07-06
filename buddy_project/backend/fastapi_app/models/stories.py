# backend/fastapi_app/models/stories.py

import uuid
from sqlalchemy import (
    Column,
    Integer,
    String,
    Text,
    ForeignKey,
    DateTime,
    Boolean,
    JSON,
    Enum as SAEnum,
    UniqueConstraint,
    Index,
)
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import UUID
from backend.fastapi_app.core.database import Base
import enum
from datetime import datetime, timedelta, timezone


class StoryPrivacy(str, enum.Enum):
    PUBLIC = "PUBLIC"
    CLOSE_FRIENDS = "CLOSE_FRIENDS"
    PRIVATE = "PRIVATE"


class Story(Base):
    __tablename__ = "stories"

    id = Column(Integer, primary_key=True, index=True)
    author_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    media_url = Column(String(500), nullable=False)
    media_type = Column(String(20), default="image")
    caption = Column(Text, nullable=True)

    privacy = Column(
        SAEnum(StoryPrivacy, name="storyprivacy"),
        default=StoryPrivacy.PUBLIC,
        nullable=False,
    )
    is_archived = Column(Boolean, default=False)
    overlays = Column(JSON, default=list)

    music_url = Column(String(500), nullable=True)
    music_title = Column(String(200), nullable=True)
    music_artist = Column(String(200), nullable=True)

    is_highlight = Column(Boolean, default=False)
    highlight_name = Column(String(100), nullable=True)
    highlight_cover = Column(String(500), nullable=True)

    created_at = Column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    expires_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc) + timedelta(hours=24),
    )
    repost_of_id = Column(
    Integer, 
    ForeignKey("stories.id", ondelete="SET NULL"), 
    nullable=True
)
    repost_of = relationship("Story", remote_side="Story.id", foreign_keys=[repost_of_id])

    # Relationships
    author = relationship("User", back_populates="stories")
    views = relationship("StoryView", back_populates="story", cascade="all, delete-orphan")
    reactions = relationship("StoryReaction", back_populates="story", cascade="all, delete-orphan")
    hidden_from = relationship("StoryHide", back_populates="story", cascade="all, delete-orphan")
    poll_votes = relationship("StoryPollVote", back_populates="story", cascade="all, delete-orphan")
    quiz_answers = relationship("StoryQuizAnswer", back_populates="story", cascade="all, delete-orphan")
    question_replies = relationship("StoryQuestionReply", back_populates="story", cascade="all, delete-orphan")
    # ✅ NEW
    mentions = relationship("StoryMention", back_populates="story", cascade="all, delete-orphan")


class StoryView(Base):
    __tablename__ = "story_views"

    id = Column(Integer, primary_key=True, index=True)
    story_id = Column(Integer, ForeignKey("stories.id", ondelete="CASCADE"), nullable=False)
    viewer_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    viewed_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    story = relationship("Story", back_populates="views")
    viewer = relationship("User")


class StoryReaction(Base):
    __tablename__ = "story_reactions"

    id = Column(Integer, primary_key=True, index=True)
    story_id = Column(Integer, ForeignKey("stories.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    emoji = Column(String(10), nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    story = relationship("Story", back_populates="reactions")
    user = relationship("User")


class StoryHide(Base):
    __tablename__ = "story_hides"

    id = Column(Integer, primary_key=True, index=True)
    story_id = Column(Integer, ForeignKey("stories.id", ondelete="CASCADE"), nullable=False)
    hidden_from_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)

    story = relationship("Story", back_populates="hidden_from")
    user = relationship("User", foreign_keys=[hidden_from_user_id])


class StoryReport(Base):
    __tablename__ = "story_reports"

    id = Column(Integer, primary_key=True, index=True)
    story_id = Column(Integer, ForeignKey("stories.id", ondelete="SET NULL"), nullable=True)
    reporter_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    reason = Column(String(200), nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    reporter = relationship("User")


# class StoryCloseFriend(Base):
#     __tablename__ = "close_friends"

#     id = Column(Integer, primary_key=True, index=True)
#     user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
#     friend_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)

#     user = relationship("User", foreign_keys=[user_id])
#     friend = relationship("User", foreign_keys=[friend_id])


class StoryHighlight(Base):
    __tablename__ = "story_highlights"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(100), nullable=False)
    cover_url = Column(String(500), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    user = relationship("User")
    stories = relationship("StoryHighlightItem", back_populates="highlight", cascade="all, delete-orphan")


class StoryHighlightItem(Base):
    __tablename__ = "story_highlight_items"

    id = Column(Integer, primary_key=True, index=True)
    highlight_id = Column(Integer, ForeignKey("story_highlights.id", ondelete="CASCADE"), nullable=False)
    story_id = Column(Integer, ForeignKey("stories.id", ondelete="CASCADE"), nullable=False)
    added_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    highlight = relationship("StoryHighlight", back_populates="stories")
    story = relationship("Story")


class StoryPollVote(Base):
    __tablename__ = "story_poll_votes"

    id = Column(Integer, primary_key=True, index=True)
    story_id = Column(Integer, ForeignKey("stories.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    option_index = Column(Integer, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    story = relationship("Story", back_populates="poll_votes")
    user = relationship("User")


class StoryQuizAnswer(Base):
    __tablename__ = "story_quiz_answers"

    id = Column(Integer, primary_key=True, index=True)
    story_id = Column(Integer, ForeignKey("stories.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    option_index = Column(Integer, nullable=False)
    is_correct = Column(Boolean, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    story = relationship("Story", back_populates="quiz_answers")
    user = relationship("User")


class StoryQuestionReply(Base):
    __tablename__ = "story_question_replies"

    id = Column(Integer, primary_key=True, index=True)
    story_id = Column(Integer, ForeignKey("stories.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    reply_text = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    story = relationship("Story", back_populates="question_replies")
    user = relationship("User")


# ══════════════════════════════════════════════════════════════════════════════
# ✅ NEW: StoryMention — Instagram-style mention request + accept/decline flow
# ══════════════════════════════════════════════════════════════════════════════
class StoryMention(Base):
    """
    Flow:
      1. Author posts story with @username overlay
         → row created (status='pending')
         → Notification (type='mention_request') sent to mentioned user
      2. Mentioned user accepts
         → status='accepted', accepted_at set
         → overlay visible publicly on story
      3. Mentioned user declines
         → status='declined'
         → overlay hidden from public feed
    """

    __tablename__ = "story_mentions"

    id                = Column(Integer, primary_key=True, index=True)
    story_id          = Column(Integer,            ForeignKey("stories.id", ondelete="CASCADE"), nullable=False)
    author_id         = Column(UUID(as_uuid=True), ForeignKey("users.id",  ondelete="CASCADE"), nullable=False)
    mentioned_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id",  ondelete="CASCADE"), nullable=False)

    # pending | accepted | declined
    status      = Column(String(20), default="pending", nullable=False)
    created_at  = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    accepted_at = Column(DateTime(timezone=True), nullable=True)

    # Relationships
    story          = relationship("Story", back_populates="mentions")
    author         = relationship("User", foreign_keys=[author_id],         back_populates="story_mentions_sent")
    mentioned_user = relationship("User", foreign_keys=[mentioned_user_id], back_populates="story_mentions_received")

    __table_args__ = (
        UniqueConstraint("story_id", "mentioned_user_id", name="uq_story_mention"),
        Index("ix_story_mentions_user_status", "mentioned_user_id", "status"),
        Index("ix_story_mentions_story_id",    "story_id"),
    )
