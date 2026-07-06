from fastapi import APIRouter, Request, Depends, Query
from fastapi.responses import RedirectResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.sql.expression import func
from backend.fastapi_app.core.database import get_db
from backend.fastapi_app.models.user import User
from backend.fastapi_app.models.profile import Profile
from backend.fastapi_app.models.posts import Post
from backend.fastapi_app.models.comments import Comment
from backend.fastapi_app.models.follow import Follow
from backend.fastapi_app.models.notification import Notification
from backend.fastapi_app.models.core import Reel
from backend.fastapi_app.models.enums import ReelStatus
from backend.fastapi_app.models.saved_post import SavedPost
from datetime import datetime, timezone
from backend.fastapi_app.models.media import ReelAudio, AudioTrack


home_router = APIRouter()
templates = Jinja2Templates(directory="frontend/templates")

POSTS_PER_PAGE = 10


def timesince(dt: datetime):
    if dt is None:
        return "?"
    if dt.tzinfo is not None:
        now = datetime.now(timezone.utc)
    else:
        now = datetime.utcnow()
    diff = now - dt
    total_seconds = int(diff.total_seconds())
    if total_seconds < 60:
        return f"{total_seconds}s"
    elif total_seconds < 3600:
        return f"{total_seconds // 60}m"
    elif total_seconds < 86400:
        return f"{total_seconds // 3600}h"
    elif total_seconds < 604800:
        return f"{total_seconds // 86400}d"
    else:
        return f"{total_seconds // 604800}w"


@home_router.get("/home", name="home")
def home(
    request: Request,
    page: int = Query(1, ge=1),
    db: Session = Depends(get_db)
):
    # ── Session Check ──────────────────────────────────────────
    user_id = request.session.get("user_id")
    if not user_id:
        return RedirectResponse(url="/auth/signin", status_code=303)

    current_user = db.query(User).filter(User.id == user_id).first()
    if not current_user:
        request.session.clear()
        return RedirectResponse(url="/auth/signin", status_code=303)

    if not current_user.profile:
        return RedirectResponse(url="/users/create-profile", status_code=303)

    # ── Stories — sirf followed users ni stories ───────────────
    following_ids_list = (
        db.query(Follow.following_id)
        .filter(Follow.follower_id == current_user.id)
        .all()
    )
    following_ids = [f[0] for f in following_ids_list]

    # stories bar mate: khud + followed users
    stories = (
        db.query(User)
        .join(Profile, Profile.user_id == User.id)
        .options(joinedload(User.profile))
        .filter(
            (User.id == current_user.id) |
            (User.id.in_(following_ids))
        )
        .all()
    )

    # ── Posts — pagination + sirf followed + khud ─────────────
    offset = (page - 1) * POSTS_PER_PAGE

    posts_query = (
        db.query(Post)
        .options(
            joinedload(Post.author).joinedload(User.profile),
            joinedload(Post.comments).joinedload(Comment.user),
            joinedload(Post.likes),
            joinedload(Post.images),
        )
        .filter(
            (Post.author_id == current_user.id) |
            (Post.author_id.in_(following_ids))
        )
        .order_by(Post.created_at.desc())
    )

    total_posts = posts_query.count()
    posts = posts_query.offset(offset).limit(POSTS_PER_PAGE).all()
    has_more = (offset + POSTS_PER_PAGE) < total_posts

    for post in posts:
        post.likes_users = post.likes

    # ── Reels ─────────────────────────────────────────────────
    try:
        reels = (
            db.query(Reel)
            .options(
                joinedload(Reel.user).joinedload(User.profile),
                joinedload(Reel.audio).joinedload(ReelAudio.audio_track),
            )
            .filter(Reel.status == ReelStatus.published)
            .order_by(Reel.created_at.desc())
            .limit(10)
            .all()
        )
    except Exception:
        reels = []

    # ── Mixed Feed ────────────────────────────────────────────
    feed_items = []
    reel_queue = list(reels)
    reel_idx = 0

    for i, post in enumerate(posts):
        feed_items.append({"type": "post", "data": post})
        if (i + 1) % 3 == 0 and reel_idx < len(reel_queue):
            feed_items.append({"type": "reel", "data": reel_queue[reel_idx]})
            reel_idx += 1

    while reel_idx < len(reel_queue):
        feed_items.append({"type": "reel", "data": reel_queue[reel_idx]})
        reel_idx += 1

    # ── Suggestions — exclude already following ───────────────
    suggestions = (
        db.query(User)
        .filter(
            User.id != current_user.id,
            ~User.id.in_(following_ids),
            User.is_admin == False,
        )
        .order_by(func.random())
        .limit(5)
        .all()
    )

    # ── Unread Notifications ──────────────────────────────────
    unread_count = (
        db.query(Notification)
        .filter(
            Notification.receiver_id == current_user.id,
            Notification.is_read == False,
        )
        .count()
    )

    # ── saved_ids DB thi load karo ────────────────────────────
    saved_rows = (
        db.query(SavedPost.post_id)
        .filter(SavedPost.user_id == current_user.id)
        .all()
    )
    saved_ids = [str(r.post_id) for r in saved_rows]

    return templates.TemplateResponse(
        "home.html",
        {
            "request": request,
            "user": current_user,
            "posts": posts,
            "feed_items": feed_items,
            "stories": stories,
            "suggestions": suggestions,
            "unread_count": unread_count,
            "timesince": timesince,
            "saved_ids": saved_ids,
            # pagination
            "current_page": page,
            "has_more": has_more,
            "total_posts": total_posts,
        },
    )


