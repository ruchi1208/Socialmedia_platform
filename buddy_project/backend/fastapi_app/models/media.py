import uuid
from sqlalchemy import (
    Column, String, Boolean, Integer, SmallInteger,
    Numeric, Text, DateTime, Enum as SAEnum
)
from sqlalchemy.dialects.postgresql import UUID, JSONB, ARRAY
from sqlalchemy.orm import relationship
from sqlalchemy import ForeignKey
from datetime import datetime

from backend.fastapi_app.core.database import Base
from .enums import MediaProcessingStatus, EffectType, OverlayType


# ──────────────────────────────────────────────
# TABLE: audio_tracks
# ──────────────────────────────────────────────
class AudioTrack(Base):
    __tablename__ = "audio_tracks"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )
    title           = Column(String(200), nullable=False)
    artist_name     = Column(String(200), nullable=True)
    audio_url       = Column(Text,        nullable=False)
    cover_url       = Column(Text,        nullable=True)
    duration_seconds = Column(SmallInteger, nullable=True)
    external_id = Column(String(100), nullable=True, unique=True, index=True)
    
    uploaded_by = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True
    )

    is_original = Column(Boolean, nullable=False, default=False)
    is_trending = Column(Boolean, nullable=False, default=False, index=True)
    is_active   = Column(Boolean, nullable=False, default=True)
    use_count   = Column(Integer, nullable=False, default=0)

    created_at  = Column(DateTime, default=datetime.utcnow)

    # relationships
    uploader        = relationship("User",       back_populates="audio_tracks", foreign_keys=[uploaded_by])
    reel_audios     = relationship("ReelAudio",  back_populates="audio_track")
    saved_by_users  = relationship("SavedAudio", back_populates="audio_track")


# ──────────────────────────────────────────────
# TABLE: reel_audio
# ──────────────────────────────────────────────
class ReelAudio(Base):
    __tablename__ = "reel_audio"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )
    reel_id = Column(
        UUID(as_uuid=True),
        ForeignKey("reels.id", ondelete="CASCADE"),
        nullable=False,
        unique=True   # one audio config per reel
    )
    audio_track_id = Column(
        UUID(as_uuid=True),
        ForeignKey("audio_tracks.id", ondelete="SET NULL"),
        nullable=True,
        index=True
    )

    original_volume = Column(Numeric(3, 2), nullable=False, default=1.0)
    music_volume    = Column(Numeric(3, 2), nullable=False, default=0.5)
    audio_start_ms  = Column(Integer,       nullable=False, default=0)
    has_voiceover   = Column(Boolean,       nullable=False, default=False)
    voiceover_url   = Column(Text,          nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)

    # relationships
    reel        = relationship("Reel",       back_populates="audio")
    audio_track = relationship("AudioTrack", back_populates="reel_audios")


# ──────────────────────────────────────────────
# TABLE: ar_effects
# ──────────────────────────────────────────────
class ArEffect(Base):
    __tablename__ = "ar_effects"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )
    name        = Column(String(100),         nullable=False)
    effect_type = Column(SAEnum(EffectType),  nullable=False, default=EffectType.filter)
    preview_url = Column(Text,                nullable=True)
    effect_data = Column(JSONB,               nullable=True)

    creator_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True
    )

    is_trending = Column(Boolean, nullable=False, default=False)
    is_active   = Column(Boolean, nullable=False, default=True)
    use_count   = Column(Integer, nullable=False, default=0)

    created_at = Column(DateTime, default=datetime.utcnow)

    # relationships
    creator = relationship("User", back_populates="ar_effects")


# ──────────────────────────────────────────────
# TABLE: reel_overlays
# ──────────────────────────────────────────────
class ReelOverlay(Base):
    __tablename__ = "reel_overlays"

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

    overlay_type    = Column(SAEnum(OverlayType), nullable=False)
    content         = Column(JSONB,   nullable=True)   # text / sticker / poll data
    position_x      = Column(Numeric(5, 2), nullable=True)
    position_y      = Column(Numeric(5, 2), nullable=True)
    scale           = Column(Numeric(4, 2), nullable=False, default=1.0)
    rotation        = Column(Numeric(5, 2), nullable=False, default=0.0)
    start_sec       = Column(Numeric(5, 2), nullable=True,  default=0)
    end_sec         = Column(Numeric(5, 2), nullable=True)
    style           = Column(JSONB,         nullable=True)  # font, color, animation

    created_at = Column(DateTime, default=datetime.utcnow)

    # relationships
    reel = relationship("Reel", back_populates="overlays")


# ──────────────────────────────────────────────
# TABLE: media_processing_jobs
# ──────────────────────────────────────────────
class MediaProcessingJob(Base):
    __tablename__ = "media_processing_jobs"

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

    status          = Column(SAEnum(MediaProcessingStatus), nullable=False, default=MediaProcessingStatus.pending, index=True)
    resolutions     = Column(ARRAY(Text),  nullable=True,  default=["360p", "720p", "1080p"])
    processed_urls  = Column(JSONB,        nullable=True)   # {"360p": url, "720p": url}
    thumbnail_urls  = Column(JSONB,        nullable=True)
    file_size_bytes = Column(Integer,      nullable=True)
    error_message   = Column(Text,         nullable=True)
    auto_captions   = Column(JSONB,        nullable=True)   # [{start_ms, end_ms, text}]
    retry_count     = Column(SmallInteger, nullable=False,  default=0)

    created_at   = Column(DateTime, default=datetime.utcnow)
    started_at   = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)

    # relationships
    reel = relationship("Reel", back_populates="processing_job")