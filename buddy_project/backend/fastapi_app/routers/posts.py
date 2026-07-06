# backend/fastapi_app/routers/posts.py
# ══════════════════════════════════════════════════════════════
# BuddyUp — Posts Router (fully fixed + all features + missing routes)
# ══════════════════════════════════════════════════════════════

from __future__ import annotations

import os
import re
import shutil
import uuid
from datetime import datetime, timezone
from typing import List, Optional
from uuid import UUID

from fastapi import (
    APIRouter, Depends, File, Form, HTTPException,
    Request, UploadFile, status,
)
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.exc import IntegrityError
from sqlalchemy import or_

from backend.fastapi_app.core.auth import get_current_user
from backend.fastapi_app.core.database import get_db
from backend.fastapi_app.models.follow import Follow
from backend.fastapi_app.models.posts import Post
from backend.fastapi_app.models.user import User
from backend.fastapi_app.models.saved_post import SavedPost
from backend.fastapi_app.models.comments import Comment
from backend.fastapi_app.utils.timesince import timesince

# ── Optional models ───────────────────────────────────────────
try:
    from backend.fastapi_app.models.post_images import PostImage
    HAS_POST_IMAGES = True
except ImportError:
    HAS_POST_IMAGES = False

try:
    from backend.fastapi_app.models.post_tags import PostTag
    HAS_POST_TAGS = True
except ImportError:
    HAS_POST_TAGS = False

try:
    from backend.fastapi_app.models.hashtags import Hashtag
    HAS_HASHTAGS = True
except ImportError:
    HAS_HASHTAGS = False

# ── Reels model ───────────────────────────────────────────────
try:
    from backend.fastapi_app.models.reels import Reel
    HAS_REELS = True
except ImportError:
    HAS_REELS = False

# ── Chat imports ──────────────────────────────────────────────
from backend.fastapi_app.routers.chat_socketio import sio, _room
from backend.fastapi_app.models.conversations import Conversation
from backend.fastapi_app.models.conversation_members import ConversationMember
from backend.fastapi_app.models.messages import Message

# ── Notifications ─────────────────────────────────────────────
try:
    from backend.fastapi_app.models.notifications import Notification
    HAS_NOTIFICATIONS = True
except ImportError:
    HAS_NOTIFICATIONS = False

# ── Reports ───────────────────────────────────────────────────
try:
    from backend.fastapi_app.models.reports import Report
    HAS_REPORTS = True
except ImportError:
    HAS_REPORTS = False


router = APIRouter(prefix="/posts")
templates = Jinja2Templates(directory="frontend/templates")

UPLOAD_DIR          = "frontend/static/uploads/posts"
ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
ALLOWED_VIDEO_TYPES = {"video/mp4", "video/webm", "video/quicktime"}
MAX_IMAGE_SIZE      = 10 * 1024 * 1024   # 10 MB
MAX_VIDEO_SIZE      = 100 * 1024 * 1024  # 100 MB
MAX_IMAGES          = 10


# ═══════════════════════════════════════════════════════════════
# HELPERS
# ═══════════════════════════════════════════════════════════════

def _save_upload(file: UploadFile, subdir: str = "posts") -> str:
    ext   = os.path.splitext(file.filename or "")[1] or ".jpg"
    fname = f"{uuid.uuid4().hex}{ext}"
    dirpath = f"frontend/static/uploads/{subdir}"
    os.makedirs(dirpath, exist_ok=True)
    fpath = os.path.join(dirpath, fname)
    with open(fpath, "wb") as f:
        shutil.copyfileobj(file.file, f)
    return f"/static/uploads/{subdir}/{fname}"


def _extract_hashtags(text: str) -> List[str]:
    return re.findall(r"#(\w+)", text or "")


def _process_hashtags(db: Session, post_id: int, caption: str):
    if not HAS_HASHTAGS:
        return
    tags = _extract_hashtags(caption)
    for tag_str in tags:
        tag_str = tag_str.lower()
        hashtag = db.query(Hashtag).filter(Hashtag.tag == tag_str).first()
        if not hashtag:
            hashtag = Hashtag(tag=tag_str, use_count=1)
            db.add(hashtag)
            db.flush()
        else:
            hashtag.use_count = (hashtag.use_count or 0) + 1
        try:
            from backend.fastapi_app.models.post_hashtags import PostHashtag
            existing = db.query(PostHashtag).filter_by(
                post_id=post_id, hashtag_id=hashtag.id
            ).first()
            if not existing:
                db.add(PostHashtag(post_id=post_id, hashtag_id=hashtag.id))
        except ImportError:
            pass


