# backend/fastapi_app/models/user.py

import uuid
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import UUID
from backend.fastapi_app.core.database import Base
from .follow import Follow
from sqlalchemy import Column, String, Boolean, DateTime
from datetime import datetime, timezone


class User(Base):
    __tablename__ = "users"

    id       = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    username = Column(String, unique=True, nullable=False)
    email    = Column(String, unique=True, nullable=False)
    password = Column(String, nullable=False)
    is_admin = Column(Boolean, default=False, nullable=False)
    is_verified = Column(Boolean, default=False)
    is_deactivated = Column(Boolean, default=False)
    deactivated_at = Column(DateTime(timezone=True), nullable=True)
    reactivate_at  = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    # ── Profile ───────────────────────────────────────────────
    profile = relationship("Profile", back_populates="user", uselist=False)

    # ── Posts ─────────────────────────────────────────────────
    posts       = relationship("Post", back_populates="author", cascade="all, delete-orphan")
    comments    = relationship("Comment", back_populates="user", cascade="all, delete-orphan")
    liked_posts = relationship("Post", secondary="post_likes", back_populates="likes")

    # ── Stories ───────────────────────────────────────────────
    stories = relationship("Story", back_populates="author", cascade="all, delete-orphan")

    # ── Follow / Followers ────────────────────────────────────
    following = relationship(
        "Follow", foreign_keys="[Follow.follower_id]",
        back_populates="follower_user", cascade="all, delete-orphan",
    )
    followers = relationship(
        "Follow", foreign_keys="[Follow.following_id]",
        back_populates="following_user", cascade="all, delete-orphan",
    )
    following_users = relationship(
        "User", secondary="follows",
        primaryjoin=id == Follow.follower_id,
        secondaryjoin=id == Follow.following_id,
        viewonly=True,
    )
    followers_users = relationship(
        "User", secondary="follows",
        primaryjoin=id == Follow.following_id,
        secondaryjoin=id == Follow.follower_id,
        viewonly=True,
    )

    # ── Notifications ─────────────────────────────────────────
    received_notifications = relationship(
        "Notification", foreign_keys="[Notification.receiver_id]", back_populates="receiver"
    )
    sent_notifications = relationship(
        "Notification", foreign_keys="[Notification.sender_id]", back_populates="sender"
    )

    # ── Story Mentions ────────────────────────────────────────
    story_mentions_received = relationship(
        "StoryMention", foreign_keys="[StoryMention.mentioned_user_id]",
        back_populates="mentioned_user", cascade="all, delete-orphan",
    )
    story_mentions_sent = relationship(
        "StoryMention", foreign_keys="[StoryMention.author_id]",
        back_populates="author", cascade="all, delete-orphan",
    )

    # ── Reels ─────────────────────────────────────────────────
    reels = relationship(
        "Reel", foreign_keys="[Reel.user_id]",
        back_populates="user", cascade="all, delete-orphan",
    )
    collab_reels = relationship(
        "Reel", foreign_keys="[Reel.collab_user_id]",
        back_populates="collab_user",
    )

    # ── Reel Social ───────────────────────────────────────────
    reactions        = relationship("Reaction",      back_populates="user", cascade="all, delete-orphan")
    saves            = relationship("Save",          back_populates="user", cascade="all, delete-orphan")
    save_collections = relationship("SaveCollection", back_populates="user", cascade="all, delete-orphan")
    close_friends_list = relationship(
        "CloseFriend", foreign_keys="[CloseFriend.user_id]",
        back_populates="owner", cascade="all, delete-orphan",
    )

    # ── Audio ─────────────────────────────────────────────────
    audio_tracks = relationship(
        "AudioTrack", foreign_keys="[AudioTrack.uploaded_by]",
        back_populates="uploader",
    )
    saved_audios = relationship("SavedAudio", back_populates="user", cascade="all, delete-orphan")

    # ── AR Effects ────────────────────────────────────────────
    ar_effects = relationship("ArEffect", back_populates="creator")

    # ── Creator / Monetization ────────────────────────────────
    products = relationship("Product",        back_populates="seller", cascade="all, delete-orphan")
    earnings = relationship("CreatorEarning", back_populates="user",   cascade="all, delete-orphan")

    # ── Safety ────────────────────────────────────────────────
    blocks_made  = relationship(
        "UserBlock", foreign_keys="[UserBlock.blocker_id]",
        back_populates="blocker", cascade="all, delete-orphan",
    )
    reports_made = relationship(
        "Report", foreign_keys="[Report.reporter_id]",
        back_populates="reporter",
    )
    saved_posts = relationship("SavedPost", back_populates="user", cascade="all, delete")
    username_history = relationship("UsernameHistory", back_populates="user", cascade="all, delete-orphan")
    muted_users      = relationship("MutedUser", foreign_keys="[MutedUser.muter_id]", back_populates="muter", cascade="all, delete-orphan")
    muted_by_users   = relationship("MutedUser", foreign_keys="[MutedUser.muted_id]", back_populates="muted")
    login_sessions   = relationship("LoginSession", back_populates="user", cascade="all, delete-orphan")