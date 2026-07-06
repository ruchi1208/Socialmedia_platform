import enum


class ReelStatus(str, enum.Enum):
    draft = "draft"
    processing = "processing"
    published = "published"
    archived = "archived"
    deleted = "deleted"


class VisibilityType(str, enum.Enum):
    public = "public"
    followers = "followers"
    close_friends = "close_friends"
    private = "private"


class MediaProcessingStatus(str, enum.Enum):
    pending = "pending"
    transcoding = "transcoding"
    ready = "ready"
    failed = "failed"


class ReactionType(str, enum.Enum):
    like = "like"
    love = "love"
    haha = "haha"
    wow = "wow"
    sad = "sad"
    angry = "angry"


class ReportReason(str, enum.Enum):
    spam = "spam"
    hate_speech = "hate_speech"
    violence = "violence"
    nudity = "nudity"
    false_info = "false_info"
    other = "other"


class NotificationType(str, enum.Enum):
    like = "like"
    comment = "comment"
    follow = "follow"
    mention = "mention"
    remix = "remix"
    collab = "collab"
    product_tag = "product_tag"
    comment_like = "comment_like"


class FollowStatus(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"


class EarningType(str, enum.Enum):
    reels_play_bonus = "reels_play_bonus"
    branded_content = "branded_content"
    affiliate = "affiliate"
    subscription = "subscription"


class EarningStatus(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    paid = "paid"
    rejected = "rejected"


class OverlayType(str, enum.Enum):
    text = "text"
    sticker = "sticker"
    poll = "poll"
    question = "question"
    gif = "gif"
    countdown = "countdown"
    emoji_slider = "emoji_slider"


class EffectType(str, enum.Enum):
    ar = "ar"
    filter = "filter"
    greenscreen = "greenscreen"
    beauty = "beauty"
    background_blur = "background_blur"


class ViewSource(str, enum.Enum):
    feed = "feed"
    explore = "explore"
    profile = "profile"
    share = "share"
    hashtag = "hashtag"
    audio = "audio"
    search = "search"


class DeviceType(str, enum.Enum):
    mobile = "mobile"
    tablet = "tablet"
    web = "web"


class ReportStatus(str, enum.Enum):
    pending = "pending"
    under_review = "under_review"
    actioned = "actioned"
    dismissed = "dismissed"