def _post_to_dict(post: Post, current_user: User, db: Session) -> dict:
    is_liked = False
    is_saved = False
    if current_user:
        is_liked = current_user in post.likes if post.likes else False
        is_saved = bool(
            db.query(SavedPost).filter_by(
                user_id=current_user.id, post_id=post.id
            ).first()
        )

    images = []
    if HAS_POST_IMAGES:
        imgs = db.query(PostImage).filter_by(post_id=post.id).order_by(PostImage.order_index).all()
        images = [{"url": i.image_url, "alt": i.alt_text} for i in imgs]

    comments_preview = []
    for c in (post.comments or [])[-2:]:
        comments_preview.append({
            "username": c.user.username if c.user else "",
            "content":  c.content,
        })

    return {
        "id":               post.id,
        "image":            post.image,
        "images":           images,
        "content":          post.content or "",
        "location":         post.location or "",
        "visibility":       getattr(post, "visibility", "everyone"),
        "disable_comments": getattr(post, "disable_comments", False),
        "hide_like_count":  getattr(post, "hide_like_count", False),
        "likes_count":      len(post.likes) if post.likes else 0,
        "comments_count":   len(post.comments) if post.comments else 0,
        "comments_preview": comments_preview,
        "is_liked":         is_liked,
        "is_saved":         is_saved,
        "is_own":           str(post.author_id) == str(current_user.id) if current_user else False,
        "timesince":        timesince(post.created_at),
        "created_at":       post.created_at.isoformat() if post.created_at else "",
        "author": {
            "username": post.author.username if post.author else "",
            "avatar":   post.author.profile.avatar if (post.author and post.author.profile) else None,
        },
    }


def _reel_to_dict(reel, current_user: User, db: Session) -> dict:
    if not HAS_REELS:
        return {}
    audio_url = ""
    try:
        if reel.audio and reel.audio.audio_track:
            audio_url = reel.audio.audio_track.audio_url or ""
    except Exception:
        pass

    return {
        "id":            str(reel.id),
        "video_url":     reel.video_url or "",
        "thumbnail_url": reel.thumbnail_url or "",
        "caption":       reel.caption or "",
        "views_count":   reel.views_count or 0,
        "likes_count":   reel.likes_count or 0,
        "comments_count": reel.comments_count or 0,
        "audio_url":     audio_url,
        "timesince":     timesince(reel.created_at),
        "user": {
            "username": reel.user.username if reel.user else "",
            "avatar":   reel.user.profile.avatar if (reel.user and reel.user.profile) else None,
        },
    }


# ═══════════════════════════════════════════════════════════════
# PAGES
# ═══════════════════════════════════════════════════════════════

@router.get("/", response_class=HTMLResponse, name="posts_home")
async def posts_home(
    request:      Request,
    db:           Session = Depends(get_db),
    current_user: User    = Depends(get_current_user),
):
    if not current_user:
        return RedirectResponse("/auth/login")

    PAGE_SIZE = 10
    page      = 1

    following_ids = [
        row.following_id
        for row in db.query(Follow.following_id).filter_by(follower_id=current_user.id).all()
    ]
    author_ids = following_ids + [current_user.id]

    posts_q = (
        db.query(Post)
        .options(
            joinedload(Post.author).joinedload(User.profile),
            joinedload(Post.likes),
            joinedload(Post.comments).joinedload(Comment.user).joinedload(User.profile),
        )
        .filter(Post.author_id.in_(author_ids))
        .order_by(Post.created_at.desc())
        .limit(PAGE_SIZE + 1)
        .all()
    )
    has_more = len(posts_q) > PAGE_SIZE
    posts    = posts_q[:PAGE_SIZE]

    reels = []
    if HAS_REELS:
        try:
            reels = (
                db.query(Reel)
                .options(joinedload(Reel.user).joinedload(User.profile))
                .filter(Reel.user_id.in_(author_ids))
                .order_by(Reel.created_at.desc())
                .limit(5)
                .all()
            )
        except Exception:
            reels = []

    feed_items = []
    reel_positions = {2, 5, 8}
    reel_iter = iter(reels)
    for idx, post in enumerate(posts):
        feed_items.append({"type": "post", "data": post})
        if idx in reel_positions:
            try:
                feed_items.append({"type": "reel", "data": next(reel_iter)})
            except StopIteration:
                pass
    for reel in reel_iter:
        feed_items.append({"type": "reel", "data": reel})

    saved_ids = [
        row.post_id
        for row in db.query(SavedPost.post_id).filter_by(user_id=current_user.id).all()
    ]

    unread_count = 0
    if HAS_NOTIFICATIONS:
        try:
            unread_count = (
                db.query(Notification)
                .filter_by(receiver_id=current_user.id, is_read=False)
                .count()
            )
        except Exception:
            pass

    return templates.TemplateResponse("home.html", {
        "request":      request,
        "user":         current_user,
        "feed_items":   feed_items,
        "saved_ids":    saved_ids,
        "unread_count": unread_count,
        "current_page": page,
        "has_more":     has_more,
        "timesince":    timesince,
    })


