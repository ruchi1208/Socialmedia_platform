# backend/fastapi_app/routers/search.py

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import or_, func
from typing import Optional
import uuid

from backend.fastapi_app.core.database import get_db
from backend.fastapi_app.models import User, Profile, Follow
from backend.fastapi_app.models.discovery import Hashtag
from backend.fastapi_app.models.core import Reel
from backend.fastapi_app.schemas.search import (
    SearchResponse,
    SearchUserResult,
    SearchHashtagResult,
    ExploreReelItem,
)
from backend.fastapi_app.core.auth import get_current_user   # your existing auth dep

router = APIRouter()
templates = Jinja2Templates(directory="frontend/templates")

SEARCH_LIMIT = 10   # max results per category
EXPLORE_LIMIT = 18  # grid tiles


# ─────────────────────────────────────────────────────────────
# PAGE ROUTE  →  GET /search
# Returns the search.html Jinja2 template (like your other pages)
# ─────────────────────────────────────────────────────────────
@router.get("/search", response_class=HTMLResponse)
async def search_page(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # Suggestions for sidebar right-panel (same as home page)
    suggestions = _get_suggestions(db, current_user, limit=5)

    return templates.TemplateResponse("search.html", {
        "request":     request,
        "user":        current_user,
        "suggestions": suggestions,
        "unread_count": _get_unread_count(db, current_user),
    })


# ─────────────────────────────────────────────────────────────
# LIVE SEARCH API  →  GET /api/search?q=...
# Called by frontend JS on every keystroke (debounced 300 ms)
# ─────────────────────────────────────────────────────────────
@router.get("/api/search", response_model=SearchResponse)
def api_search(
    q: str = Query("", min_length=0, max_length=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = q.strip()
    if not q:
        return SearchResponse(users=[], hashtags=[], query=q)

    # ── 1. Users ──────────────────────────────────────────────
    users_q = (
        db.query(User)
        .join(User.profile, isouter=True)
        .filter(
            or_(
                User.username.ilike(f"%{q}%"),
                Profile.full_name.ilike(f"%{q}%"),
            )
        )
        .filter(User.id != current_user.id)           # exclude self
        .options(joinedload(User.profile))
        .limit(SEARCH_LIMIT)
        .all()
    )

    # Which of these does current_user already follow?
    following_ids = {
        row.following_id
        for row in db.query(Follow.following_id)
        .filter(Follow.follower_id == current_user.id)
        .all()
    }

    users_out = []
    for u in users_q:
        follower_count = (
            db.query(func.count(Follow.follower_id))
            .filter(Follow.following_id == u.id)
            .scalar()
        ) or 0

        users_out.append(SearchUserResult(
            id=u.id,
            username=u.username,
            full_name=u.profile.full_name if u.profile else None,
            avatar=u.profile.avatar if u.profile else None,
            is_private=u.profile.is_private if u.profile else False,
            is_verified=False,          # add a column to User later if needed
            followers_count=follower_count,
            is_following=u.id in following_ids,
        ))

    # ── 2. Hashtags ───────────────────────────────────────────
    hashtags_q = (
        db.query(Hashtag)
        .filter(Hashtag.tag.ilike(f"%{q}%"))
        .order_by(Hashtag.use_count.desc())
        .limit(SEARCH_LIMIT // 2)
        .all()
    )
    hashtags_out = [
        SearchHashtagResult(
            id=h.id,
            tag=h.tag,
            use_count=h.use_count,
            is_trending=h.is_trending,
        )
        for h in hashtags_q
    ]

    return SearchResponse(users=users_out, hashtags=hashtags_out, query=q)


# ─────────────────────────────────────────────────────────────
# SIMPLE USER SEARCH (existing sidebar uses this)
# GET /api/search/users?q=...
# Returns [{username, avatar, full_name}, ...] for sidebar
# ─────────────────────────────────────────────────────────────
@router.get("/api/search/users")
def api_search_users_simple(
    q: str = Query("", min_length=1, max_length=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Lightweight endpoint — used by existing sidebar search panel.
    Returns plain list (no Pydantic schema needed, just dict).
    """
    q = q.strip()
    if not q:
        return []

    users = (
        db.query(User)
        .join(User.profile, isouter=True)
        .filter(
            or_(
                User.username.ilike(f"%{q}%"),
                Profile.full_name.ilike(f"%{q}%"),
            )
        )
        .filter(User.id != current_user.id)
        .options(joinedload(User.profile))
        .limit(8)
        .all()
    )

    return [
        {
            "username":  u.username,
            "full_name": u.profile.full_name if u.profile else None,
            "avatar":    u.profile.avatar    if u.profile else None,
        }
        for u in users
    ]


# ─────────────────────────────────────────────────────────────
# EXPLORE GRID  →  GET /api/explore
# Returns published reels for the explore/search page grid
# ─────────────────────────────────────────────────────────────
@router.get("/api/explore", response_model=list[ExploreReelItem])
def api_explore(
    page: int = Query(1, ge=1),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from backend.fastapi_app.models.enums import ReelStatus
    from backend.fastapi_app.models.posts import Post  # <-- posts.py thi import

    offset = (page - 1) * EXPLORE_LIMIT

    # ── Reels ──────────────────────────────────────────────────
    reels = (
        db.query(Reel)
        .join(Reel.user)
        .options(joinedload(Reel.user).joinedload(User.profile))
        .filter(Reel.status == ReelStatus.published)
        .order_by(Reel.views_count.desc(), Reel.published_at.desc())
        .all()
    )

    reel_items = [
        ExploreReelItem(
            id=str(r.id),
            thumbnail_url=r.thumbnail_url,
            video_url=r.video_url,
            likes_count=r.likes_count or 0,
            comments_count=r.comments_count or 0,
            views_count=r.views_count or 0,
            is_reel=True,
            username=r.user.username,
            avatar=r.user.profile.avatar if r.user.profile else None,
            post_url=f"/reels/{r.id}",
        )
        for r in reels
    ]

    # ── Posts ──────────────────────────────────────────────────
    posts = (
    db.query(Post)
    .join(User, Post.author_id == User.id)
    .options(
        joinedload(Post.author).joinedload(User.profile),
        joinedload(Post.likes),
        joinedload(Post.comments),
    )
    .order_by(Post.created_at.desc())
    .all()
)


    post_items = [
    ExploreReelItem(
        id=str(p.id),
        thumbnail_url=p.image,
        video_url=None,
        likes_count=len(p.likes) if p.likes else 0,
        comments_count=len(p.comments) if p.comments else 0,
        views_count=0,
        is_reel=False,
        username=p.author.username,
        avatar=p.author.profile.avatar if p.author and p.author.profile else None,
        post_url=f"/profile/posts/{p.id}",
    )
    for p in posts
]

    # ── Merge + Paginate ───────────────────────────────────────
    combined = reel_items + post_items
    return combined[offset: offset + EXPLORE_LIMIT]
# ─────────────────────────────────────────────────────────────
# FOLLOW / UNFOLLOW from search results
# POST /api/search/follow/{user_id}
# ─────────────────────────────────────────────────────────────
@router.post("/api/search/follow/{user_id}")
def toggle_follow(
    user_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if user_id == current_user.id:
        return {"error": "Cannot follow yourself"}

    existing = (
        db.query(Follow)
        .filter(
            Follow.follower_id  == current_user.id,
            Follow.following_id == user_id,
        )
        .first()
    )

    if existing:
        db.delete(existing)
        db.commit()
        return {"status": "unfollowed"}
    else:
        new_follow = Follow(
            follower_id=current_user.id,
            following_id=user_id,
        )
        db.add(new_follow)
        db.commit()
        return {"status": "following"}


# ─────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────
def _get_suggestions(db: Session, current_user: User, limit: int = 5):
    """Users that current_user is NOT following yet."""
    following_ids = {
        row.following_id
        for row in db.query(Follow.following_id)
        .filter(Follow.follower_id == current_user.id)
        .all()
    }
    following_ids.add(current_user.id)   # exclude self

    return (
        db.query(User)
        .options(joinedload(User.profile))
        .filter(User.id.notin_(following_ids))
        .order_by(func.random())
        .limit(limit)
        .all()
    )


def _get_unread_count(db: Session, current_user: User) -> int:
    from backend.fastapi_app.models.notification import Notification
    return (
        db.query(func.count(Notification.id))
        .filter(
            Notification.receiver_id == current_user.id,
            Notification.is_read == False,
        )
        .scalar()
    ) or 0