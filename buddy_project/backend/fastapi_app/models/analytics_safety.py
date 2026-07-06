import uuid
from sqlalchemy import (
    Column, String, Boolean, Integer, BigInteger, SmallInteger,
    Numeric, Text, DateTime, Date, Enum as SAEnum, CheckConstraint
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy import ForeignKey
from datetime import datetime

from backend.fastapi_app.core.database import Base
from .enums import ViewSource, DeviceType, ReportReason, ReportStatus


# ──────────────────────────────────────────────
# TABLE: reel_views
# ──────────────────────────────────────────────
class ReelView(Base):
    __tablename__ = "reel_views"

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
    viewer_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,    # NULL = anonymous viewer
        index=True
    )

    watch_duration_ms   = Column(Integer,              nullable=True)
    completion_rate     = Column(Numeric(4, 3),        nullable=True)  # 0.000 – 1.000
    source              = Column(SAEnum(ViewSource),   nullable=True)
    is_follower         = Column(Boolean,              nullable=True)
    device_type         = Column(SAEnum(DeviceType),   nullable=True)
    country_code        = Column(String(2),            nullable=True)

    viewed_at = Column(DateTime, default=datetime.utcnow, index=True)

    # relationships
    reel   = relationship("Reel", back_populates="views")
    viewer = relationship("User", foreign_keys=[viewer_id])


# ──────────────────────────────────────────────
# TABLE: reel_analytics_daily
# ──────────────────────────────────────────────
class ReelAnalyticsDaily(Base):
    __tablename__ = "reel_analytics_daily"

    reel_id = Column(
        UUID(as_uuid=True),
        ForeignKey("reels.id", ondelete="CASCADE"),
        primary_key=True
    )
    date = Column(
        Date,
        primary_key=True   # composite PK: reel_id + date
    )

    views               = Column(Integer,       nullable=False, default=0)
    reach               = Column(Integer,       nullable=False, default=0)
    likes               = Column(Integer,       nullable=False, default=0)
    comments            = Column(Integer,       nullable=False, default=0)
    shares              = Column(Integer,       nullable=False, default=0)
    saves               = Column(Integer,       nullable=False, default=0)
    profile_visits      = Column(Integer,       nullable=False, default=0)
    avg_watch_pct       = Column(Numeric(5, 2), nullable=True)
    follower_views      = Column(Integer,       nullable=False, default=0)
    non_follower_views  = Column(Integer,       nullable=False, default=0)

    # relationships
    reel = relationship("Reel", back_populates="analytics_daily")


# ──────────────────────────────────────────────
# TABLE: user_blocks
# ──────────────────────────────────────────────
class UserBlock(Base):
    __tablename__ = "user_blocks"
    __table_args__ = (
        CheckConstraint("blocker_id != blocked_id", name="ck_no_self_block"),
    )

    blocker_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True
    )
    blocked_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
        index=True
    )
    created_at = Column(DateTime, default=datetime.utcnow)

    # relationships
    blocker = relationship("User", back_populates="blocks_made", foreign_keys=[blocker_id])
    blocked = relationship("User",                               foreign_keys=[blocked_id])


# ──────────────────────────────────────────────
# TABLE: reports
# ──────────────────────────────────────────────
class Report(Base):
    __tablename__ = "reports"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )
    reporter_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    reel_id = Column(
        UUID(as_uuid=True),
        ForeignKey("reels.id", ondelete="CASCADE"),
        nullable=True
    )
    reported_user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True
    )
    comment_id = Column(
        Integer,
        ForeignKey("comments.id", ondelete="CASCADE"),
        nullable=True
    )

    reason      = Column(SAEnum(ReportReason),  nullable=False)
    description = Column(Text,                  nullable=True)
    status      = Column(SAEnum(ReportStatus),  nullable=False, default=ReportStatus.pending)
    reviewed_at = Column(DateTime,              nullable=True)
    created_at  = Column(DateTime,              default=datetime.utcnow)

    # relationships
    reporter      = relationship("User", back_populates="reports_made", foreign_keys=[reporter_id])
    reported_user = relationship("User",                                foreign_keys=[reported_user_id])


# ──────────────────────────────────────────────
# TABLE: saved_audio
# ──────────────────────────────────────────────
class SavedAudio(Base):
    __tablename__ = "saved_audio"

    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True
    )
    audio_track_id = Column(
        UUID(as_uuid=True),
        ForeignKey("audio_tracks.id", ondelete="CASCADE"),
        primary_key=True,
        index=True
    )
    saved_at = Column(DateTime, default=datetime.utcnow)

    # relationships
    user        = relationship("User",       back_populates="saved_audios")
    audio_track = relationship("AudioTrack", back_populates="saved_by_users")