@router.get("/create", name="create_post")
async def create_post_page(
    request:      Request,
    current_user: User = Depends(get_current_user)
):
    if not current_user:
        return RedirectResponse("/auth/login")
    return templates.TemplateResponse(
        "create_post.html", {"request": request, "user": current_user}
    )


# ── Saved posts PAGE ──────────────────────────────────────────
@router.get("/saved-posts", response_class=HTMLResponse, name="saved_posts_page")
async def saved_posts_page(
    request:      Request,
    db:           Session = Depends(get_db),
    current_user: User    = Depends(get_current_user),
):
    """Saved posts HTML page."""
    if not current_user:
        return RedirectResponse("/auth/login")

    rows = (
        db.query(SavedPost)
        .filter_by(user_id=current_user.id)
        .order_by(SavedPost.created_at.desc())
        .all()
    )
    saved_posts = [row.post for row in rows if row.post]

    return templates.TemplateResponse("saved_posts.html", {
        "request":     request,
        "user":        current_user,
        "saved_posts": saved_posts,
        "timesince":   timesince,
    })


@router.get("/{post_id}", response_class=HTMLResponse)
async def post_detail(
    request:      Request,
    post_id:      int,
    db:           Session = Depends(get_db),
    current_user: User    = Depends(get_current_user),
):
    if not current_user:
        return RedirectResponse("/auth/signin", status_code=302)

    post = (
        db.query(Post)
        .options(
            joinedload(Post.author).joinedload(User.profile),
            joinedload(Post.comments),
        )
        .filter(Post.id == post_id)
        .first()
    )
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    visibility = getattr(post, "visibility", "everyone")
    if visibility == "only_me" and str(post.author_id) != str(current_user.id):
        raise HTTPException(status_code=403, detail="This post is private")
    if visibility == "followers" and str(post.author_id) != str(current_user.id):
        is_following = bool(
            db.query(Follow).filter_by(
                follower_id=current_user.id, following_id=post.author_id
            ).first()
        )
        if not is_following:
            raise HTTPException(status_code=403, detail="Followers only")

    comments = (
        db.query(Comment)
        .options(joinedload(Comment.user).joinedload(User.profile))
        .filter(Comment.post_id == post_id, Comment.parent_id == None)
        .order_by(Comment.created_at.asc())
        .limit(50)
        .all()
    )

    extra_images = []
    if HAS_POST_IMAGES:
        extra_images = (
            db.query(PostImage)
            .filter_by(post_id=post_id)
            .order_by(PostImage.order_index)
            .all()
        )

    tagged_users = []
    if HAS_POST_TAGS:
        tags = db.query(PostTag).filter_by(post_id=post_id).all()
        for t in tags:
            u = db.query(User).filter_by(id=t.tagged_user_id).first()
            if u:
                tagged_users.append(u)

    likes_count  = len(post.likes) if post.likes else 0
    is_liked     = current_user in post.likes if post.likes else False
    is_saved     = bool(
        db.query(SavedPost).filter_by(post_id=post_id, user_id=current_user.id).first()
    )
    is_following = False
    if str(current_user.id) != str(post.author_id):
        is_following = bool(
            db.query(Follow).filter_by(
                follower_id=current_user.id, following_id=post.author_id
            ).first()
        )

    for c in comments:
        c.is_liked    = False
        c.likes_count = 0

    return templates.TemplateResponse("post_detail.html", {
        "request":      request,
        "post":         post,
        "comments":     comments,
        "likes_count":  likes_count,
        "is_liked":     is_liked,
        "is_saved":     is_saved,
        "is_following": is_following,
        "user":         current_user,
        "extra_images": extra_images,
        "tagged_users": tagged_users,
        "timesince":    timesince,
    })


