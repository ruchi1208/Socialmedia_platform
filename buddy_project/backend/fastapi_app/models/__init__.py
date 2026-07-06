# backend/fastapi_app/models/__init__.py

# ──────────────────────────────────────────────────────────────
# ENUMS
# ──────────────────────────────────────────────────────────────
from .enums import (
    ReelStatus,
    VisibilityType,
    MediaProcessingStatus,
    ReactionType,
    ReportReason,
    NotificationType,
    FollowStatus,
    EarningType,
    EarningStatus,
    OverlayType,
    EffectType,
    ViewSource,
    DeviceType,
    ReportStatus,
)

# ──────────────────────────────────────────────────────────────
# EXISTING MODELS  (purana — unchanged)
# ──────────────────────────────────────────────────────────────
from .user                 import User
from .profile              import Profile
from .posts                import Post
from .follow               import Follow
from .comments             import Comment
from .notification         import Notification
from .messages             import Message
from .message_deletion     import MessageDeletion
from .conversations        import Conversation
from .conversation_members import ConversationMember
from .media_attachments    import MediaAttachment
from .message_reactions    import MessageReaction
from .message_reads        import MessageRead
from .starred_messages     import StarredMessage
from .typing_indicators    import TypingIndicator
from .otp                  import OTP
from .stories              import Story, StoryView, StoryReaction

# ──────────────────────────────────────────────────────────────
# REEL SYSTEM — NEW MODELS
# ──────────────────────────────────────────────────────────────

# Core Reel
from .core import (
    Reel,
    ReelClip,
)

# Media
from .media import (
    AudioTrack,
    ReelAudio,
    ArEffect,
    ReelOverlay,
    MediaProcessingJob,
)

# Social  ✅ ReelComment + ReelCommentLike (renamed — no conflict)
from .social import (
    CloseFriend,        # table: reel_close_friends
    Reaction,           # table: reel_reactions
    ReelComment,        # table: reel_comments
    ReelCommentLike,    # table: reel_comment_likes
    SaveCollection,     # table: save_collections
    Save,               # table: reel_saves
)

# Discovery
from .discovery import (
    Hashtag,
    ReelHashtag,
    Mention,
)

# Creator / Monetization
from .creator import (
    Product,
    ReelProductTag,
    AffiliateLink,
    BrandedContent,
    CreatorEarning,
)

# Analytics & Safety
from .analytics_safety import (
    ReelView,
    ReelAnalyticsDaily,
    UserBlock,
    Report,
    SavedAudio,
)


# ──────────────────────────────────────────────────────────────
# __all__
# ──────────────────────────────────────────────────────────────
__all__ = [
    # Enums
    "ReelStatus", "VisibilityType", "MediaProcessingStatus",
    "ReactionType", "ReportReason", "NotificationType",
    "FollowStatus", "EarningType", "EarningStatus",
    "OverlayType", "EffectType", "ViewSource", "DeviceType",
    "ReportStatus",

    # Existing Models
    "User", "Profile", "Post", "Follow", "Comment", "Notification",
    "Message", "MessageDeletion", "Conversation", "ConversationMember",
    "MediaAttachment", "MessageReaction", "MessageRead",
    "StarredMessage", "TypingIndicator", "OTP",
    "Story", "StoryView", "StoryReaction",

    # Reel Core
    "Reel", "ReelClip",

    # Reel Media
    "AudioTrack", "ReelAudio", "ArEffect", "ReelOverlay", "MediaProcessingJob",

    # Reel Social
    "CloseFriend", "Reaction", "ReelComment", "ReelCommentLike",
    "SaveCollection", "Save",

    # Discovery
    "Hashtag", "ReelHashtag", "Mention",

    # Creator
    "Product", "ReelProductTag", "AffiliateLink", "BrandedContent", "CreatorEarning",

    # Analytics & Safety
    "ReelView", "ReelAnalyticsDaily", "UserBlock", "Report", "SavedAudio",
]