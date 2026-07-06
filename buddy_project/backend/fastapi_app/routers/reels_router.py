"""
reels_router.py — FINAL COMPLETE VERSION
==========================================
All fixes applied:
1. _get_verified_uid — ORM based (no text() UUID issue)
2. Notifications — raw SQL with correct DB columns (type, not notification_type)
3. No reel_id in notifications (column doesn't exist)
4. Separate commits for comment + notification
"""

import json
import uuid
import shutil
import subprocess
from pathlib import Path
from typing import Optional
from datetime import datetime

from fastapi import (
    APIRouter, Depends, HTTPException, File, UploadFile,
    Form, Query, status, Request,
)
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import desc, text as sql_text

from backend.fastapi_app.core.database import get_db
from backend.fastapi_app.core.security import get_current_user
from backend.fastapi_app.models.user import User
from backend.fastapi_app.models.core import Reel, ReelClip
from backend.fastapi_app.models.media import (
    AudioTrack, ReelAudio, ArEffect, ReelOverlay, MediaProcessingJob,
)
from backend.fastapi_app.models.social import (
    Reaction, ReelComment, ReelCommentLike, Save, SaveCollection, CloseFriend,
)
from backend.fastapi_app.models.discovery import Hashtag, ReelHashtag, Mention
from backend.fastapi_app.models.analytics_safety import (
    ReelView, ReelAnalyticsDaily, UserBlock, Report, SavedAudio,
)
from backend.fastapi_app.models.creator import (
    Product, ReelProductTag, AffiliateLink, BrandedContent, CreatorEarning,
)
from backend.fastapi_app.models.enums import (
    ReelStatus, VisibilityType, ReactionType, ReportReason,
    NotificationType, ViewSource,
)

page_router = APIRouter(tags=["reel-pages"])
router      = APIRouter(prefix="/api/reels", tags=["reels"])

UPLOAD_DIR = Path("media/reels")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
templates  = Jinja2Templates(directory="frontend/templates")


# ══════════════════════════════════════════════════════════
# HELPERS
# ══════════════════════════════════════════════════════════

def _safe_uuid(val) -> Optional[uuid.UUID]:
    if val is None:
        return None
    if isinstance(val, uuid.UUID):
        return val
    try:
        return uuid.UUID(str(val))
    except (ValueError, AttributeError):
        return None


def _user_uuid(user: User) -> uuid.UUID:
    if isinstance(user.id, uuid.UUID):
        return user.id
    return uuid.UUID(str(user.id))


def _get_verified_uid(current_user: User, db: Session) -> uuid.UUID:
    """
    ORM-based verification — no text() UUID cast issues.
    Fallback: username → email
    """
    uid = _user_uuid(current_user)

    if db.query(User).filter(User.id == uid).first():
        return uid

    if getattr(current_user, 'username', None):
        fresh = db.query(User).filter(User.username == current_user.username).first()
        if fresh:
            return _user_uuid(fresh)

    if getattr(current_user, 'email', None):
        fresh = db.query(User).filter(User.email == current_user.email).first()
        if fresh:
            return _user_uuid(fresh)

    raise HTTPException(
        status_code=401,
        detail="User not found. Please logout and login again."
    )


def _send_notification(db: Session, receiver_id: uuid.UUID, sender_id: uuid.UUID,
                        notif_type: str, content: str):
    """
    Raw SQL notification insert — uses actual DB columns:
    (receiver_id, sender_id, type, content, is_read)
    NOT notification_type, NOT reel_id (columns don't exist)
    """
    try:
        db.execute(
            sql_text("""
                INSERT INTO notifications
                    (receiver_id, sender_id, type, content, is_read)
                VALUES
                    (:receiver_id, :sender_id, :type, :content, false)
            """),
            {
                "receiver_id": str(receiver_id),
                "sender_id":   str(sender_id),
                "type":        notif_type,
                "content":     content,
            }
        )
        db.commit()
    except Exception:
        db.rollback()  # Notification fail — main action safe