# ═══════════════════════════════════════════════════════════════
# CREATE POST
# ═══════════════════════════════════════════════════════════════

@router.post("/create", name="create_post_submit")
async def create_post(
    request:          Request,
    content:          str              = Form(""),
    location:         Optional[str]    = Form(None),
    visibility:       str              = Form("everyone"),
    aspect_ratio:     str              = Form("original"),
    alt_text:         Optional[str]    = Form(None),
    disable_comments: bool             = Form(False),
    hide_like_count:  bool             = Form(False),
    scheduled_at_str: Optional[str]    = Form(None, alias="scheduled_at"),
    tagged_users:     List[str]        = Form([]),
    images:           List[UploadFile] = File([]),
    db:               Session          = Depends(get_db),
    current_user:     User             = Depends(get_current_user),
    
):
    if not current_user:
        return RedirectResponse("/auth/login")

    valid_images = [f for f in images if f and f.filename and f.filename.strip()]

    if len(valid_images) > MAX_IMAGES:
        return JSONResponse({"detail": f"Max {MAX_IMAGES} images allowed"}, status_code=400)
    for img in valid_images:
        if img.content_type not in ALLOWED_IMAGE_TYPES:
            return JSONResponse({"detail": f"Invalid file type: {img.content_type}"}, status_code=400)

    scheduled_at = None
    if scheduled_at_str:
        try:
            scheduled_at = datetime.fromisoformat(scheduled_at_str).replace(tzinfo=timezone.utc)
        except ValueError:
            pass

    new_post = Post(
        author_id  = current_user.id,
        content    = content,
        location   = location,
        created_at = datetime.now(timezone.utc),
        updated_at = datetime.now(timezone.utc),
    )

    for col, val in [
        ("visibility",       visibility),
        ("aspect_ratio",     aspect_ratio),
        ("alt_text",         alt_text),
        ("disable_comments", disable_comments),
        ("hide_like_count",  hide_like_count),
        ("scheduled_at",     scheduled_at),
        ("is_draft",         scheduled_at is not None),
    ]:
        if hasattr(new_post, col):
            setattr(new_post, col, val)

    db.add(new_post)
    db.flush()

    if valid_images:
        first_url = _save_upload(valid_images[0])
        new_post.image = first_url

        if HAS_POST_IMAGES:
            for idx, img_file in enumerate(valid_images):
                img_file.file.seek(0)
                url = _save_upload(img_file) if idx > 0 else first_url
                db.add(PostImage(
                    post_id     = new_post.id,
                    image_url   = url,
                    alt_text    = alt_text if idx == 0 else None,
                    order_index = idx,
                ))

    if HAS_POST_TAGS and tagged_users:
        for uid_str in tagged_users:
            try:
                uid = UUID(uid_str)
                db.add(PostTag(post_id=new_post.id, tagged_user_id=uid))
            except (ValueError, Exception):
                pass

    _process_hashtags(db, new_post.id, content)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return JSONResponse({"detail": "Failed to save post"}, status_code=500)

    db.refresh(new_post)

    accept = request.headers.get("accept", "")
    if "application/json" in accept or request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JSONResponse({"success": True, "post_id": new_post.id})
    return RedirectResponse(url="/posts/", status_code=303)


# ═══════════════════════════════════════════════════════════════
# EDIT POST
# ═══════════════════════════════════════════════════════════════

