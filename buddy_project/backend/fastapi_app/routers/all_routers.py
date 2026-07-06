# app/api/v1/endpoints/close_friends.py
from fastapi import APIRouter, Depends, Body
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.deps import get_db, get_current_user_id
from app.services.close_friend_service import CloseFriendService
from app.schemas.close_friend import CloseFriendListResponse

router = APIRouter(prefix="/close-friends", tags=["Close Friends"])



@router.get("", response_model=CloseFriendListResponse)
async def list_close_friends(
    db: AsyncSession = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    """Get my close friends list."""
    friends = await CloseFriendService.get_close_friends(db, current_user_id)
    return {"close_friends": friends, "total": len(friends)}


@router.post("/{target_user_id}")
async def add_close_friend(
    target_user_id: int,
    db: AsyncSession = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    """Add a followed user to close friends."""
    return await CloseFriendService.add_close_friend(db, current_user_id, target_user_id)


@router.delete("/{target_user_id}")
async def remove_close_friend(
    target_user_id: int,
    db: AsyncSession = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    """Remove from close friends (still following them)."""
    return await CloseFriendService.remove_close_friend(db, current_user_id, target_user_id)


@router.put("/sync")
async def sync_close_friends(
    user_ids: list[int] = Body(..., embed=True),
    db: AsyncSession = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    """
    Sync entire close friends list at once.
    Send full desired list — API adds/removes as needed.
    """
    return await CloseFriendService.sync_close_friends(db, current_user_id, user_ids)


# ─────────────────────────────────────────────────────────────────────────────
# app/api/v1/endpoints/stories.py
# ─────────────────────────────────────────────────────────────────────────────
from fastapi import APIRouter, Depends, UploadFile, File, Form
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.deps import get_db, get_current_user_id
from app.services.story_service import StoryService
from app.schemas.close_friend import StoryCreate, StoryOut
from typing import Optional

stories_router = APIRouter(prefix="/stories", tags=["Stories"])

@stories_router.post("", response_model=StoryOut)
async def create_story(
    payload: StoryCreate,
    db: AsyncSession = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    """
    Post a story with audience control:
    - public, followers, or close_friends only
    - Optionally exclude specific users (better than Instagram!)
    """
    return await StoryService.create_story(
        db=db,
        owner_id=current_user_id,
        media_url=payload.media_url,
        caption=payload.caption,
        audience=payload.audience,
        exclude_user_ids=payload.exclude_user_ids,
    )


@stories_router.get("/feed")
async def get_story_feed(
    db: AsyncSession = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    """
    Get story feed — close friends stories returned first with is_priority flag.
    Frontend should render these with a gold/star ring.
    """
    return await StoryService.get_story_feed(db, current_user_id)


@stories_router.get("/{owner_id}")
async def get_user_stories(
    owner_id: int,
    db: AsyncSession = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    """Get stories from a specific user — filtered by viewer's relationship."""
    return await StoryService.get_visible_stories(db, current_user_id, owner_id)


@stories_router.post("/{story_id}/view")
async def view_story(
    story_id: int,
    db: AsyncSession = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    await StoryService.record_view(db, story_id, current_user_id)
    return {"success": True}


# ─────────────────────────────────────────────────────────────────────────────
# app/api/v1/endpoints/chats.py
# ─────────────────────────────────────────────────────────────────────────────
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.deps import get_db, get_current_user_id
from app.services.all_services import ChatService
from app.schemas.close_friend import ChatCreate, ChatMessageCreate, ChatOut

chats_router = APIRouter(prefix="/chats", tags=["Exclusive Chats"])

@chats_router.post("", response_model=ChatOut)
async def create_exclusive_chat(
    payload: ChatCreate,
    db: AsyncSession = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    """Create a close-friends-only group chat."""
    return await ChatService.create_exclusive_chat(
        db, current_user_id, payload.name, payload.member_ids
    )


@chats_router.post("/{chat_id}/messages")
async def send_message(
    chat_id: int,
    payload: ChatMessageCreate,
    db: AsyncSession = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    return await ChatService.send_message(
        db, chat_id, current_user_id, payload.content, payload.reply_to_message_id
    )


# ─────────────────────────────────────────────────────────────────────────────
# app/api/v1/endpoints/notifications.py
# ─────────────────────────────────────────────────────────────────────────────
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.deps import get_db, get_current_user_id
from app.services.all_services import NotificationService

notif_router = APIRouter(prefix="/notifications", tags=["Notifications"])

@notif_router.get("")
async def get_notifications(
    priority_only: bool = Query(False, description="Only show close-friend notifications"),
    limit: int = Query(30, le=100),
    db: AsyncSession = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    """
    Get notifications. Close friend notifications have is_priority=True
    and are sorted to the top automatically.
    """
    return await NotificationService.get_notifications(db, current_user_id, priority_only, limit)


@notif_router.post("/read-all")
async def mark_all_read(
    db: AsyncSession = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    await NotificationService.mark_all_read(db, current_user_id)
    return {"success": True}


# ─────────────────────────────────────────────────────────────────────────────
# app/api/v1/endpoints/privacy.py
# ─────────────────────────────────────────────────────────────────────────────
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.deps import get_db, get_current_user_id
from app.services.all_services import PrivacyService
from app.schemas.close_friend import PrivacySettingsUpdate, PrivacySettingsOut

privacy_router = APIRouter(prefix="/privacy", tags=["Privacy Settings"])

@privacy_router.get("/close-friends", response_model=PrivacySettingsOut)
async def get_privacy_settings(
    db: AsyncSession = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    return await PrivacyService.get_settings(db, current_user_id)


@privacy_router.patch("/close-friends", response_model=PrivacySettingsOut)
async def update_privacy_settings(
    payload: PrivacySettingsUpdate,
    db: AsyncSession = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    return await PrivacyService.update_settings(
        db, current_user_id, payload.model_dump(exclude_none=True)
    )


# ─────────────────────────────────────────────────────────────────────────────
# app/api/v1/endpoints/mood.py   🆕 NEW FEATURE
# ─────────────────────────────────────────────────────────────────────────────
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.deps import get_db, get_current_user_id
from app.services.all_services import MoodService
from app.schemas.close_friend import MoodSet, MoodOut

mood_router = APIRouter(prefix="/mood", tags=["Mood Status 🆕"])

@mood_router.post("", summary="Set your mood (visible to close friends only)")
async def set_mood(
    payload: MoodSet,
    db: AsyncSession = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    return await MoodService.set_mood(
        db, current_user_id, payload.mood, payload.note, payload.expires_in_hours
    )


@mood_router.get("/feed", response_model=list[MoodOut], summary="Close friends' moods")
async def get_cf_moods(
    db: AsyncSession = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    """See what mood your close friends are in right now."""
    return await MoodService.get_close_friends_moods(db, current_user_id)


@mood_router.delete("", summary="Clear your mood")
async def clear_mood(
    db: AsyncSession = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    return await MoodService.clear_mood(db, current_user_id)