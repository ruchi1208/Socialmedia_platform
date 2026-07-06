import uuid
from sqlalchemy import (
    Column, String, Boolean, BigInteger, Integer,
    Text, DateTime, CheckConstraint
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy import ForeignKey
from datetime import datetime

from backend.fastapi_app.core.database import Base


# ----------------------------------------------
# TABLE: hashtags
# ----------------------------------------------
class Hashtag(Base):
    __tablename__ = "hashtags"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tag         = Column(String(100), nullable=False, unique=True, index=True)
    use_count   = Column(BigInteger,  nullable=False, default=0)
    is_trending = Column(Boolean,     nullable=False, default=False, index=True)
    created_at  = Column(DateTime,    default=datetime.utcnow)

    reel_hashtags = relationship("ReelHashtag", back_populates="hashtag", cascade="all, delete-orphan")


# ----------------------------------------------
# TABLE: reel_hashtags  (Junction)
# ----------------------------------------------
class ReelHashtag(Base):
    __tablename__ = "reel_hashtags"

    reel_id    = Column(UUID(as_uuid=True), ForeignKey("reels.id",    ondelete="CASCADE"), primary_key=True)
    hashtag_id = Column(UUID(as_uuid=True), ForeignKey("hashtags.id", ondelete="CASCADE"), primary_key=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    reel    = relationship("Reel",    back_populates="hashtags")
    hashtag = relationship("Hashtag", back_populates="reel_hashtags")


# ----------------------------------------------
# TABLE: mentions
# ----------------------------------------------
class Mention(Base):
    __tablename__ = "mentions"
    __table_args__ = (
        CheckConstraint(
            "(reel_id IS NOT NULL AND comment_id IS NULL) OR "
            "(reel_id IS NULL AND comment_id IS NOT NULL)",
            name="ck_mention_source"
        ),
    )

    id                = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    reel_id           = Column(UUID(as_uuid=True), ForeignKey("reels.id",    ondelete="CASCADE"), nullable=True,  index=True)
    comment_id        = Column(Integer,            ForeignKey("comments.id", ondelete="CASCADE"), nullable=True,  index=True)
    mentioned_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id",   ondelete="CASCADE"), nullable=False, index=True)
    created_at        = Column(DateTime, default=datetime.utcnow)

    reel           = relationship("Reel",    back_populates="mentions", foreign_keys=[reel_id])
    # AFTER
    comment = relationship("Comment", backref="mentions", foreign_keys=[comment_id])
    mentioned_user = relationship("User",    foreign_keys=[mentioned_user_id])