# ── Infinite scroll — JSON feed endpoint ──────────────────────
@home_router.get("/home/feed", name="home_feed_json")
def home_feed_json(
    request: Request,
    page: int = Query(1, ge=1),
    db: Session = Depends(get_db)
):
    user_id = request.session.get("user_id")
    if not user_id:
        return JSONResponse({"error": "Not authenticated"}, status_code=401)

    current_user = db.query(User).filter(User.id == user_id).first()
    if not current_user:
        return JSONResponse({"error": "Not found"}, status_code=404)

    following_ids_list = (
        db.query(Follow.following_id)
        .filter(Follow.follower_id == current_user.id)
        .all()
    )
    following_ids = [f[0] for f in following_ids_list]

    offset = (page - 1) * POSTS_PER_PAGE

    posts_query = (
        db.query(Post)
        .options(
            joinedload(Post.author).joinedload(User.profile),
            joinedload(Post.comments).joinedload(Comment.user),
            joinedload(Post.likes),
            joinedload(Post.images),
            
        )
        .filter(
            (Post.author_id == current_user.id) |
            (Post.author_id.in_(following_ids))
        )
        .order_by(Post.created_at.desc())
    )

    total_posts = posts_query.count()
    posts = posts_query.offset(offset).limit(POSTS_PER_PAGE).all()
    has_more = (offset + POSTS_PER_PAGE) < total_posts

    # Saved IDs
    saved_rows = (
        db.query(SavedPost.post_id)
        .filter(SavedPost.user_id == current_user.id)
        .all()
    )
    saved_ids = {str(r.post_id) for r in saved_rows}

    def post_to_dict(post):
        author_profile = post.author.profile if post.author else None

        db_images = [{"url": img.image_url, "alt": img.alt_text or ""} for img in (post.images or [])]

        return {
            "id": post.id,
            "content": post.content or "",
            "image": post.image or "",
            "images": db_images,
            "location": post.location or "",
            "created_at": post.created_at.isoformat() if post.created_at else "",
            "timesince": timesince(post.created_at),
            "likes_count": len(post.likes),
            "is_liked": current_user in post.likes,
            "is_saved": str(post.id) in saved_ids,
            "is_own": str(post.author_id) == str(current_user.id),
            "comments_count": len(post.comments),
            "comments_preview": [
                {
                    "username": c.user.username if c.user else "",
                    "content": c.content,
                }
                for c in post.comments[-2:]
            ],
            "author": {
                "id": str(post.author.id) if post.author else "",
                "username": post.author.username if post.author else "",
                "avatar": author_profile.avatar if author_profile else None,
            },
        }

    # Reels for this page (page 2+ par show karo)
    reel_data = []
    if page > 1:
        try:
            reels = (
                db.query(Reel)
                .options(
                    joinedload(Reel.user).joinedload(User.profile),
                    joinedload(Reel.audio).joinedload(ReelAudio.audio_track),
                )
                .filter(Reel.status == ReelStatus.published)
                .order_by(Reel.created_at.desc())
                .offset((page - 1) * 3)
                .limit(3)
                .all()
            )
            for r in reels:
                audio_url = ""
                if r.audio and r.audio.audio_track:
                    audio_url = r.audio.audio_track.audio_url or ""
                reel_data.append({
                    "id": str(r.id),
                    "video_url": r.video_url or "",
                    "thumbnail_url": r.thumbnail_url or "",
                    "caption": r.caption or "",
                    "likes_count": r.likes_count or 0,
                    "comments_count": r.comments_count or 0,
                    "views_count": r.views_count or 0,
                    "created_at": r.created_at.isoformat() if r.created_at else "",
                    "timesince": timesince(r.created_at),
                    "audio_url": audio_url,
                    "user": {
                        "username": r.user.username if r.user else "",
                        "avatar": r.user.profile.avatar if (r.user and r.user.profile) else None,
                    },
                })
        except Exception:
            reel_data = []

    return JSONResponse({
        "posts": [post_to_dict(p) for p in posts],
        "reels": reel_data,
        "has_more": has_more,
        "page": page,
        "total_posts": total_posts,
    })