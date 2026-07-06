# backend/fastapi_app/models/core.py
# ✅ User class REMOVED — already defined in user.py
#    Only Reel + ReelClip here

import uuid
from sqlalchemy import (
    Column, Boolean, Integer, BigInteger,
    Text, SmallInteger, Numeric, DateTime,
    Enum as SAEnum,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy import ForeignKey
from datetime import datetime

from backend.fastapi_app.core.database import Base
from .enums import ReelStatus, VisibilityType


# ──────────────────────────────────────────────
# TABLE: reels
# ──────────────────────────────────────────────
class Reel(Base):
    __tablename__ = "reels"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    caption          = Column(Text,         nullable=True)
    location         = Column(Text,         nullable=True)
    video_url        = Column(Text,         nullable=False)
    thumbnail_url    = Column(Text,         nullable=True)
    duration_seconds = Column(SmallInteger, nullable=True)

    status     = Column(SAEnum(ReelStatus),     nullable=False, default=ReelStatus.draft,   index=True)
    visibility = Column(SAEnum(VisibilityType), nullable=False, default=VisibilityType.public)

    # AR effect
    ar_effect_id = Column(
        UUID(as_uuid=True),
        ForeignKey("ar_effects.id", ondelete="SET NULL"),
        nullable=True,
    )

    # privacy controls
    allow_comments     = Column(Boolean, nullable=False, default=True)
    allow_remix        = Column(Boolean, nullable=False, default=True)
    allow_download     = Column(Boolean, nullable=False, default=True)
    hide_like_count    = Column(Boolean, nullable=False, default=False)
    show_like_count    = Column(Boolean, nullable=False, default=True)
    is_branded_content = Column(Boolean, nullable=False, default=False)

    # cached counters
    likes_count    = Column(Integer,    nullable=False, default=0)
    comments_count = Column(Integer,    nullable=False, default=0)
    shares_count   = Column(Integer,    nullable=False, default=0)
    saves_count    = Column(Integer,    nullable=False, default=0)
    views_count    = Column(BigInteger, nullable=False, default=0)

    # remix / collab
    original_reel_id   = Column(UUID(as_uuid=True), ForeignKey("reels.id",  ondelete="SET NULL"), nullable=True)
    collab_user_id     = Column(UUID(as_uuid=True), ForeignKey("users.id",  ondelete="SET NULL"), nullable=True)
    is_collab_accepted = Column(Boolean, nullable=False, default=False)

    published_at = Column(DateTime, nullable=True, index=True)
    created_at   = Column(DateTime, default=datetime.utcnow)
    updated_at   = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # ── relationships ──────────────────────────────────────────
    user         = relationship("User", back_populates="reels",        foreign_keys=[user_id])
    collab_user  = relationship("User", back_populates="collab_reels", foreign_keys=[collab_user_id])

    original_reel = relationship(
        "Reel", back_populates="remixes",
        remote_side="Reel.id", foreign_keys=[original_reel_id],
    )
    remixes = relationship(
        "Reel", back_populates="original_reel",
        foreign_keys=[original_reel_id],
    )

    clips           = relationship("ReelClip",           back_populates="reel",          cascade="all, delete-orphan")
    audio           = relationship("ReelAudio",          back_populates="reel",          uselist=False, cascade="all, delete-orphan")
    overlays        = relationship("ReelOverlay",        back_populates="reel",          cascade="all, delete-orphan")
    processing_job  = relationship("MediaProcessingJob", back_populates="reel",          uselist=False)
    reactions       = relationship("Reaction",           back_populates="reel",          cascade="all, delete-orphan")
    comments        = relationship("ReelComment",        back_populates="reel",          cascade="all, delete-orphan")
    saves           = relationship("Save",               back_populates="reel",          cascade="all, delete-orphan")
    hashtags        = relationship("ReelHashtag",        back_populates="reel",          cascade="all, delete-orphan")
    mentions        = relationship("Mention",            back_populates="reel",          foreign_keys="[Mention.reel_id]")
    product_tags    = relationship("ReelProductTag",     back_populates="reel",          cascade="all, delete-orphan")
    branded_content = relationship("BrandedContent",     back_populates="reel",          uselist=False)
    views           = relationship("ReelView",           back_populates="reel",          cascade="all, delete-orphan")
    analytics_daily = relationship("ReelAnalyticsDaily", back_populates="reel",          cascade="all, delete-orphan")
    affiliate_links = relationship("AffiliateLink",      back_populates="reel",          cascade="all, delete-orphan")
    earnings        = relationship("CreatorEarning",     back_populates="reel")


# ──────────────────────────────────────────────
# TABLE: reel_clips
# ──────────────────────────────────────────────
class ReelClip(Base):
    __tablename__ = "reel_clips"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    reel_id = Column(
        UUID(as_uuid=True),
        ForeignKey("reels.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    clip_url    = Column(Text,          nullable=False)
    order_index = Column(SmallInteger,  nullable=False)
    start_ms    = Column(Integer,       nullable=True, default=0)
    end_ms      = Column(Integer,       nullable=True)
    speed       = Column(Numeric(3, 1), nullable=False, default=1.0)

    created_at = Column(DateTime, default=datetime.utcnow)

    reel = relationship("Reel", back_populates="clips")