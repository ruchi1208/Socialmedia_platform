# backend/fastapi_app/models/social.py
# ✅ Follow     → REMOVED (already in follow.py     → __tablename__ = "follows")
# ✅ Comment    → REMOVED (already in comments.py   → __tablename__ = "comments")
# ✅ CommentLike → REMOVED (already using existing  → __tablename__ = "comment_likes" conflict)
# ✅ Only REEL-specific new models kept here

import uuid
from sqlalchemy import (
    Column, Boolean, Integer, Text, DateTime,
    Enum as SAEnum, UniqueConstraint, CheckConstraint,
    String,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy import ForeignKey
from datetime import datetime

from backend.fastapi_app.core.database import Base
from .enums import ReactionType


# ──────────────────────────────────────────────
# TABLE: reel_close_friends
# Renamed to avoid any future conflict
# ──────────────────────────────────────────────
class CloseFriend(Base):
    __tablename__ = "close_friends"
    __table_args__ = (
        CheckConstraint("user_id != friend_id", name="ck_no_self_close_friend"),
        {'extend_existing': True},  # ← dict as last element in tuple
    )

    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True
    )
    friend_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True
    )
    created_at = Column(DateTime, default=datetime.utcnow)

    # relationships
    owner  = relationship("User", back_populates="close_friends_list", foreign_keys=[user_id])
    friend = relationship("User",                                       foreign_keys=[friend_id])


# ──────────────────────────────────────────────
# TABLE: reel_reactions
# Renamed — "reactions" could conflict with post reactions
# ──────────────────────────────────────────────
class Reaction(Base):
    __tablename__ = "reel_reactions"
    __table_args__ = (
        UniqueConstraint("user_id", "reel_id", name="uq_reel_reaction_per_user"),
    )

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    reel_id = Column(
        UUID(as_uuid=True),
        ForeignKey("reels.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    reaction_type = Column(SAEnum(ReactionType), nullable=False, default=ReactionType.like)
    created_at    = Column(DateTime, default=datetime.utcnow)

    # relationships
    user = relationship("User", back_populates="reactions")
    reel = relationship("Reel", back_populates="reactions")


# ──────────────────────────────────────────────
# TABLE: reel_comments
# Renamed — "comments" already exists in comments.py
# ──────────────────────────────────────────────
class ReelComment(Base):
    __tablename__ = "reel_comments"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )
    reel_id = Column(
        UUID(as_uuid=True),
        ForeignKey("reels.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    parent_comment_id = Column(
        UUID(as_uuid=True),
        ForeignKey("reel_comments.id", ondelete="CASCADE"),
        nullable=True,
        index=True
    )

    content     = Column(Text,    nullable=False)
    likes_count = Column(Integer, nullable=False, default=0)
    is_deleted  = Column(Boolean, nullable=False, default=False)
    is_pinned   = Column(Boolean, nullable=False, default=False)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # relationships
    user    = relationship("User", foreign_keys=[user_id])
    reel    = relationship("Reel", back_populates="comments")
    replies = relationship(
        "ReelComment",
        back_populates="parent",
        foreign_keys=[parent_comment_id],
        cascade="all, delete-orphan"
    )
    parent = relationship(
        "ReelComment",
        back_populates="replies",
        remote_side="ReelComment.id",
        foreign_keys=[parent_comment_id]
    )
    likes = relationship(
        "ReelCommentLike",
        back_populates="comment",
        cascade="all, delete-orphan"
    )


# ──────────────────────────────────────────────
# TABLE: reel_comment_likes
# Renamed to avoid conflict with existing comment_likes
# ──────────────────────────────────────────────
class ReelCommentLike(Base):
    __tablename__ = "reel_comment_likes"

    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True
    )
    comment_id = Column(
        UUID(as_uuid=True),
        ForeignKey("reel_comments.id", ondelete="CASCADE"),
        primary_key=True
    )
    created_at = Column(DateTime, default=datetime.utcnow)

    # relationships
    user    = relationship("User")
    comment = relationship("ReelComment", back_populates="likes")


# ──────────────────────────────────────────────
# TABLE: save_collections
# ──────────────────────────────────────────────
class SaveCollection(Base):
    __tablename__ = "save_collections"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    name       = Column(Text,    nullable=False)
    cover_url  = Column(Text,    nullable=True)
    is_private = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    # relationships
    user  = relationship("User", back_populates="save_collections")
    saves = relationship("Save", back_populates="collection")


# ──────────────────────────────────────────────
# TABLE: reel_saves
# Renamed to avoid any future conflict
# ──────────────────────────────────────────────
class Save(Base):
    __tablename__ = "reel_saves"
    __table_args__ = (
        UniqueConstraint("user_id", "reel_id", name="uq_reel_save_per_user"),
    )

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    reel_id = Column(
        UUID(as_uuid=True),
        ForeignKey("reels.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    collection_id = Column(
        UUID(as_uuid=True),
        ForeignKey("save_collections.id", ondelete="SET NULL"),
        nullable=True
    )

    created_at = Column(DateTime, default=datetime.utcnow)

    # relationships
    user       = relationship("User",           back_populates="saves")
    reel       = relationship("Reel",           back_populates="saves")
    collection = relationship("SaveCollection", back_populates="saves")