def _merge_audio_with_video(
    video_path: Path, audio_path: Path, output_path: Path,
    trim_start: float = 0.0, trim_end: float = 0.0, speed: float = 1.0,
) -> bool:
    try:
        duration   = trim_end - trim_start if trim_end > trim_start else None
        vf_filters = []
        af_filters = []
        if speed != 1.0:
            vf_filters.append(f"setpts={1.0/speed}*PTS")
            if 0.5 <= speed <= 2.0:
                af_filters.append(f"atempo={speed}")
            elif speed < 0.5:
                af_filters.append(f"atempo=0.5,atempo={speed/0.5:.3f}")
            else:
                af_filters.append(f"atempo=2.0,atempo={speed/2.0:.3f}")
        cmd = ["ffmpeg", "-y", "-ss", str(trim_start), "-i", str(video_path),
               "-i", str(audio_path)]
        if duration:
            cmd += ["-t", str(duration)]
        if vf_filters:
            cmd += ["-vf", ",".join(vf_filters)]
        if af_filters:
            cmd += ["-filter:a", ",".join(af_filters)]
        cmd += ["-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264",
                "-preset", "fast", "-crf", "23", "-c:a", "aac",
                "-b:a", "192k", "-movflags", "+faststart", "-shortest",
                str(output_path)]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        return result.returncode == 0
    except Exception:
        return False


# ══════════════════════════════════════════════════════════
# PAGE ROUTES
# ══════════════════════════════════════════════════════════

@page_router.get("/reels/create")
async def reel_create_page(request: Request, current_user: User = Depends(get_current_user)):
    return templates.TemplateResponse("create.html", {"request": request, "user": current_user})

@page_router.get("/reels")
async def reel_feed_page(request: Request, current_user: User = Depends(get_current_user)):
    return templates.TemplateResponse("view.html", {"request": request, "user": current_user})