@router.get("/{post_id}/edit", response_class=HTMLResponse, name="edit_post")
async def edit_post_page(
    request:      Request,
    post_id:      int,
    db:           Session = Depends(get_db),
    current_user: User    = Depends(get_current_user),
):
    if not current_user:
        return RedirectResponse("/auth/login")
    post = db.query(Post).filter_by(id=post_id).first()
    if not post:
        raise HTTPException(status_code=404)
    if str(post.author_id) != str(current_user.id):
        raise HTTPException(status_code=403)

    extra_images = []
    if HAS_POST_IMAGES:
        extra_images = db.query(PostImage).filter_by(post_id=post_id).order_by(PostImage.order_index).all()

    tagged_users_data = []
    if HAS_POST_TAGS:
        tags = db.query(PostTag).filter_by(post_id=post_id).all()
        for t in tags:
            u = db.query(User).filter_by(id=t.tagged_user_id).first()
            if u:
                tagged_users_data.append({"id": str(u.id), "username": u.username})

    return templates.TemplateResponse("edit_post.html", {
        "request":      request,
        "user":         current_user,
        "post":         post,
        "extra_images": extra_images,
        "tagged_users": tagged_users_data,
    })


@router.post("/{post_id}/edit", name="edit_post_submit")
async def edit_post(
    request:          Request,
    post_id:          int,
    content:          str           = Form(""),
    location:         Optional[str] = Form(None),
    visibility:       str           = Form("everyone"),
    alt_text:         Optional[str] = Form(None),
    disable_comments: bool          = Form(False),
    hide_like_count:  bool          = Form(False),
    tagged_users:     List[str]     = Form([]),
    db:               Session       = Depends(get_db),
    current_user:     User          = Depends(get_current_user),
):
    if not current_user:
        raise HTTPException(status_code=401)
    post = db.query(Post).filter_by(id=post_id).first()
    if not post:
        raise HTTPException(status_code=404)
    if str(post.author_id) != str(current_user.id):
        raise HTTPException(status_code=403)

    post.content    = content
    post.location   = location
    post.updated_at = datetime.now(timezone.utc)

    for col, val in [
        ("visibility",       visibility),
        ("alt_text",         alt_text),
        ("disable_comments", disable_comments),
        ("hide_like_count",  hide_like_count),
    ]:
        if hasattr(post, col):
            setattr(post, col, val)

    if HAS_POST_TAGS:
        db.query(PostTag).filter_by(post_id=post_id).delete()
        for uid_str in tagged_users:
            try:
                uid = UUID(uid_str)
                db.add(PostTag(post_id=post_id, tagged_user_id=uid))
            except ValueError:
                pass

    _process_hashtags(db, post_id, content)
    db.commit()
    return JSONResponse({"success": True, "post_id": post_id})


# ═══════════════════════════════════════════════════════════════
# DELETE
# ═══════════════════════════════════════════════════════════════

@router.delete("/delete/{post_id}", name="delete_post")
async def delete_post(
    post_id:      int,
    db:           Session = Depends(get_db),
    current_user: User    = Depends(get_current_user),
):
    if not current_user:
        raise HTTPException(status_code=401)
    post = db.query(Post).filter_by(id=post_id).first()
    if not post:
        raise HTTPException(status_code=404)
    if str(post.author_id) != str(current_user.id):
        raise HTTPException(status_code=403)
    db.delete(post)
    db.commit()
    return {"detail": "Post deleted successfully"}


# ═══════════════════════════════════════════════════════════════
# LIKE
# ═══════════════════════════════════════════════════════════════

@router.post("/like/{post_id}", name="like_post")
async def like_post(
    post_id:      int,
    db:           Session = Depends(get_db),
    current_user: User    = Depends(get_current_user),
):
    if not current_user:
        raise HTTPException(status_code=401)
    post = db.query(Post).filter_by(id=post_id).first()
    if not post:
        raise HTTPException(status_code=404)

    if current_user in post.likes:
        post.likes.remove(current_user)
        action = "unliked"
    else:
        post.likes.append(current_user)
        action = "liked"
        # ── Notification: post like ──────────────────────────
        if HAS_NOTIFICATIONS and str(post.author_id) != str(current_user.id):
            try:
                notif = Notification(
                    receiver_id = post.author_id,
                    sender_id   = current_user.id,
                    type        = "like",
                    post_id     = post_id,
                    is_read     = False,
                    created_at  = datetime.now(timezone.utc),
                )
                db.add(notif)
            except Exception:
                pass

    db.commit()
    return JSONResponse({"status": "success", "action": action, "likes_count": len(post.likes)})


