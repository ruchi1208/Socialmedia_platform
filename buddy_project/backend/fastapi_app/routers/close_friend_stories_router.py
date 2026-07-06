# backend/fastapi_app/routers/close_friends.py

from fastapi import APIRouter, Depends, Body, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import and_, func, update
from typing import List
import uuid

from backend.fastapi_app.core.database import get_db
from backend.fastapi_app.dependencies import get_current_user
from backend.fastapi_app.models.follow import Follow
from backend.fastapi_app.models.user import User

router = APIRouter(prefix="/api/close-friends", tags=["Close Friends"])


# ── 1. GET — My close friends list ───────────────────────────────────────────
@router.get("")
def get_close_friends(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    current_user_id = current_user["user_id"]

    rows = (
        db.query(Follow, User)
        .join(User, User.id == Follow.following_id)
        .filter(
            Follow.follower_id == current_user_id,
            Follow.is_close_friend == True,
        )
        .all()
    )

    close_friends = [
        {
            "id": str(user.id),
            "username": user.username,
            "full_name": getattr(user, "full_name", user.username),
            "profile_pic_url": getattr(user, "profile_picture", None),
            "is_close_friend": True,
        }
        for follow, user in rows
    ]

    return {"close_friends": close_friends, "total": len(close_friends)}


# ── 2. POST — Add to close friends ───────────────────────────────────────────
@router.post("/{target_user_id}")
def add_close_friend(
    target_user_id: str,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    current_user_id = current_user["user_id"]

    if str(current_user_id) == str(target_user_id):
        raise HTTPException(status_code=400, detail="Cannot add yourself as close friend.")

    # Follow exist kare che ke nahi check
    follow = db.query(Follow).filter(
        and_(
            Follow.follower_id == current_user_id,
            Follow.following_id == target_user_id,
        )
    ).first()

    if not follow:
        raise HTTPException(
            status_code=400,
            detail="You must follow this user before adding to close friends.",
        )

    if follow.is_close_friend:
        raise HTTPException(status_code=400, detail="Already in close friends.")

    # Max 50 close friends limit check
    current_count = db.query(func.count(Follow.id)).filter(
        Follow.follower_id == current_user_id,
        Follow.is_close_friend == True,
    ).scalar()

    if current_count >= 50:
        raise HTTPException(
            status_code=400,
            detail="Close friends limit (50) reached. Remove someone first.",
        )

    follow.is_close_friend = True
    db.commit()

    target_user = db.query(User).filter(User.id == target_user_id).first()
    name = target_user.username if target_user else "User"

    return {"success": True, "message": f"{name} ને close friends માં ઉમેર્યા ⭐"}


# ── 3. DELETE — Remove from close friends ────────────────────────────────────
@router.delete("/{target_user_id}")
def remove_close_friend(
    target_user_id: str,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    current_user_id = current_user["user_id"]

    follow = db.query(Follow).filter(
        and_(
            Follow.follower_id == current_user_id,
            Follow.following_id == target_user_id,
            Follow.is_close_friend == True,
        )
    ).first()

    if not follow:
        raise HTTPException(status_code=404, detail="User not in close friends.")

    follow.is_close_friend = False
    db.commit()

    target_user = db.query(User).filter(User.id == target_user_id).first()
    name = target_user.username if target_user else "User"

    return {"success": True, "message": f"{name} ને close friends માંથી remove કર્યા"}


# ── 4. GET — Check if specific user is close friend ──────────────────────────
@router.get("/check/{target_user_id}")
def check_close_friend(
    target_user_id: str,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    current_user_id = current_user["user_id"]

    follow = db.query(Follow).filter(
        and_(
            Follow.follower_id == current_user_id,
            Follow.following_id == target_user_id,
        )
    ).first()

    return {"is_close_friend": bool(follow and follow.is_close_friend)}


# ── 5. PUT — Bulk sync close friends list ────────────────────────────────────
@router.put("/sync")
def sync_close_friends(
    user_ids: List[str] = Body(..., embed=True),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """
    Full list send karo — API automatically add/remove karase.
    """
    current_user_id = current_user["user_id"]

    # Current close friends
    current_cf = set(
        str(row[0]) for row in db.query(Follow.following_id).filter(
            Follow.follower_id == current_user_id,
            Follow.is_close_friend == True,
        ).all()
    )

    new_set = set(user_ids)
    to_add = new_set - current_cf
    to_remove = current_cf - new_set

    if to_add:
        db.query(Follow).filter(
            Follow.follower_id == current_user_id,
            Follow.following_id.in_(list(to_add)),
        ).update({"is_close_friend": True}, synchronize_session=False)

    if to_remove:
        db.query(Follow).filter(
            Follow.follower_id == current_user_id,
            Follow.following_id.in_(list(to_remove)),
        ).update({"is_close_friend": False}, synchronize_session=False)

    db.commit()
    return {"success": True, "added": len(to_add), "removed": len(to_remove)}


# ── 6. GET — Following list with close friend status (for UI) ─────────────────
@router.get("/following/list")
def get_following_with_cf_status(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """
    Frontend UI mate — tamara following list with is_close_friend flag.
    """
    current_user_id = current_user["user_id"]

    rows = (
        db.query(Follow, User)
        .join(User, User.id == Follow.following_id)
        .filter(Follow.follower_id == current_user_id)
        .all()
    )

    return {
        "following": [
            {
                "id": str(user.id),
                "username": user.username,
                "full_name": getattr(user, "full_name", user.username),
                "profile_pic_url": getattr(user, "profile_picture", None),
                "is_close_friend": follow.is_close_friend,
            }
            for follow, user in rows
        ]
    }