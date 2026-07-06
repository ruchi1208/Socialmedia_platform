import uuid
from sqlalchemy import Column, Integer, String, Boolean, Date, ForeignKey, Text
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import UUID
from backend.fastapi_app.core.database import Base


class Profile(Base):
    __tablename__ = "profiles"

    id = Column(Integer, primary_key=True, index=True)

    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id"),
        unique=True,
        nullable=False
    )

    # ── Basic Info ────────────────────────────────────────────
    avatar        = Column(String)
    full_name     = Column(String)
    username      = Column(String)
    email         = Column(String)
    bio           = Column(Text)
    website       = Column(String)
    interests     = Column(String)
    date_of_birth = Column(Date)
    gender        = Column(String)
    phone         = Column(String)          # NEW
    birthday      = Column(String)          # NEW - string format "YYYY-MM-DD"

    # ── Social Links ──────────────────────────────────────────
    social_facebook  = Column(String)
    social_instagram = Column(String)
    social_twitter   = Column(String)
    social_linkedin  = Column(String)

    # ── Privacy ───────────────────────────────────────────────
    is_private        = Column(Boolean, default=False)
    show_activity     = Column(Boolean, default=True)
    allow_tags        = Column(Boolean, default=True)
    hide_like_count   = Column(Boolean, default=False)
    allow_comments    = Column(Boolean, default=True)   # NEW
    allow_story_share = Column(Boolean, default=True)   # NEW
    allow_reel_remix  = Column(Boolean, default=True)   # NEW
    sensitive_filter  = Column(Boolean, default=False)  # NEW
    location_sharing  = Column(Boolean, default=False)  # NEW
    meta_data_share   = Column(Boolean, default=False)  # NEW
    hidden_words      = Column(String)                  # NEW - comma separated
    msg_control       = Column(String, default="everyone")  # NEW - everyone/following/nobody

    # ── Notifications ─────────────────────────────────────────
    notif_likes           = Column(Boolean, default=True)
    notif_comments        = Column(Boolean, default=True)
    notif_comment_likes   = Column(Boolean, default=True)
    notif_follow_requests = Column(Boolean, default=True)
    notif_new_followers   = Column(Boolean, default=True)
    notif_dms             = Column(Boolean, default=True)
    notif_mentions        = Column(Boolean, default=True)
    notif_reminders       = Column(Boolean, default=False)  # NEW
    notif_live            = Column(Boolean, default=True)   # NEW
    notif_email           = Column(Boolean, default=True)   # NEW
    notif_pause_all       = Column(Boolean, default=False)  # NEW

    # ── Accessibility ─────────────────────────────────────────
    display_theme  = Column(String, default="system")   # NEW - system/light/dark
    font_size      = Column(String, default="medium")   # NEW - small/medium/large/xlarge
    screen_reader  = Column(Boolean, default=False)     # NEW
    auto_captions  = Column(Boolean, default=False)     # NEW
    reduce_motion  = Column(Boolean, default=False)     # NEW
    high_contrast  = Column(Boolean, default=False)     # NEW

    # ── Language ──────────────────────────────────────────────
    language = Column(String, default="English")        # NEW

    # ── Ads ───────────────────────────────────────────────────
    ad_meta_data       = Column(Boolean, default=True)  # NEW
    ad_advertiser_data = Column(Boolean, default=True)  # NEW
    ad_social_actions  = Column(Boolean, default=True)  # NEW
    ad_removed_topics  = Column(String)                 # NEW - comma separated

    # ── Data & Privacy ────────────────────────────────────────
    data_research_share = Column(Boolean, default=False)  # NEW
    data_off_platform   = Column(Boolean, default=False)  # NEW

    # ── Security ──────────────────────────────────────────────
    tfa_method   = Column(String, default="none")       # NEW - none/app/sms/whatsapp
    saved_login  = Column(Boolean, default=True)        # NEW
    login_alerts = Column(Boolean, default=True)        # NEW

    # ── Activity ──────────────────────────────────────────────
    daily_time_limit = Column(String, default="")       # NEW - ""/15/30/60/120/180

    # ── Supervision ───────────────────────────────────────────
    supervision_enabled = Column(Boolean, default=False)  # NEW

    # ── Relationship ──────────────────────────────────────────
    user = relationship("User", back_populates="profile")