# ═══════════════════════════════════════════════════════════════
# SAVE / UNSAVE
# ═══════════════════════════════════════════════════════════════

@router.post("/save/{post_id}", name="save_post")
async def save_post(
    post_id:      int,
    db:           Session = Depends(get_db),
    current_user: User    = Depends(get_current_user),
):
    if not current_user:
        raise HTTPException(status_code=401)
    post = db.query(Post).filter_by(id=post_id).first()
    if not post:
        raise HTTPException(status_code=404)

    existing = db.query(SavedPost).filter_by(user_id=current_user.id, post_id=post_id).first()
    if existing:
        db.delete(existing)
        db.commit()
        return JSONResponse({"status": "success", "action": "unsaved"})

    db.add(SavedPost(user_id=current_user.id, post_id=post_id))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
    return JSONResponse({"status": "success", "action": "saved"})


# ═══════════════════════════════════════════════════════════════
# SAVED POSTS JSON
# ═══════════════════════════════════════════════════════════════

@router.get("/saved", name="get_saved_posts")
async def get_saved_posts(
    db:           Session = Depends(get_db),
    current_user: User    = Depends(get_current_user),
):
    if not current_user:
        raise HTTPException(status_code=401)

    rows = (
        db.query(SavedPost)
        .filter_by(user_id=current_user.id)
        .order_by(SavedPost.created_at.desc())
        .all()
    )

    result = []
    for row in rows:
        p = row.post
        if not p:
            continue
        result.append({
            "id":             p.id,
            "image":          p.image,
            "content":        p.content or "",
            "likes_count":    len(p.likes) if p.likes else 0,
            "comments_count": len(p.comments) if p.comments else 0,
            "author": {
                "username": p.author.username if p.author else "",
                "avatar":   p.author.profile.avatar if (p.author and p.author.profile) else None,
            },
        })
    return JSONResponse(result)


# ═══════════════════════════════════════════════════════════════
# REPORT POST  — /api/posts/{post_id}/report
# (JS: fetch('/api/posts/' + id + '/report', {method:'POST',...}))
# ═══════════════════════════════════════════════════════════════

class ReportPayload(BaseModel):
    reason:      str = "inappropriate"
    description: str = ""


@router.post("/{post_id}/report", name="report_post")
async def report_post(
    post_id:      int,
    payload:      ReportPayload,
    db:           Session = Depends(get_db),
    current_user: User    = Depends(get_current_user),
):
    """Report a post. Called from both /posts/{id}/report and /api/posts/{id}/report."""
    if not current_user:
        raise HTTPException(status_code=401)

    post = db.query(Post).filter_by(id=post_id).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    if HAS_REPORTS:
        try:
            report = Report(
                id               = uuid.uuid4(),
                reporter_id      = current_user.id,
                reported_user_id = post.author_id,
                reason           = payload.reason,
                description      = payload.description,
                status           = "pending",
                created_at       = datetime.now(timezone.utc),
            )
            # Attach post_id if column exists
            if hasattr(report, "post_id"):
                report.post_id = post_id
            db.add(report)
            db.commit()
        except Exception:
            db.rollback()

    return JSONResponse({"success": True, "detail": "Report submitted. Thank you."})


# ═══════════════════════════════════════════════════════════════
# INFINITE SCROLL FEED  — /posts/feed?page=N
# ═══════════════════════════════════════════════════════════════

