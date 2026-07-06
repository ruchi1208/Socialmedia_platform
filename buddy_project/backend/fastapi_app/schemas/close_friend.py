# backend/fastapi_app/schemas/close_friend.py
# ─────────────────────────────────────────────────────────────────────────────
# FIX: id UUID che, int nahi — Follow model sathe match kare che
# ─────────────────────────────────────────────────────────────────────────────

from pydantic import BaseModel, Field
from typing import Optional, Literal
from datetime import datetime
import uuid


# ── Close Friend ──────────────────────────────────────────────────────────────

class CloseFriendUser(BaseModel):
    id:              uuid.UUID        # ✅ UUID — int nahi
    username:        str
    full_name:       str
    profile_pic_url: Optional[str]    = None
    is_close_friend: bool             = True

    model_config = {"from_attributes": True}


class CloseFriendListResponse(BaseModel):
    close_friends: list[CloseFriendUser]
    total:         int


class SyncRequest(BaseModel):
    user_ids: list[uuid.UUID]         # ✅ UUID list


# ── Story ─────────────────────────────────────────────────────────────────────

class StoryCreate(BaseModel):
    media_url:        str
    caption:          Optional[str]    = None
    audience:         Literal["public", "followers", "close_friends"] = "followers"
    exclude_user_ids: list[uuid.UUID]  = Field(default_factory=list)


class StoryOut(BaseModel):
    id:                    int
    owner_id:              uuid.UUID
    media_url:             str
    caption:               Optional[str]
    audience:              str
    view_count:            int
    created_at:            datetime
    is_close_friends_only: bool

    model_config = {"from_attributes": True}


# ── Notification ──────────────────────────────────────────────────────────────

class NotificationOut(BaseModel):
    id:           int
    type:         str
    message:      str
    from_user_id: uuid.UUID
    is_priority:  bool
    is_read:      bool
    created_at:   datetime

    model_config = {"from_attributes": True}


# ── Privacy Settings ──────────────────────────────────────────────────────────

class PrivacySettingsUpdate(BaseModel):
    close_friends_see_active_status: Optional[bool] = None
    close_friends_see_read_receipts: Optional[bool] = None
    notify_me_when_added:            Optional[bool] = None
    max_close_friends_limit:         Optional[int]  = Field(None, ge=1, le=200)
    auto_add_close_friend_on_dm:     Optional[bool] = None


class PrivacySettingsOut(BaseModel):
    close_friends_see_active_status: bool
    close_friends_see_read_receipts: bool
    notify_me_when_added:            bool
    max_close_friends_limit:         int
    auto_add_close_friend_on_dm:     bool

    model_config = {"from_attributes": True}


# ── Mood ──────────────────────────────────────────────────────────────────────

class MoodSet(BaseModel):
    mood:             Literal[
                          "happy","sad","excited","tired","anxious",
                          "grateful","bored","in_love","focused","chaotic"
                      ]
    note:             Optional[str] = Field(None, max_length=80)
    expires_in_hours: int           = Field(default=8, ge=1, le=24)


class MoodOut(BaseModel):
    user_id:         uuid.UUID
    username:        str
    profile_pic_url: Optional[str]
    mood:            str
    note:            Optional[str]
    emoji:           str
    set_at:          datetime
    expires_at:      datetime

    model_config = {"from_attributes": True}


# ── Chat ──────────────────────────────────────────────────────────────────────

class ChatCreate(BaseModel):
    name:       str             = Field(..., min_length=1, max_length=50)
    member_ids: list[uuid.UUID] = Field(..., min_length=1, max_length=20)


class ChatMessageCreate(BaseModel):
    content:             str           = Field(..., min_length=1, max_length=1000)
    reply_to_message_id: Optional[int] = None


class ChatOut(BaseModel):
    id:           int
    name:         str
    member_count: int
    created_at:   datetime

    model_config = {"from_attributes": True}