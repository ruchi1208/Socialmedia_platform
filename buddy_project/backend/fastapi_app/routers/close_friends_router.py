# backend/fastapi_app/routers/close_friends_router.py

from fastapi import APIRouter, Depends, Body
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List
import uuid

from backend.fastapi_app.core.deps import get_db, get_current_user_id
from backend.fastapi_app.services.close_friend_service import CloseFriendService
from backend.fastapi_app.schemas.close_friend import CloseFriendListResponse, SyncRequest

router = APIRouter(prefix="/api/close-friends", tags=["Close Friends"])


# ── GET — My close friends list ───────────────────────────────────────────────
@router.get("", response_model=CloseFriendListResponse)
async def get_close_friends(
    db:              AsyncSession = Depends(get_db),
    current_user_id: uuid.UUID    = Depends(get_current_user_id),
):
    friends = await CloseFriendService.get_close_friends(db, current_user_id)
    return {"close_friends": friends, "total": len(friends)}


# ── GET — Following list with CF status (UI mate) ─────────────────────────────
# ⚠️  Must be declared BEFORE /check/{target_user_id} — otherwise FastAPI
#     matches "following" as the target_user_id path param first.
@router.get("/following/list")
async def get_following_list(
    db:              AsyncSession = Depends(get_db),
    current_user_id: uuid.UUID    = Depends(get_current_user_id),
):
    """Frontend UI mate — following list with is_close_friend flag."""
    following = await CloseFriendService.get_following_with_cf_status(db, current_user_id)
    return {"following": following}


# ── GET — Check single user ───────────────────────────────────────────────────
@router.get("/check/{target_user_id}")
async def check_close_friend(
    target_user_id:  uuid.UUID,
    db:              AsyncSession = Depends(get_db),
    current_user_id: uuid.UUID    = Depends(get_current_user_id),
):
    is_cf = await CloseFriendService.is_close_friend(db, current_user_id, target_user_id)
    return {"is_close_friend": is_cf}


# ── POST — Add to close friends ───────────────────────────────────────────────
@router.post("/{target_user_id}")
async def add_close_friend(
    target_user_id:  uuid.UUID,
    db:              AsyncSession = Depends(get_db),
    current_user_id: uuid.UUID    = Depends(get_current_user_id),
):
    return await CloseFriendService.add_close_friend(db, current_user_id, target_user_id)


# ── DELETE — Remove from close friends ───────────────────────────────────────
@router.delete("/{target_user_id}")
async def remove_close_friend(
    target_user_id:  uuid.UUID,
    db:              AsyncSession = Depends(get_db),
    current_user_id: uuid.UUID    = Depends(get_current_user_id),
):
    return await CloseFriendService.remove_close_friend(db, current_user_id, target_user_id)


# ── PUT — Bulk sync ───────────────────────────────────────────────────────────
@router.put("/sync")
async def sync_close_friends(
    payload:         SyncRequest,
    db:              AsyncSession = Depends(get_db),
    current_user_id: uuid.UUID    = Depends(get_current_user_id),
):
    """Full desired list mokalo — API add/remove automatically karase."""
    return await CloseFriendService.sync_close_friends(db, current_user_id, payload.user_ids)