@router.get("/feed", name="posts_feed_json")
async def posts_feed_json(
    request:      Request,
    page:         int     = 1,
    limit:        int     = 10,
    db:           Session = Depends(get_db),
    current_user: User    = Depends(get_current_user),
):
    if not current_user:
        raise HTTPException(status_code=401)

    following_ids = (
        db.query(Follow.following_id)
        .filter_by(follower_id=current_user.id)
        .subquery()
    )

    q = (
        db.query(Post)
        .options(
            joinedload(Post.author).joinedload(User.profile),
            joinedload(Post.likes),
            joinedload(Post.comments).joinedload(Comment.user).joinedload(User.profile),
        )
        .filter(
            or_(Post.author_id == current_user.id, Post.author_id.in_(following_ids)),
        )
        .order_by(Post.created_at.desc())
        .offset((page - 1) * limit)
        .limit(limit + 1)
    )
    posts    = q.all()
    has_more = len(posts) > limit
    posts    = posts[:limit]

    reels = []
    if HAS_REELS and page <= 3:
        try:
            reel_offset = (page - 1) * 2
            reels = (
                db.query(Reel)
                .options(joinedload(Reel.user).joinedload(User.profile))
                .filter(
                    or_(Reel.user_id == current_user.id, Reel.user_id.in_(following_ids))
                )
                .order_by(Reel.created_at.desc())
                .offset(reel_offset)
                .limit(2)
                .all()
            )
        except Exception:
            reels = []

    return JSONResponse({
        "posts":    [_post_to_dict(p, current_user, db) for p in posts],
        "reels":    [_reel_to_dict(r, current_user, db) for r in reels],
        "page":     page,
        "has_more": has_more,
    })


# ═══════════════════════════════════════════════════════════════
# SHARE POST IN CHAT
# ═══════════════════════════════════════════════════════════════

class SharePostRequest(BaseModel):
    post_id:       int
    recipient_ids: List[str]
    message:       str = ""


@router.post("/share-post")
async def share_post_in_chat(
    payload: SharePostRequest,
    request: Request,
    db:      Session = Depends(get_db),
):
    import traceback
    try:
        sender_id = request.session.get("user_id")
        if not sender_id:
            raise HTTPException(status_code=401, detail="Not authenticated")

        post = db.query(Post).filter_by(id=payload.post_id).first()
        if not post:
            raise HTTPException(status_code=404, detail="Post not found")

        post_data = {
            "id":        str(post.id),
            "thumbnail": post.image,
            "caption":   (post.content or "")[:100],
            "username":  post.author.username if post.author else "",
            "avatar":    post.author.profile.avatar if (post.author and post.author.profile) else None,
        }

        sent_count = 0
        for recipient_id in payload.recipient_ids:
            room_id   = _room(str(sender_id), str(recipient_id))
            room_uuid = uuid.UUID(room_id)
            conv = db.query(Conversation).filter_by(id=room_uuid).first()
            if not conv:
                conv = Conversation(
                    id=room_uuid, type="dm",
                    created_by=uuid.UUID(str(sender_id))
                )
                db.add(conv)
                db.add_all([
                    ConversationMember(conversation_id=room_uuid, user_id=uuid.UUID(str(sender_id))),
                    ConversationMember(conversation_id=room_uuid, user_id=uuid.UUID(str(recipient_id))),
                ])
                db.flush()

            msg = Message(
                id=uuid.uuid4(), conversation_id=room_uuid,
                sender_id=uuid.UUID(str(sender_id)),
                content="", message_type="post_share",
                shared_post_id=payload.post_id,
                created_at=datetime.now(timezone.utc),
            )
            db.add(msg)
            conv.last_message_preview = "📤 Shared a post"
            conv.last_message_at      = datetime.now(timezone.utc)
            db.commit()
            db.refresh(msg)

            await sio.emit("new_message", {
                "id":              str(msg.id),
                "sender_id":       str(sender_id),
                "conversation_id": str(conv.id),
                "message_type":    "post_share",
                "shared_post_id":  str(payload.post_id),
                "post_data":       post_data,
                "content":         "",
                "created_at":      msg.created_at.isoformat(),
                "media":           [],
                "reactions":       [],
            }, room=room_id)
            sent_count += 1

        return {"success": True, "sent_to": sent_count}

    except HTTPException:
        raise
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/share-recipients")
def get_share_recipients(
    db:           Session = Depends(get_db),
    current_user: User    = Depends(get_current_user),
):
    if not current_user:
        raise HTTPException(status_code=401)
    following = (
        db.query(User)
        .join(Follow, Follow.following_id == User.id)
        .filter(Follow.follower_id == current_user.id)
        .limit(30)
        .all()
    )
    return [
        {
            "id":        str(u.id),
            "username":  u.username,
            "avatar":    u.profile.avatar if u.profile else None,
            "full_name": u.profile.full_name if u.profile else None,
        }
        for u in following
    ]