@page_router.get("/reels/{reel_id}")
async def reel_detail_page(
    reel_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid  = _user_uuid(current_user)
    reel = (
        db.query(Reel)
        .options(
            joinedload(Reel.user).joinedload(User.profile),
            joinedload(Reel.hashtags).joinedload(ReelHashtag.hashtag),
            joinedload(Reel.audio).joinedload(ReelAudio.audio_track),
        )
        .filter(
            Reel.id == _safe_uuid(reel_id),
            Reel.status == ReelStatus.published,
        )
        .first()
    )
    if not reel:
        raise HTTPException(status_code=404, detail="Reel not found")

    # View count increment
    reel.views_count = (reel.views_count or 0) + 1
    db.commit()

    # Is following reel owner?
    from backend.fastapi_app.models.follow import Follow
    from sqlalchemy import func
    is_following = db.query(Follow).filter(
        Follow.follower_id  == uid,
        Follow.following_id == reel.user_id,
    ).first() is not None

    followers_count = (
        db.query(func.count(Follow.follower_id))
        .filter(Follow.following_id == reel.user_id)
        .scalar()
    ) or 0

    my_reaction = db.query(Reaction).filter(
        Reaction.reel_id == reel.id,
        Reaction.user_id == uid,
    ).first()

    is_saved = db.query(Save).filter(
        Save.reel_id == reel.id,
        Save.user_id == uid,
    ).first() is not None

    return templates.TemplateResponse("detail.html", {
        "request":         request,
        "user":            current_user,
        "reel":            reel,
        "reel_dict":       reel_to_dict(reel, uid, db),
        "is_following":    is_following,
        "followers_count": followers_count,
        "my_reaction":     my_reaction.reaction_type.value if my_reaction else None,
        "is_saved":        is_saved,
    })


# ══════════════════════════════════════════════════════════
# REEL TO DICT
# ══════════════════════════════════════════════════════════

def reel_to_dict(reel: Reel, current_user_id: uuid.UUID, db: Session) -> dict:
    author = reel.user
    author_dict = {}
    if author:
        author_dict = {
            "id":       str(author.id),
            "username": author.username,
            "profile":  {
                "avatar":    author.profile.avatar    if author.profile else None,
                "full_name": author.profile.full_name if author.profile else None,
            } if author.profile else None,
        }

    hashtags     = [{"id": str(rh.hashtag.id), "tag": rh.hashtag.tag} for rh in reel.hashtags]
    product_tags = []
    for pt in reel.product_tags:
        p = pt.product
        product_tags.append({
            "product_id": str(pt.product_id),
            "product": {
                "name":  p.name       if p else "",
                "price": str(p.price) if p and p.price else "0",
                "image": p.image_url  if p else None,
            },
        })
    overlays    = [{"content": o.content} for o in reel.overlays]
    audio_track = None
    if reel.audio and reel.audio.audio_track:
        at = reel.audio.audio_track
        audio_track = {
            "id":          str(at.id),
            "title":       at.title,
            "artist":      at.artist_name or "",
            "cover_image": at.cover_url   or None,
            "file_url":    at.audio_url   or None,
        }

    uid          = current_user_id
    my_reaction  = db.query(Reaction).filter(Reaction.reel_id == reel.id, Reaction.user_id == uid).first()
    is_saved     = db.query(Save).filter(Save.reel_id == reel.id, Save.user_id == uid).first() is not None
    from backend.fastapi_app.models.follow import Follow
    is_following = db.query(Follow).filter(Follow.follower_id == uid, Follow.following_id == reel.user_id).first() is not None
    collab_user  = None
    if reel.collab_user_id:
        cu = db.query(User).filter(User.id == reel.collab_user_id).first()
        if cu:
            collab_user = {"id": str(cu.id), "username": cu.username}

    return {
        "id":               str(reel.id),
        "user_id":          str(reel.user_id),
        "author":           author_dict,
        "video_url":        reel.video_url,
        "thumbnail_url":    reel.thumbnail_url,
        "caption":          reel.caption  or "",
        "location":         reel.location or "",
        "status":           reel.status.value     if reel.status     else "published",
        "visibility":       reel.visibility.value if reel.visibility else "public",
        "duration_seconds": reel.duration_seconds,
        "views_count":      reel.views_count    or 0,
        "likes_count":      reel.likes_count    or 0,
        "comments_count":   reel.comments_count or 0,
        "shares_count":     reel.shares_count   or 0,
        "saves_count":      reel.saves_count    or 0,
        "allow_comments":   reel.allow_comments,
        "allow_remix":      reel.allow_remix,
        "allow_download":   reel.allow_download,
        "show_like_count":  reel.show_like_count,
        "is_branded_content": reel.is_branded_content,
        "created_at":       reel.created_at.isoformat()   if reel.created_at   else None,
        "published_at":     reel.published_at.isoformat() if reel.published_at else None,
        "hashtags":         hashtags,
        "product_tags":     product_tags,
        "overlays":         overlays,
        "audio_track":      audio_track,
        "my_reaction":      my_reaction.reaction_type.value if my_reaction else None,
        "is_saved":         is_saved,
        "is_following":     is_following,
        "collab_user":      collab_user,
    }


# ══════════════════════════════════════════════════════════
# FEED
# ══════════════════════════════════════════════════════════

@router.get("/feed")
async def get_reel_feed(
    page: int = Query(1, ge=1),
    limit: int = Query(12, ge=1, le=50),
    hashtag: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid    = _user_uuid(current_user)
    offset = (page - 1) * limit
    q = (
        db.query(Reel)
        .filter(Reel.status == ReelStatus.published, Reel.visibility == VisibilityType.public)
        .options(
            joinedload(Reel.user).joinedload(User.profile),
            joinedload(Reel.hashtags).joinedload(ReelHashtag.hashtag),
            joinedload(Reel.product_tags).joinedload(ReelProductTag.product),
            joinedload(Reel.overlays),
            joinedload(Reel.audio).joinedload(ReelAudio.audio_track),
        )
        .order_by(desc(Reel.created_at))
    )
    if hashtag:
        ht = db.query(Hashtag).filter(Hashtag.tag == hashtag.lstrip("#")).first()
        if not ht:
            return []
        q = q.join(ReelHashtag, ReelHashtag.reel_id == Reel.id).filter(ReelHashtag.hashtag_id == ht.id)
    return [reel_to_dict(r, uid, db) for r in q.offset(offset).limit(limit).all()]


@router.get("/trending")
async def get_trending_reels(
    limit: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid  = _user_uuid(current_user)
    rows = (
        db.query(Reel)
        .filter(Reel.status == ReelStatus.published)
        .options(
            joinedload(Reel.user).joinedload(User.profile),
            joinedload(Reel.hashtags).joinedload(ReelHashtag.hashtag),
            joinedload(Reel.product_tags).joinedload(ReelProductTag.product),
            joinedload(Reel.overlays),
            joinedload(Reel.audio).joinedload(ReelAudio.audio_track),
        )
        .order_by(desc(Reel.views_count), desc(Reel.likes_count))
        .limit(limit).all()
    )
    return [reel_to_dict(r, uid, db) for r in rows]


@router.get("/user/{username}")
async def get_user_reels(
    username: str,
    page: int = Query(1, ge=1),
    limit: int = Query(12, ge=1, le=50),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    user = db.query(User).filter(User.username == username).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    uid    = _user_uuid(current_user)
    offset = (page - 1) * limit
    rows   = (
        db.query(Reel)
        .filter(Reel.user_id == user.id, Reel.status == ReelStatus.published)
        .options(
            joinedload(Reel.user).joinedload(User.profile),
            joinedload(Reel.hashtags).joinedload(ReelHashtag.hashtag),
            joinedload(Reel.product_tags).joinedload(ReelProductTag.product),
            joinedload(Reel.overlays),
            joinedload(Reel.audio).joinedload(ReelAudio.audio_track),
        )
        .order_by(desc(Reel.created_at))
        .offset(offset).limit(limit).all()
    )
    return [reel_to_dict(r, uid, db) for r in rows]


# ══════════════════════════════════════════════════════════
# AUDIO
# ══════════════════════════════════════════════════════════

@router.get("/audio-tracks")
async def get_audio_tracks(
    q: Optional[str] = Query(None),
    limit: int = Query(20, ge=1, le=50),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(AudioTrack).filter(AudioTrack.is_active == True)
    if q:
        query = query.filter(
            (AudioTrack.title.ilike(f"%{q}%")) | (AudioTrack.artist_name.ilike(f"%{q}%"))
        )
    tracks = query.order_by(desc(AudioTrack.use_count)).limit(limit).all()
    return [
        {
            "id":               str(t.id),
            "title":            t.title,
            "artist":           t.artist_name    or "",
            "duration_seconds": t.duration_seconds,
            "file_url":         t.audio_url      or "",
            "cover_image":      t.cover_url      or "",
            "usage_count":      t.use_count      or 0,
        }
        for t in tracks
    ]


@router.post("/audio-tracks/{track_id}/save")
async def save_audio_track(
    track_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid      = _get_verified_uid(current_user, db)
    track_id = _safe_uuid(track_id)
    existing = db.query(SavedAudio).filter(
        SavedAudio.user_id == uid, SavedAudio.audio_track_id == track_id
    ).first()
    if existing:
        db.delete(existing); action = "removed"
    else:
        db.add(SavedAudio(user_id=uid, audio_track_id=track_id)); action = "saved"
    db.commit()
    return {"action": action}


@router.get("/proxy-audio")
async def proxy_audio(url: str = Query(...), current_user: User = Depends(get_current_user)):
    import httpx
    allowed = ("https://audio-ssl.itunes.apple.com", "https://a1.mzstatic.com")
    if not any(url.startswith(a) for a in allowed):
        raise HTTPException(status_code=400, detail="URL not allowed")
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(url)
            if resp.status_code != 200:
                raise HTTPException(status_code=502, detail="Upstream fetch failed")
            from fastapi.responses import Response
            return Response(content=resp.content,
                            media_type=resp.headers.get("content-type", "audio/mpeg"))
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="Audio fetch timeout")


@router.get("/ar-effects")
async def get_ar_effects(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    effects = db.query(ArEffect).filter(ArEffect.is_active == True).all()
    return [{"id": str(e.id), "name": e.name,
             "preview_image": e.preview_image_url, "category": e.category} for e in effects]


@router.get("/products")
async def get_user_products(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    uid      = _get_verified_uid(current_user, db)
    products = db.query(Product).filter(Product.seller_id == uid, Product.is_active == True).all()
    return [{"id": str(p.id), "name": p.name,
             "price": str(p.price) if p.price else "0", "image": p.image_url} for p in products]


# ══════════════════════════════════════════════════════════
# COMMENTS
# ══════════════════════════════════════════════════════════

@router.get("/{reel_id}/comments")
async def get_reel_comments(
    reel_id: str,
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=50),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid      = _user_uuid(current_user)
    reel_uid = _safe_uuid(reel_id)
    offset   = (page - 1) * limit
    comments = (
        db.query(ReelComment)
        .filter(ReelComment.reel_id == reel_uid, ReelComment.parent_comment_id == None)
        .options(joinedload(ReelComment.user).joinedload(User.profile))
        .order_by(desc(ReelComment.created_at))
        .offset(offset).limit(limit).all()
    )

    def c_dict(c):
        u           = c.user
        likes_count = db.query(ReelCommentLike).filter(ReelCommentLike.comment_id == c.id).count()
        my_liked    = db.query(ReelCommentLike).filter(
            ReelCommentLike.comment_id == c.id,
            ReelCommentLike.user_id    == uid,
        ).first() is not None
        return {
            "id":          str(c.id),
            "content":     c.content,
            "created_at":  c.created_at.isoformat() if c.created_at else None,
            "likes_count": likes_count,
            "my_liked":    my_liked,
            "parent_id":   str(c.parent_comment_id) if c.parent_comment_id else None,
            "user": {
                "id":       str(u.id),
                "username": u.username,
                "profile":  {"avatar": u.profile.avatar if u.profile else None},
            } if u else {},
        }

    return [c_dict(c) for c in comments]


@router.post("/{reel_id}/comments", status_code=status.HTTP_201_CREATED)
async def post_reel_comment(
    reel_id: str,
    content: str = Form(...),
    parent_id: Optional[str] = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid      = _get_verified_uid(current_user, db)
    reel_uid = _safe_uuid(reel_id)

    reel = db.query(Reel).filter(Reel.id == reel_uid).first()
    if not reel:
        raise HTTPException(status_code=404, detail="Reel not found")
    if not reel.allow_comments:
        raise HTTPException(status_code=403, detail="Comments disabled")

    # Step 1: Comment — clean commit
    comment = ReelComment(
        reel_id           = reel.id,
        user_id           = uid,
        content           = content.strip(),
        parent_comment_id = _safe_uuid(parent_id),
    )
    db.add(comment)
    reel.comments_count = (reel.comments_count or 0) + 1
    db.commit()
    db.refresh(comment)

    # Step 2: Notification — separate commit, ignore failure
    if str(reel.user_id) != str(uid):
        _send_notification(
            db           = db,
            receiver_id  = reel.user_id,
            sender_id    = uid,
            notif_type   = "comment",
            content      = f"{current_user.username} commented on your reel",
        )

    avatar = None
    try:
        avatar = current_user.profile.avatar if current_user.profile else None
    except Exception:
        pass

    return {
        "id":         str(comment.id),
        "content":    comment.content,
        "created_at": comment.created_at.isoformat(),
        "user": {
            "id":       str(uid),
            "username": current_user.username,
            "profile":  {"avatar": avatar},
        },
    }


@router.delete("/comments/{comment_id}")
async def delete_reel_comment(
    comment_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid     = _get_verified_uid(current_user, db)
    cmt_uid = _safe_uuid(comment_id)
    comment = db.query(ReelComment).filter(
        ReelComment.id == cmt_uid, ReelComment.user_id == uid
    ).first()
    if not comment:
        raise HTTPException(status_code=404, detail="Comment not found")
    reel = db.query(Reel).filter(Reel.id == comment.reel_id).first()
    if reel:
        reel.comments_count = max(0, (reel.comments_count or 1) - 1)
    db.delete(comment)
    db.commit()
    return {"status": "deleted"}


@router.post("/comments/{comment_id}/like")
async def like_reel_comment(
    comment_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid      = _get_verified_uid(current_user, db)
    cmt_uid  = _safe_uuid(comment_id)
    existing = db.query(ReelCommentLike).filter(
        ReelCommentLike.comment_id == cmt_uid,
        ReelCommentLike.user_id    == uid,
    ).first()
    if existing:
        db.delete(existing); action = "unliked"
    else:
        db.add(ReelCommentLike(comment_id=cmt_uid, user_id=uid)); action = "liked"
    try:
        db.commit()
    except Exception:
        db.rollback()
    return {"action": action}


# ══════════════════════════════════════════════════════════
# DRAFT
# ══════════════════════════════════════════════════════════

@router.post("/draft", status_code=status.HTTP_201_CREATED)
async def save_draft(
    video_file: UploadFile = File(None),
    caption: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid       = _get_verified_uid(current_user, db)
    video_url = None
    if video_file:
        ext      = Path(video_file.filename).suffix or ".mp4"
        filename = f"draft_{uuid.uuid4()}{ext}"
        with open(UPLOAD_DIR / filename, "wb") as f:
            shutil.copyfileobj(video_file.file, f)
        video_url = f"/media/reels/{filename}"
    reel = Reel(
        user_id=uid, video_url=video_url or "", caption=caption,
        status=ReelStatus.draft, visibility=VisibilityType.public,
    )
    db.add(reel); db.commit()
    return {"id": str(reel.id), "status": "draft"}


# ══════════════════════════════════════════════════════════
# CREATE REEL
# ══════════════════════════════════════════════════════════

@router.post("", status_code=status.HTTP_201_CREATED)
async def create_reel(
    video_file:          UploadFile           = File(...),
    mixed_audio_file:    Optional[UploadFile] = File(None),
    status_field:        str                  = Form("published"),
    visibility:          str                  = Form("public"),
    caption:             str                  = Form(""),
    location:            str                  = Form(""),
    speed:               float                = Form(1.0),
    trim_start:          float                = Form(0.0),
    trim_end:            float                = Form(0.0),
    keep_original_audio: bool                 = Form(True),
    audio_mix:           int                  = Form(50),
    allow_comments:      bool                 = Form(True),
    show_likes:          bool                 = Form(True),
    allow_remix:         bool                 = Form(True),
    allow_download:      bool                 = Form(True),
    share_to_feed:       bool                 = Form(True),
    auto_captions:       bool                 = Form(False),
    is_branded_content:  bool                 = Form(False),
    audio_track_id:      Optional[str]        = Form(None),
    audio_track_name:    Optional[str]        = Form(None),
    audio_artist:        Optional[str]        = Form(None),
    audio_artwork:       Optional[str]        = Form(None),
    audio_preview_url:   Optional[str]        = Form(None),
    ar_effect_id:        Optional[str]        = Form(None),
    collab_user_id:      Optional[str]        = Form(None),
    brand_partner:       Optional[str]        = Form(None),
    hashtags:            str                  = Form("[]"),
    overlays:            str                  = Form("[]"),
    stickers:            str                  = Form("[]"),
    product_ids:         str                  = Form("[]"),
    db:                  Session              = Depends(get_db),
    current_user:        User                 = Depends(get_current_user),
):
    uid = _get_verified_uid(current_user, db)

    ext          = Path(video_file.filename).suffix or ".mp4"
    raw_filename = f"raw_{uuid.uuid4()}{ext}"
    raw_path     = UPLOAD_DIR / raw_filename
    with open(raw_path, "wb") as f:
        shutil.copyfileobj(video_file.file, f)

    final_filename = f"{uuid.uuid4()}.mp4"
    final_path     = UPLOAD_DIR / final_filename

    if mixed_audio_file:
        audio_path = UPLOAD_DIR / f"audio_{uuid.uuid4()}.wav"
        with open(audio_path, "wb") as f:
            shutil.copyfileobj(mixed_audio_file.file, f)
        if not _merge_audio_with_video(raw_path, audio_path, final_path, trim_start, trim_end, speed):
            shutil.copy(raw_path, final_path)
        try: audio_path.unlink()
        except: pass
    else:
        shutil.copy(raw_path, final_path)
    try: raw_path.unlink()
    except: pass

    video_url = f"/media/reels/{final_filename}"

    try:    reel_status = ReelStatus(status_field)
    except: reel_status = ReelStatus.published
    try:    vis = VisibilityType(visibility)
    except: vis = VisibilityType.public

    now  = datetime.utcnow()
    reel = Reel(
        user_id=uid, video_url=video_url, caption=caption.strip(),
        location=location.strip() or None, status=reel_status, visibility=vis,
        allow_comments=allow_comments, show_like_count=show_likes,
        allow_remix=allow_remix, allow_download=allow_download,
        is_branded_content=is_branded_content,
        ar_effect_id=_safe_uuid(ar_effect_id),
        collab_user_id=_safe_uuid(collab_user_id),
        views_count=0, likes_count=0, comments_count=0,
        shares_count=0, saves_count=0,
        created_at=now, updated_at=now,
        published_at=now if reel_status == ReelStatus.published else None,
    )
    db.add(reel)
    db.flush()

    resolved_track_id = None
    if audio_track_name and audio_track_name.strip():
        try:
            has_ext        = hasattr(AudioTrack, "external_id")
            existing_track = None
            if has_ext and audio_track_id:
                existing_track = db.query(AudioTrack).filter(
                    AudioTrack.external_id == audio_track_id.strip()
                ).first()
            if existing_track:
                resolved_track_id = existing_track.id
                try: existing_track.use_count = (existing_track.use_count or 0) + 1
                except: pass
            else:
                new_track = AudioTrack(
                    title=audio_track_name.strip(),
                    artist_name=(audio_artist or "").strip(),
                    cover_url=audio_artwork or None,
                    audio_url=audio_preview_url or None,
                    is_active=True, use_count=1,
                )
                if has_ext and audio_track_id:
                    new_track.external_id = audio_track_id.strip()
                db.add(new_track); db.flush()
                resolved_track_id = new_track.id
            db.add(ReelAudio(
                reel_id=reel.id, audio_track_id=resolved_track_id,
                original_volume=1.0 if keep_original_audio else 0.0,
                music_volume=audio_mix / 100.0,
            ))
        except Exception:
            resolved_track_id = None

    try:    tag_names = json.loads(hashtags)
    except: tag_names = []
    for name in tag_names[:30]:
        name = name.strip().lower().lstrip("#")[:100]
        if not name:
            continue
        ht = db.query(Hashtag).filter(Hashtag.tag == name).first()
        if not ht:
            ht = Hashtag(tag=name)
            db.add(ht)
            db.flush()
        db.add(ReelHashtag(reel_id=reel.id, hashtag_id=ht.id))

    try:    overlay_list = json.loads(overlays)
    except: overlay_list = []
    for t in overlay_list:
        if isinstance(t, str) and t.strip():
            db.add(ReelOverlay(reel_id=reel.id, content=t.strip()))

    try:    prod_ids = json.loads(product_ids)
    except: prod_ids = []
    for pid in prod_ids:
        p_uuid = _safe_uuid(pid)
        if p_uuid:
            db.add(ReelProductTag(reel_id=reel.id, product_id=p_uuid))

    if is_branded_content and brand_partner:
        partner = db.query(User).filter(User.username == brand_partner).first()
        if partner:
            db.add(BrandedContent(reel_id=reel.id, brand_partner_id=partner.id))

    if collab_user_id:
        _send_notification(
            db=db, receiver_id=_safe_uuid(collab_user_id), sender_id=uid,
            notif_type="collab",
            content=f"{current_user.username} invited you to collaborate",
        )

    db.commit(); db.refresh(reel)
    return {
        "id":               str(reel.id),
        "video_url":        reel.video_url,
        "status":           reel.status.value,
        "published_at":     reel.published_at.isoformat() if reel.published_at else None,
        "share_to_feed":    share_to_feed,
        "has_audio":        resolved_track_id is not None,
        "audio_track_name": audio_track_name or "",
    }


# ══════════════════════════════════════════════════════════
# SINGLE / DELETE / ANALYTICS
# ══════════════════════════════════════════════════════════

@router.get("/{reel_id}")
async def get_reel(
    reel_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid  = _user_uuid(current_user)
    reel = db.query(Reel).filter(Reel.id == _safe_uuid(reel_id)).first()
    if not reel:
        raise HTTPException(status_code=404, detail="Reel not found")
    return reel_to_dict(reel, uid, db)


@router.delete("/{reel_id}")
async def delete_reel(
    reel_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid  = _get_verified_uid(current_user, db)
    reel = db.query(Reel).filter(Reel.id == _safe_uuid(reel_id), Reel.user_id == uid).first()
    if not reel:
        raise HTTPException(status_code=404, detail="Reel not found")
    db.delete(reel); db.commit()
    return {"status": "deleted"}


@router.get("/{reel_id}/analytics")
async def get_reel_analytics(
    reel_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid  = _user_uuid(current_user)
    reel = db.query(Reel).filter(Reel.id == _safe_uuid(reel_id), Reel.user_id == uid).first()
    if not reel:
        raise HTTPException(status_code=404, detail="Reel not found")
    daily = (
        db.query(ReelAnalyticsDaily)
        .filter(ReelAnalyticsDaily.reel_id == reel.id)
        .order_by(desc(ReelAnalyticsDaily.date))
        .limit(30).all()
    )
    return {
        "reel_id":        str(reel.id),
        "total_views":    reel.views_count    or 0,
        "total_likes":    reel.likes_count    or 0,
        "total_comments": reel.comments_count or 0,
        "total_shares":   reel.shares_count   or 0,
        "total_saves":    reel.saves_count    or 0,
        "daily": [
            {"date": d.date.isoformat(), "views": d.views or 0, "likes": d.likes or 0,
             "comments": d.comments or 0, "shares": d.shares or 0, "reach": d.reach or 0}
            for d in daily
        ],
    }


# ══════════════════════════════════════════════════════════
# REACT
# ══════════════════════════════════════════════════════════

@router.post("/{reel_id}/react")
async def react_to_reel(
    reel_id: str,
    reaction_type: str = Form("like"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid      = _get_verified_uid(current_user, db)
    reel_uid = _safe_uuid(reel_id)
    reel     = db.query(Reel).filter(Reel.id == reel_uid).first()
    if not reel:
        raise HTTPException(status_code=404, detail="Reel not found")

    existing = db.query(Reaction).filter(
        Reaction.reel_id == reel.id, Reaction.user_id == uid
    ).first()

    if existing:
        db.delete(existing)
        reel.likes_count = max(0, (reel.likes_count or 1) - 1)
        action = "removed"
    else:
        try:    rt = ReactionType(reaction_type)
        except: rt = ReactionType.like
        db.add(Reaction(reel_id=reel.id, user_id=uid, reaction_type=rt))
        reel.likes_count = (reel.likes_count or 0) + 1
        action = "added"
        if str(reel.user_id) != str(uid):
            _send_notification(
                db=db, receiver_id=reel.user_id, sender_id=uid,
                notif_type="like",
                content=f"{current_user.username} liked your reel",
            )

    try:
        db.commit()
    except Exception:
        db.rollback()
        return {"action": action, "likes_count": reel.likes_count or 0}

    return {"action": action, "likes_count": reel.likes_count}


# ══════════════════════════════════════════════════════════
# VIEW
# ══════════════════════════════════════════════════════════

@router.post("/{reel_id}/view")
async def track_view(
    reel_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid      = _get_verified_uid(current_user, db)
    reel_uid = _safe_uuid(reel_id)
    reel     = db.query(Reel).filter(Reel.id == reel_uid).first()
    if not reel:
        raise HTTPException(status_code=404, detail="Reel not found")
    view = db.query(ReelView).filter(
        ReelView.reel_id == reel.id, ReelView.viewer_id == uid
    ).first()
    if not view:
        db.add(ReelView(reel_id=reel.id, viewer_id=uid, source=ViewSource.feed))
        reel.views_count = (reel.views_count or 0) + 1
        try:
            db.commit()
        except Exception:
            db.rollback()
            return {"views_count": reel.views_count or 0}
    return {"views_count": reel.views_count or 0}


# ══════════════════════════════════════════════════════════
# SAVE
# ══════════════════════════════════════════════════════════

@router.post("/{reel_id}/save")
async def save_reel(
    reel_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid      = _get_verified_uid(current_user, db)
    reel_uid = _safe_uuid(reel_id)
    reel     = db.query(Reel).filter(Reel.id == reel_uid).first()
    if not reel:
        raise HTTPException(status_code=404, detail="Reel not found")
    existing = db.query(Save).filter(Save.reel_id == reel.id, Save.user_id == uid).first()
    if existing:
        db.delete(existing)
        reel.saves_count = max(0, (reel.saves_count or 1) - 1)
        action = "unsaved"
    else:
        db.add(Save(reel_id=reel.id, user_id=uid))
        reel.saves_count = (reel.saves_count or 0) + 1
        action = "saved"
    db.commit()
    return {"action": action, "saves_count": reel.saves_count}


# ══════════════════════════════════════════════════════════
# FOLLOW
# ══════════════════════════════════════════════════════════

@router.post("/{reel_id}/follow")
async def follow_from_reel(
    reel_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid      = _get_verified_uid(current_user, db)
    reel_uid = _safe_uuid(reel_id)
    reel     = db.query(Reel).filter(Reel.id == reel_uid).first()
    if not reel:
        raise HTTPException(status_code=404, detail="Reel not found")
    from backend.fastapi_app.models.follow import Follow
    from backend.fastapi_app.models.enums import FollowStatus
    existing = db.query(Follow).filter(
        Follow.follower_id == uid, Follow.following_id == reel.user_id
    ).first()
    if existing:
        db.delete(existing); action = "unfollowed"
    else:
        db.add(Follow(follower_id=uid, following_id=reel.user_id, status=FollowStatus.approved))
        action = "followed"
        if str(reel.user_id) != str(uid):
            _send_notification(
                db=db, receiver_id=reel.user_id, sender_id=uid,
                notif_type="follow",
                content=f"{current_user.username} started following you",
            )
    db.commit()
    return {"action": action}


# ══════════════════════════════════════════════════════════
# REPORT
# ══════════════════════════════════════════════════════════

@router.post("/{reel_id}/report")
async def report_reel(
    reel_id: str,
    reason: str = Form("spam"),
    description: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid = _get_verified_uid(current_user, db)
    try:    rr = ReportReason(reason)
    except: rr = ReportReason.spam
    db.add(Report(reporter_id=uid, reel_id=_safe_uuid(reel_id), reason=rr, description=description))
    db.commit()
    return {"status": "reported"}