# ═══════════════════════════════════════════════════════════════
# HOME FEED  — /home/feed?page=N  (infinite scroll alias)
# ═══════════════════════════════════════════════════════════════

home_feed_router = APIRouter(prefix="/home")


@home_feed_router.get("/feed", name="home_feed_json")
async def home_feed_json(
    request:      Request,
    page:         int     = 1,
    limit:        int     = 10,
    db:           Session = Depends(get_db),
    current_user: User    = Depends(get_current_user),
):
    return await posts_feed_json(
        request=request, page=page, limit=limit,
        db=db, current_user=current_user,
    )


# ═══════════════════════════════════════════════════════════════
# HOME PAGE  — /home/  (redirect to feed)
# ═══════════════════════════════════════════════════════════════

@home_feed_router.get("/", response_class=HTMLResponse, name="home_page")
async def home_page(
    request:      Request,
    db:           Session = Depends(get_db),
    current_user: User    = Depends(get_current_user),
):
    """
    /home/ → same as /posts/  (home feed HTML page).
    Reuses posts_home so template renders identically.
    """
    return await posts_home(request=request, db=db, current_user=current_user)


# ═══════════════════════════════════════════════════════════════
# API ROUTER  — /api/posts/...  and  /api/hashtags/...  and
#               /api/users/search  and  /api/notifications/...
# ═══════════════════════════════════════════════════════════════

api_router = APIRouter(prefix="/api")


# ── POST REPORT (API path used by JS) ────────────────────────
@api_router.post("/posts/{post_id}/report", name="api_report_post")
async def api_report_post(
    post_id:      int,
    payload:      ReportPayload,
    db:           Session = Depends(get_db),
    current_user: User    = Depends(get_current_user),
):
    """Proxy to main report_post — same logic, different URL prefix."""
    return await report_post(
        post_id=post_id, payload=payload,
        db=db, current_user=current_user,
    )


# ── HASHTAG SEARCH ────────────────────────────────────────────
@api_router.get("/hashtags/search", name="hashtag_search")
async def hashtag_search(
    q:     str     = "",
    limit: int     = 8,
    db:    Session = Depends(get_db),
):
    """
    Search hashtags by prefix.
    Returns: [{tag, use_count}]
    Used by create_post.html caption field.
    """
    if not HAS_HASHTAGS:
        return JSONResponse([])

    q = q.lower().strip()
    query = db.query(Hashtag)
    if q:
        query = query.filter(Hashtag.tag.ilike(f"{q}%"))
    results = (
        query.order_by(Hashtag.use_count.desc())
        .limit(limit)
        .all()
    )
    return JSONResponse([
        {"tag": h.tag, "use_count": h.use_count or 0}
        for h in results
    ])


# ── USER SEARCH ───────────────────────────────────────────────
@api_router.get("/users/search", name="user_search")
async def user_search(
    q:            str     = "",
    limit:        int     = 7,
    db:           Session = Depends(get_db),
    current_user: User    = Depends(get_current_user),
):
    """
    Search users by username/full_name prefix.
    Returns: [{id, username, full_name, avatar}]
    Used by create_post.html tag people field.
    """
    if not q.strip():
        return JSONResponse([])

    users = (
        db.query(User)
        .join(User.profile, isouter=True)
        .filter(
            User.username.ilike(f"%{q}%"),
            User.id != current_user.id,
        )
        .limit(limit)
        .all()
    )

    return JSONResponse([
        {
            "id":        str(u.id),
            "username":  u.username,
            "full_name": u.profile.full_name if u.profile else "",
            "avatar":    u.profile.avatar if u.profile else None,
        }
        for u in users
    ])


# ── NOTIFICATION UNREAD COUNT ─────────────────────────────────
@api_router.get("/notifications/unread-count", name="notifications_unread_count")
async def notifications_unread_count(
    db:           Session = Depends(get_db),
    current_user: User    = Depends(get_current_user),
):
    """
    Returns unread notification count for current user.
    Polled every 30s by home.html.
    """
    if not current_user:
        raise HTTPException(status_code=401)

    count = 0
    if HAS_NOTIFICATIONS:
        try:
            count = (
                db.query(Notification)
                .filter_by(receiver_id=current_user.id, is_read=False)
                .count()
            )
        except Exception:
            count = 0

    return JSONResponse({"count": count})