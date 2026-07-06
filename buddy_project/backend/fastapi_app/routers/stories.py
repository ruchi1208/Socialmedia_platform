# backend/fastapi_app/routers/stories.py
# Complete Instagram-style story system
# ─────────────────────────────────────
# story_mentions.py REMOVE karo — all mention routes are here now

import os
import uuid
import shutil
import datetime
import json as _json

import httpx
from fastapi import (
    APIRouter, Request, Depends, HTTPException,
    UploadFile, File, Form, BackgroundTasks,
)
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session, joinedload

from backend.fastapi_app.core.database import get_db
from backend.fastapi_app.models.stories import (
    Story, StoryView, StoryReaction, StoryHide, StoryReport,
    StoryHighlight, StoryHighlightItem,
    StoryPollVote, StoryQuizAnswer, StoryQuestionReply,
    StoryMention, StoryPrivacy,
)
from backend.fastapi_app.models.social import CloseFriend
from backend.fastapi_app.models.user import User
from backend.fastapi_app.models.notification import Notification

router = APIRouter(prefix="/stories", tags=["Stories"])
templates = Jinja2Templates(directory="frontend/templates")

UPLOAD_DIR        = "frontend/static/uploads/stories"
ALLOWED_IMAGE_EXT = {"jpg", "jpeg", "png", "gif", "webp"}
ALLOWED_VIDEO_EXT = {"mp4", "mov", "avi", "webm"}


# ══════════════════════════════════════════════════════════════════════════════
# Socket.IO
# ══════════════════════════════════════════════════════════════════════════════

_sio = None

def set_socketio(sio):
    global _sio
    _sio = sio

async def _emit(event: str, data: dict, room: str = None):
    if _sio is None:
        return
    try:
        if room:
            await _sio.emit(event, data, room=room)
        else:
            await _sio.emit(event, data)
    except Exception as e:
        print(f"[Socket emit error] {event}: {e}")


# ══════════════════════════════════════════════════════════════════════════════
# Helpers
# ══════════════════════════════════════════════════════════════════════════════

def get_current_user(request: Request, db: Session) -> User:
    user_id = request.session.get("user_id")
    if not user_id:
        raise HTTPException(status_code=401, detail="Not authenticated")
    user = db.query(User).filter(User.id == uuid.UUID(str(user_id))).first()
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user


def _norm_story_url(url: str) -> str:
    """Normalize story media URL to /static/uploads/stories/... format."""
    if not url:
        return url
    if url.startswith(("/static/", "/media/")):
        return url
    filename = url.split("/")[-1]
    return f"/static/uploads/stories/{filename}"


def story_to_dict(story: Story, viewer_id: uuid.UUID, db: Session) -> dict:
    viewed   = db.query(StoryView).filter(
        StoryView.story_id == story.id, StoryView.viewer_id == viewer_id
    ).first()
    reaction = db.query(StoryReaction).filter(
        StoryReaction.story_id == story.id, StoryReaction.user_id == viewer_id
    ).first()

    reactions_summary = {}
    for r in story.reactions:
        reactions_summary[r.emoji] = reactions_summary.get(r.emoji, 0) + 1

    poll_votes = {}
    for v in story.poll_votes:
        poll_votes[v.option_index] = poll_votes.get(v.option_index, 0) + 1

    overlays_out = []
    for ov in (story.overlays or []):
        if ov.get("type") == "mention":
            uid_str = ov.get("userId", "")
            if uid_str:
                try:
                    mention_row = db.query(StoryMention).filter(
                        StoryMention.story_id == story.id,
                        StoryMention.mentioned_user_id == uuid.UUID(uid_str),
                        StoryMention.status == "accepted",
                    ).first()
                    if mention_row or str(story.author_id) == str(viewer_id):
                        overlays_out.append(ov)
                except Exception:
                    overlays_out.append(ov)
            else:
                overlays_out.append(ov)
        else:
            overlays_out.append(ov)

    return {
        "id":                story.id,
        "media_url":         _norm_story_url(story.media_url),
        "media_type":        story.media_type,
        "caption":           story.caption,
        "overlays":          overlays_out,
        "music_url":         story.music_url,
        "music_title":       story.music_title,
        "music_artist":      story.music_artist,
        "privacy":           story.privacy.value if story.privacy else "PUBLIC",
        "created_at":        story.created_at.isoformat(),
        "expires_at":        story.expires_at.isoformat(),
        "viewed":            bool(viewed),
        "views_count":       db.query(StoryView).filter(StoryView.story_id == story.id).count(),
        "reactions_summary": reactions_summary,
        "my_reaction":       reaction.emoji if reaction else None,
        "poll_votes":        poll_votes,
        "author": {
            "id":       str(story.author_id),
            "username": story.author.username,
            "avatar":   story.author.profile.avatar if story.author and story.author.profile else None,
        },
    }


def cleanup_expired_stories(db: Session):
    now     = datetime.datetime.now(datetime.timezone.utc)
    expired = db.query(Story).filter(
        Story.expires_at  <= now,
        Story.is_highlight == False,
        Story.is_archived  == False,
    ).all()
    for s in expired:
        try:
            filepath = s.media_url.replace("/static/", "frontend/static/", 1)
            if os.path.exists(filepath):
                os.remove(filepath)
        except Exception:
            pass
        db.delete(s)
    if expired:
        db.commit()


# Chat message helper for mention cards
async def _send_chat_mention_message(
    sender_id: str,
    recipient_id: str,
    message_type: str,
    meta: dict,
):
    """
    Mention request/accept → chat window માં card message send.
    chat.py ના sio, _room, get_or_create_conversation use.
    """
    try:
        from backend.fastapi_app.routers.chat import sio as chat_sio, _room, get_or_create_conversation
        from backend.fastapi_app.core.database import SessionLocal
        from backend.fastapi_app.models.messages import Message

        db = SessionLocal()
        try:
            conv = get_or_create_conversation(db, sender_id, recipient_id)
            msg = Message(
                id=uuid.uuid4(),
                conversation_id=conv.id,
                sender_id=uuid.UUID(sender_id),
                content="",
                created_at=datetime.datetime.now(datetime.timezone.utc),
            )
            # message_type field set (if column exists)
            if hasattr(msg, "message_type"):
                msg.message_type = message_type
            # metadata
            if hasattr(msg, "message_metadata"):
                import json
                msg.message_metadata = json.dumps(meta)

            db.add(msg)
            db.commit()
            db.refresh(msg)

            room_id = _room(sender_id, recipient_id)
            payload = {
                "id": str(msg.id),
                "sender_id": sender_id,
                "conversation_id": str(conv.id),
                "message_type": message_type,
                "created_at": msg.created_at.isoformat(),
                "content": "",
                "media": [],
                "reactions": [],
                **meta,
            }
            await chat_sio.emit("new_message", payload, room=room_id)
        finally:
            db.close()
    except Exception as e:
        print(f"[_send_chat_mention_message error] {e}")


# ══════════════════════════════════════════════════════════════════════════════
# PAGES
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/close-friends")
def close_friends_page(request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    return templates.TemplateResponse(
        "close_friend.html",
        {"request": request, "user": user}
    )


@router.get("/create")
def create_story_page(request: Request, db: Session = Depends(get_db)):
    user_id = request.session.get("user_id")
    if not user_id:
        return RedirectResponse(url="/auth/login")

    user = db.query(User).options(joinedload(User.profile)).filter(
        User.id == uuid.UUID(str(user_id))
    ).first()

    try:
        from backend.fastapi_app.models.follow import Follow
        followers = (
            db.query(User)
            .options(joinedload(User.profile))
            .join(Follow, Follow.follower_id == User.id)
            .filter(Follow.following_id == user.id)
            .all()
        )
        follower_ids   = [str(f.id) for f in followers]
        followers_data = [
            {
                "id":        str(f.id),
                "username":  f.username,
                "full_name": getattr(f, "full_name", None) or "",
                "avatar":    f.profile.avatar if f.profile else None,
            }
            for f in followers
        ]
    except Exception:
        follower_ids   = []
        followers_data = []

    return templates.TemplateResponse("create_story.html", {
        "request":        request,
        "user":           user,
        "follower_ids":   follower_ids,
        "followers_data": followers_data,
    })


@router.get("/view/{story_id}")
def view_story_page(story_id: int, request: Request, db: Session = Depends(get_db)):
    user_id = request.session.get("user_id")
    if not user_id:
        return RedirectResponse(url="/auth/login")

    story = db.query(Story).options(
        joinedload(Story.author).joinedload(User.profile)
    ).filter(Story.id == story_id).first()
    if not story:
        raise HTTPException(status_code=404, detail="Story not found")

    user = db.query(User).options(joinedload(User.profile)).filter(
        User.id == uuid.UUID(str(user_id))
    ).first()

    return templates.TemplateResponse("view_story.html", {
        "request":          request,
        "user":             user,
        "story":            story,
        "current_user_id":  str(user.id),
        "current_username": user.username,
        "current_avatar":   user.profile.avatar if user.profile else "",
    })


# ══════════════════════════════════════════════════════════════════════════════
# UPLOAD
# ══════════════════════════════════════════════════════════════════════════════

@router.post("/upload")
async def upload_story(
    request:          Request,
    background_tasks: BackgroundTasks,
    file:             UploadFile = File(...),
    caption:          str        = Form(""),
    privacy:          str        = Form("PUBLIC"),
    overlays:         str        = Form("[]"),
    music_url:        str        = Form(""),
    music_title:      str        = Form(""),
    music_artist:     str        = Form(""),
    db:               Session    = Depends(get_db),
):
    user = get_current_user(request, db)
    os.makedirs(UPLOAD_DIR, exist_ok=True)

    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in (file.filename or "") else "jpg"
    if ext not in ALLOWED_IMAGE_EXT | ALLOWED_VIDEO_EXT:
        return JSONResponse({"error": f"Unsupported file type: .{ext}"}, status_code=400)

    filename = f"{uuid.uuid4()}.{ext}"
    filepath = os.path.join(UPLOAD_DIR, filename)
    with open(filepath, "wb") as f:
        shutil.copyfileobj(file.file, f)

    media_type = "video" if ext in ALLOWED_VIDEO_EXT else "image"
    media_url  = f"/static/uploads/stories/{filename}"

    try:
        overlays_data = _json.loads(overlays) if overlays.strip() else []
    except Exception:
        overlays_data = []

    # Privacy: accept both frontend values and DB enum values
    privacy_map = {
        "public":        StoryPrivacy.PUBLIC,
        "PUBLIC":        StoryPrivacy.PUBLIC,
        "everyone":      StoryPrivacy.PUBLIC,
        "close_friends": StoryPrivacy.CLOSE_FRIENDS,
        "CLOSE_FRIENDS": StoryPrivacy.CLOSE_FRIENDS,
        "only_me":       StoryPrivacy.PRIVATE,
        "private":       StoryPrivacy.PRIVATE,
        "PRIVATE":       StoryPrivacy.PRIVATE,
    }
    privacy_enum = privacy_map.get(privacy, StoryPrivacy.PUBLIC)

    story = Story(
        author_id    = user.id,
        media_url    = media_url,
        media_type   = media_type,
        caption      = caption or None,
        overlays     = overlays_data,
        privacy      = privacy_enum,
        music_url    = music_url   or None,
        music_title  = music_title or None,
        music_artist = music_artist or None,
        expires_at   = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=24),
    )
    db.add(story)
    db.commit()
    db.refresh(story)
    background_tasks.add_task(cleanup_expired_stories, db)

    return JSONResponse({
        "status":     "ok",
        "story_id":   story.id,
        "media_url":  media_url,
        "expires_at": story.expires_at.isoformat(),
    })


# ══════════════════════════════════════════════════════════════════════════════
# FEED
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/feed")
def get_stories_feed(request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    now  = datetime.datetime.now(datetime.timezone.utc)

    all_stories = (
        db.query(Story)
        .options(
            joinedload(Story.author).joinedload(User.profile),
            joinedload(Story.views),
        )
        .filter(Story.expires_at > now, Story.is_archived == False)
        .order_by(Story.created_at.desc())
        .all()
    )

    close_friend_ids = {
        str(cf.friend_id)
        for cf in db.query(CloseFriend).filter(CloseFriend.user_id == user.id).all()
    }

    seen_users: dict = {}
    for s in all_stories:
        if s.privacy == StoryPrivacy.CLOSE_FRIENDS and str(s.author_id) != str(user.id):
            if str(s.author_id) not in close_friend_ids:
                continue

        uid = str(s.author_id)
        if uid not in seen_users:
            viewed = db.query(StoryView).filter(
                StoryView.story_id == s.id, StoryView.viewer_id == user.id
            ).first()
            seen_users[uid] = {
                "user_id":         uid,
                "username":        s.author.username,
                "avatar":          s.author.profile.avatar if s.author.profile else None,
                "viewed":          bool(viewed),
                "story_id":        s.id,
                "stories_count":   0,
                "is_close_friend": uid in close_friend_ids,
            }
        seen_users[uid]["stories_count"] += 1

    result = sorted(
        seen_users.values(),
        key=lambda x: (x["user_id"] != str(user.id), x["viewed"]),
    )
    return JSONResponse(result)


# ══════════════════════════════════════════════════════════════════════════════
# STATIC ROUTES  (all BEFORE /{story_id} dynamic routes)
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/archive/list")
def get_archived_stories(request: Request, db: Session = Depends(get_db)):
    user    = get_current_user(request, db)
    stories = (
        db.query(Story)
        .options(joinedload(Story.author).joinedload(User.profile))
        .filter(Story.author_id == user.id, Story.is_archived == True)
        .order_by(Story.created_at.desc())
        .all()
    )
    return JSONResponse([story_to_dict(s, user.id, db) for s in stories])


@router.get("/proxy-audio")
async def proxy_audio(url: str, request: Request):
    from urllib.parse import urlparse
    ALLOWED_DOMAINS = [
        "audio-ssl.itunes.apple.com",
        "a1.mzstatic.com",
        "audio.itunes.apple.com",
    ]
    parsed = urlparse(url)
    if parsed.netloc not in ALLOWED_DOMAINS:
        raise HTTPException(status_code=400, detail="URL not allowed")

    async def stream():
        async with httpx.AsyncClient(follow_redirects=True, timeout=30.0) as client:
            async with client.stream("GET", url, headers={
                "User-Agent": (
                    "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) "
                    "AppleWebKit/605.1.15"
                ),
                "Accept": "*/*",
            }) as r:
                async for chunk in r.aiter_bytes(chunk_size=4096):
                    yield chunk

    return StreamingResponse(
        stream(),
        media_type="audio/mpeg",
        headers={
            "Cache-Control":               "public, max-age=3600",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "GET",
            "X-Content-Type-Options":      "nosniff",
        },
    )


# ── Pending mention requests (for chat card refresh) ─────────────────────────

@router.get("/mentions/pending")
def get_pending_mentions(request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    mentions = (
        db.query(StoryMention)
        .filter_by(mentioned_user_id=user.id, status="pending")
        .all()
    )
    result = []
    for m in mentions:
        story  = db.query(Story).filter(Story.id == m.story_id).first()
        author = db.query(User).options(joinedload(User.profile)).filter(User.id == m.author_id).first()
        result.append({
            "mention_id":       m.id,
            "story_id":         m.story_id,
            "story_media_url":  _norm_story_url(story.media_url) if story else "",
            "story_media_type": (story.media_type or "image") if story else "image",
            "author_username":  author.username if author else "",
            "author_avatar":    (author.profile.avatar if author and author.profile else ""),
            "created_at":       m.created_at.isoformat(),
        })
    return JSONResponse({"pending": result})


@router.get("/api/{story_id}")
def get_story_api(story_id: int, request: Request, db: Session = Depends(get_db)):
    user  = get_current_user(request, db)
    story = db.query(Story).options(
        joinedload(Story.author).joinedload(User.profile),
        joinedload(Story.views),
        joinedload(Story.reactions),
        joinedload(Story.poll_votes),
    ).filter(Story.id == story_id).first()
    if not story:
        return JSONResponse({"error": "Not found"}, status_code=404)
    return JSONResponse(story_to_dict(story, user.id, db))


# ── Highlights ────────────────────────────────────────────────────────────────

@router.post("/highlights/create")
async def create_highlight(request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    data = await request.json()
    name = (data.get("name") or "Highlight").strip()[:30]
    hl   = StoryHighlight(user_id=user.id, name=name, cover_url=data.get("cover_url") or None)
    db.add(hl); db.commit(); db.refresh(hl)
    return JSONResponse({"status": "ok", "highlight_id": hl.id, "name": hl.name})


@router.get("/highlights/user/{target_user_id}")
def get_user_highlights(target_user_id: str, request: Request, db: Session = Depends(get_db)):
    get_current_user(request, db)
    try:
        uid = uuid.UUID(target_user_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid user id")
    highlights = (
        db.query(StoryHighlight)
        .options(joinedload(StoryHighlight.stories).joinedload(StoryHighlightItem.story))
        .filter(StoryHighlight.user_id == uid)
        .order_by(StoryHighlight.created_at.desc())
        .all()
    )
    result = []
    for hl in highlights:
        stories = [
            {"id": item.story.id, "media_url": _norm_story_url(item.story.media_url), "media_type": item.story.media_type}
            for item in hl.stories if item.story
        ]
        result.append({
            "id": hl.id, "name": hl.name,
            "cover_url":   hl.cover_url or (stories[0]["media_url"] if stories else None),
            "story_count": len(stories),
            "stories":     stories,
        })
    return JSONResponse(result)


@router.get("/highlights/{highlight_id}/stories")
def get_highlight_stories(highlight_id: int, request: Request, db: Session = Depends(get_db)):
    get_current_user(request, db)
    items = (
        db.query(StoryHighlightItem)
        .options(joinedload(StoryHighlightItem.story).joinedload(Story.author).joinedload(User.profile))
        .filter(StoryHighlightItem.highlight_id == highlight_id)
        .order_by(StoryHighlightItem.added_at.asc())
        .all()
    )
    result = []
    for item in items:
        s = item.story
        if not s: continue
        result.append({
            "id": s.id, "media_url": _norm_story_url(s.media_url),
            "media_type": s.media_type, "caption": s.caption,
            "created_at": s.created_at.isoformat(),
            "author": {
                "id": str(s.author_id), "username": s.author.username,
                "avatar": s.author.profile.avatar if s.author and s.author.profile else None,
            },
        })
    return JSONResponse(result)


@router.post("/highlights/{highlight_id}/add")
async def add_to_highlight(highlight_id: int, request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    hl   = db.query(StoryHighlight).filter(
        StoryHighlight.id == highlight_id, StoryHighlight.user_id == user.id
    ).first()
    if not hl:
        return JSONResponse({"error": "Not found"}, status_code=404)
    data     = await request.json()
    story_id = data.get("story_id")
    if not db.query(StoryHighlightItem).filter_by(highlight_id=highlight_id, story_id=story_id).first():
        db.add(StoryHighlightItem(highlight_id=highlight_id, story_id=story_id))
        db.commit()
    return JSONResponse({"status": "ok"})


@router.delete("/highlights/{highlight_id}")
def delete_highlight(highlight_id: int, request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    hl   = db.query(StoryHighlight).filter(
        StoryHighlight.id == highlight_id, StoryHighlight.user_id == user.id
    ).first()
    if not hl:
        return JSONResponse({"error": "Not found"}, status_code=404)
    db.delete(hl); db.commit()
    return JSONResponse({"status": "deleted"})


# ── Close Friends ─────────────────────────────────────────────────────────────

@router.post("/close-friends/add")
async def add_close_friend(request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    data = await request.json()
    friend_id = uuid.UUID(str(data.get("friend_id")))
    if not db.query(CloseFriend).filter_by(user_id=user.id, friend_id=friend_id).first():
        db.add(CloseFriend(user_id=user.id, friend_id=friend_id))
        db.commit()
    return JSONResponse({"status": "ok"})


@router.delete("/close-friends/{friend_id}")
def remove_close_friend(friend_id: str, request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    db.query(CloseFriend).filter_by(user_id=user.id, friend_id=uuid.UUID(friend_id)).delete()
    db.commit()
    return JSONResponse({"status": "removed"})


# ── Search ────────────────────────────────────────────────────────────────────

@router.get("/followers/search")
def search_followers(q: str = "", limit: int = 15, request: Request = None, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    try:
        from backend.fastapi_app.models.follow import Follow
    except ImportError:
        return JSONResponse([])
    follower_ids_q = db.query(Follow.follower_id).filter(Follow.following_id == user.id)
    users_q = db.query(User).options(joinedload(User.profile)).filter(
        User.id.in_(follower_ids_q), User.id != user.id
    )
    if q:
        users_q = users_q.filter(User.username.ilike(f"%{q}%"))
    return JSONResponse([
        {"id": str(u.id), "username": u.username,
         "full_name": getattr(u, "full_name", None) or "",
         "avatar": u.profile.avatar if u.profile else None}
        for u in users_q.limit(limit).all()
    ])


@router.get("/following/search")
def search_following(q: str = "", limit: int = 15, request: Request = None, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    try:
        from backend.fastapi_app.models.follow import Follow
    except ImportError:
        return JSONResponse([])
    following_ids_q = db.query(Follow.following_id).filter(Follow.follower_id == user.id)
    users_q = db.query(User).options(joinedload(User.profile)).filter(
        User.id.in_(following_ids_q), User.id != user.id
    )
    if q:
        users_q = users_q.filter(User.username.ilike(f"%{q}%"))
    return JSONResponse([
        {"id": str(u.id), "username": u.username,
         "full_name": getattr(u, "full_name", None) or "",
         "avatar": u.profile.avatar if u.profile else None}
        for u in users_q.limit(limit).all()
    ])


# ── Stories by user ───────────────────────────────────────────────────────────

@router.get("/user/{target_user_id}")
def get_user_stories(target_user_id: str, request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    now  = datetime.datetime.now(datetime.timezone.utc)
    stories = (
        db.query(Story)
        .options(joinedload(Story.views), joinedload(Story.reactions), joinedload(Story.poll_votes))
        .filter(
            Story.author_id   == uuid.UUID(target_user_id),
            Story.expires_at  >  now,
            Story.is_archived == False,
        )
        .order_by(Story.created_at.asc())
        .all()
    )
    return JSONResponse([story_to_dict(s, user.id, db) for s in stories])


# ══════════════════════════════════════════════════════════════════════════════
# /{story_id} DYNAMIC ROUTES — MUST BE LAST
# ══════════════════════════════════════════════════════════════════════════════

@router.post("/{story_id}/view")
async def mark_viewed(story_id: int, request: Request, db: Session = Depends(get_db)):
    user  = get_current_user(request, db)
    story = db.query(Story).filter(Story.id == story_id).first()
    if not story:
        return JSONResponse({"error": "Story not found"}, status_code=404)
    if str(story.author_id) == str(user.id):
        count = db.query(StoryView).filter(StoryView.story_id == story_id).count()
        return JSONResponse({"status": "own_story", "views_count": count})
    if not db.query(StoryView).filter_by(story_id=story_id, viewer_id=user.id).first():
        db.add(StoryView(story_id=story_id, viewer_id=user.id))
        db.commit()
    count = db.query(StoryView).filter(StoryView.story_id == story_id).count()
    await _emit("story_view_update", {
        "story_id": story_id, "views_count": count,
        "viewer_username": user.username,
        "viewer_avatar": user.profile.avatar if user.profile else None,
    }, room=f"user_{story.author_id}")
    return JSONResponse({"status": "viewed", "views_count": count})


@router.post("/{story_id}/react")
async def react_story(story_id: int, request: Request, db: Session = Depends(get_db)):
    user  = get_current_user(request, db)
    data  = await request.json()
    emoji = data.get("emoji", "❤️")
    story = db.query(Story).filter(Story.id == story_id).first()
    if not story:
        return JSONResponse({"error": "Story not found"}, status_code=404)
    existing = db.query(StoryReaction).filter_by(story_id=story_id, user_id=user.id).first()
    if existing:
        if existing.emoji == emoji:
            db.delete(existing); db.commit()
            return JSONResponse({"status": "removed", "emoji": emoji})
        existing.emoji = emoji
    else:
        db.add(StoryReaction(story_id=story_id, user_id=user.id, emoji=emoji))
    db.add(Notification(
        sender_id=user.id, receiver_id=story.author_id,
        type="story_reaction", story_id=story_id, is_read=False,
        created_at=datetime.datetime.now(datetime.timezone.utc),
        content=_json.dumps({"story_id": story_id, "emoji": emoji}),
    ))
    db.commit()
    await _emit("story_reaction", {
        "story_id": story_id, "from_username": user.username,
        "from_avatar": user.profile.avatar if user.profile else None, "emoji": emoji,
    }, room=f"user_{story.author_id}")
    return JSONResponse({"status": "ok", "emoji": emoji})


@router.post("/{story_id}/reply")
async def reply_story(story_id: int, request: Request, db: Session = Depends(get_db)):
    user    = get_current_user(request, db)
    data    = await request.json()
    message = data.get("message", "").strip()
    if not message:
        return JSONResponse({"error": "Empty reply"}, status_code=400)
    story = db.query(Story).filter(Story.id == story_id).first()
    if not story:
        return JSONResponse({"error": "Story not found"}, status_code=404)
    avatar = user.profile.avatar if user.profile else None
    db.add(Notification(
        sender_id=user.id, receiver_id=story.author_id,
        type="story_reply", story_id=story_id, is_read=False,
        created_at=datetime.datetime.now(datetime.timezone.utc),
        content=_json.dumps({"story_id": story_id, "message": message,
                             "from_username": user.username, "from_avatar": avatar}),
    ))
    db.commit()
    await _emit("story_reply", {
        "story_id": story_id, "from_username": user.username,
        "from_avatar": avatar, "message": message,
    }, room=f"user_{story.author_id}")
    return JSONResponse({"status": "ok"})


@router.get("/{story_id}/viewers")
def get_story_viewers(story_id: int, request: Request, db: Session = Depends(get_db)):
    user  = get_current_user(request, db)
    story = db.query(Story).filter(Story.id == story_id).first()
    if not story or str(story.author_id) != str(user.id):
        return JSONResponse({"error": "Not allowed"}, status_code=403)
    viewers = (
        db.query(StoryView)
        .options(joinedload(StoryView.viewer).joinedload(User.profile))
        .filter(StoryView.story_id == story_id)
        .order_by(StoryView.viewed_at.desc())
        .all()
    )
    reactions_map = {
        str(r.user_id): r.emoji
        for r in db.query(StoryReaction).filter(StoryReaction.story_id == story_id).all()
    }
    return JSONResponse([
        {"user_id": str(v.viewer_id), "username": v.viewer.username,
         "avatar": v.viewer.profile.avatar if v.viewer.profile else None,
         "viewed_at": v.viewed_at.isoformat(), "reaction": reactions_map.get(str(v.viewer_id))}
        for v in viewers
    ])


@router.delete("/{story_id}")
def delete_story(story_id: int, request: Request, db: Session = Depends(get_db)):
    user  = get_current_user(request, db)
    story = db.query(Story).filter(Story.id == story_id).first()
    if not story:
        return JSONResponse({"error": "Not found"}, status_code=404)
    if str(story.author_id) != str(user.id):
        return JSONResponse({"error": "Not allowed"}, status_code=403)
    try:
        filepath = story.media_url.replace("/static/", "frontend/static/", 1)
        if os.path.exists(filepath): os.remove(filepath)
    except Exception:
        pass
    db.delete(story); db.commit()
    return JSONResponse({"status": "deleted"})


@router.post("/{story_id}/archive")
def archive_story(story_id: int, request: Request, db: Session = Depends(get_db)):
    user  = get_current_user(request, db)
    story = db.query(Story).filter(Story.id == story_id).first()
    if not story or str(story.author_id) != str(user.id):
        return JSONResponse({"error": "Not allowed"}, status_code=403)
    story.is_archived = True; db.commit()
    return JSONResponse({"status": "archived"})


@router.post("/{story_id}/poll/vote")
async def vote_poll(story_id: int, request: Request, db: Session = Depends(get_db)):
    user   = get_current_user(request, db)
    data   = await request.json()
    option = int(data.get("option", 0))
    if db.query(StoryPollVote).filter_by(story_id=story_id, user_id=user.id).first():
        return JSONResponse({"error": "Already voted"}, status_code=400)
    db.add(StoryPollVote(story_id=story_id, user_id=user.id, option_index=option))
    db.commit()
    votes = db.query(StoryPollVote).filter(StoryPollVote.story_id == story_id).all()
    tally: dict = {}
    for v in votes:
        tally[v.option_index] = tally.get(v.option_index, 0) + 1
    return JSONResponse({"status": "ok", "votes": tally})


@router.post("/{story_id}/quiz/answer")
async def answer_quiz(story_id: int, request: Request, db: Session = Depends(get_db)):
    user         = get_current_user(request, db)
    story        = db.query(Story).filter(Story.id == story_id).first()
    data         = await request.json()
    option       = int(data.get("option", 0))
    quiz_overlay = next((o for o in (story.overlays or []) if o.get("type") == "quiz"), None)
    is_correct   = bool(quiz_overlay and quiz_overlay.get("answer") == option)
    if not db.query(StoryQuizAnswer).filter_by(story_id=story_id, user_id=user.id).first():
        db.add(StoryQuizAnswer(story_id=story_id, user_id=user.id,
                               option_index=option, is_correct=is_correct))
        db.commit()
    return JSONResponse({
        "status": "ok", "is_correct": is_correct,
        "correct_index": quiz_overlay.get("answer") if quiz_overlay else None,
    })


@router.post("/{story_id}/question/reply")
async def reply_question(story_id: int, request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    data = await request.json()
    text = data.get("text", "").strip()
    if not text:
        return JSONResponse({"error": "Empty reply"}, status_code=400)
    db.add(StoryQuestionReply(story_id=story_id, user_id=user.id, reply_text=text))
    db.commit()
    return JSONResponse({"status": "ok"})


@router.get("/{story_id}/question/replies")
def get_question_replies(story_id: int, request: Request, db: Session = Depends(get_db)):
    user  = get_current_user(request, db)
    story = db.query(Story).filter(Story.id == story_id).first()
    if not story or str(story.author_id) != str(user.id):
        return JSONResponse({"error": "Not allowed"}, status_code=403)
    replies = db.query(StoryQuestionReply).options(
        joinedload(StoryQuestionReply.user).joinedload(User.profile)
    ).filter(StoryQuestionReply.story_id == story_id).all()
    return JSONResponse([
        {"user_id": str(r.user_id), "username": r.user.username,
         "avatar": r.user.profile.avatar if r.user.profile else None,
         "text": r.reply_text, "created_at": r.created_at.isoformat()}
        for r in replies
    ])


@router.get("/{story_id}/repost-status")
def get_repost_status(story_id: int, request: Request, db: Session = Depends(get_db)):
    """
    Frontend (view_story.html) આ endpoint call કરે છે.
    Returns:
      { can_repost: bool, already_reposted: bool }

    can_repost = True  →  current user ને accepted mention છે (owner નહીં)
    already_reposted   →  user already repost કરી ચૂક્યો છે
    """
    user = get_current_user(request, db)

    story = db.query(Story).filter(Story.id == story_id).first()
    if not story:
        return JSONResponse({"can_repost": False, "already_reposted": False})

    # Story owner ને repost button ન દેખાવો
    if str(story.author_id) == str(user.id):
        return JSONResponse({"can_repost": False, "already_reposted": False})

    # Accepted mention છે?
    mention = db.query(StoryMention).filter_by(
        story_id=story_id,
        mentioned_user_id=user.id,
        status="accepted",
    ).first()

    if not mention:
        return JSONResponse({"can_repost": False, "already_reposted": False})

    # Already repost?
    already = db.query(Story).filter_by(
        author_id=user.id,
        repost_of_id=story_id,
    ).first()

    return JSONResponse({"can_repost": True, "already_reposted": bool(already)})


@router.post("/{story_id}/report")
async def report_story(story_id: int, request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    data = await request.json()
    db.add(StoryReport(story_id=story_id, reporter_id=user.id, reason=data.get("reason", "spam")))
    db.commit()
    return JSONResponse({"status": "reported"})


@router.post("/{story_id}/hide")
async def hide_story_from(story_id: int, request: Request, db: Session = Depends(get_db)):
    user     = get_current_user(request, db)
    data     = await request.json()
    hide_uid = uuid.UUID(str(data.get("user_id")))
    story    = db.query(Story).filter(Story.id == story_id).first()
    if not story or str(story.author_id) != str(user.id):
        return JSONResponse({"error": "Not allowed"}, status_code=403)
    if not db.query(StoryHide).filter_by(story_id=story_id, hidden_from_user_id=hide_uid).first():
        db.add(StoryHide(story_id=story_id, hidden_from_user_id=hide_uid))
        db.commit()
    return JSONResponse({"status": "ok"})


# ── Mention Request ───────────────────────────────────────────────────────────

@router.post("/{story_id}/mention/request")
async def send_mention_request(story_id: int, request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    data = await request.json()
    mentioned_username = data.get("username", "").strip().lstrip("@")
    if not mentioned_username:
        return JSONResponse({"error": "Username required"}, status_code=400)

    story = db.query(Story).filter(Story.id == story_id).first()
    if not story:
        return JSONResponse({"error": "Story not found"}, status_code=404)
    if str(story.author_id) != str(user.id):
        return JSONResponse({"error": "Only story author can send mention"}, status_code=403)

    mentioned_user = db.query(User).options(joinedload(User.profile)).filter(
        User.username == mentioned_username
    ).first()
    if not mentioned_user:
        return JSONResponse({"error": f"@{mentioned_username} not found"}, status_code=404)

    # Duplicate check
    existing = db.query(StoryMention).filter_by(
        story_id=story_id, mentioned_user_id=mentioned_user.id
    ).first()
    if existing:
        return JSONResponse({"success": True, "status": "already_sent", "mention_id": existing.id})

    # Create StoryMention row
    mention = StoryMention(
        story_id=story_id,
        author_id=user.id,
        mentioned_user_id=mentioned_user.id,
        status="pending",
        created_at=datetime.datetime.now(datetime.timezone.utc),
    )
    db.add(mention)
    db.commit()
    db.refresh(mention)

    author_avatar = user.profile.avatar if user.profile else ""
    media_url     = _norm_story_url(story.media_url)

    # 1. Chat message card send
    await _send_chat_mention_message(
        sender_id=str(user.id),
        recipient_id=str(mentioned_user.id),
        message_type="mention_request",
        meta={
            "mention_id":           mention.id,
            "story_id":             story_id,
            "story_media_url":      media_url,
            "story_media_type":     story.media_type or "image",
            "story_author_username": user.username,
            "story_author_avatar":  author_avatar,
            "mentioned_username":   mentioned_username,
            "mentioned_user_id":    str(mentioned_user.id),
        },
    )

    # 2. Real-time notification to mentioned user's room
    await _emit("mention_request_notification", {
        "story_id":       story_id,
        "from_username":  user.username,
        "from_avatar":    author_avatar,
        "story_media_url": media_url,
    }, room=f"user_{mentioned_user.id}")

    return JSONResponse({"success": True, "status": "sent", "mention_id": mention.id})


# ── Mention Accept ────────────────────────────────────────────────────────────

@router.post("/{story_id}/mention/accept")
async def accept_mention(story_id: int, request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)

    mention = db.query(StoryMention).filter_by(
        story_id=story_id, mentioned_user_id=user.id, status="pending"
    ).first()
    if not mention:
        return JSONResponse({"error": "Mention request not found or already handled"}, status_code=404)

    mention.status     = "accepted"
    mention.accepted_at = datetime.datetime.now(datetime.timezone.utc)
    db.commit()

    story  = db.query(Story).filter(Story.id == story_id).first()
    avatar = user.profile.avatar if user.profile else ""

    # Chat message card to author
    await _send_chat_mention_message(
        sender_id=str(user.id),
        recipient_id=str(mention.author_id),
        message_type="mention_accepted",
        meta={
            "mention_id":        mention.id,
            "story_id":          story_id,
            "story_media_url":   _norm_story_url(story.media_url) if story else "",
            "story_media_type":  (story.media_type or "image") if story else "image",
            "acceptor_username": user.username,
            "acceptor_avatar":   avatar,
        },
    )

    # Real-time notification to author
    await _emit("mention_response_notification", {
        "action":        "accepted",
        "story_id":      story_id,
        "from_username": user.username,
        "from_avatar":   avatar,
    }, room=f"user_{mention.author_id}")

    return JSONResponse({"success": True, "status": "accepted"})


# ── Mention Decline ───────────────────────────────────────────────────────────

@router.post("/{story_id}/mention/decline")
async def decline_mention(story_id: int, request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)

    mention = db.query(StoryMention).filter_by(
        story_id=story_id, mentioned_user_id=user.id, status="pending"
    ).first()
    if not mention:
        return JSONResponse({"error": "Mention request not found or already handled"}, status_code=404)

    mention.status = "declined"
    db.commit()

    return JSONResponse({"success": True, "status": "declined"})


# ── Repost ────────────────────────────────────────────────────────────────────

@router.post("/{story_id}/repost")
async def repost_story(story_id: int, request: Request, db: Session = Depends(get_db)):
    user     = get_current_user(request, db)
    original = db.query(Story).options(
        joinedload(Story.author).joinedload(User.profile)
    ).filter(Story.id == story_id).first()
    if not original:
        return JSONResponse({"error": "Story not found"}, status_code=404)

    mention = db.query(StoryMention).filter_by(
        story_id=story_id, mentioned_user_id=user.id, status="accepted"
    ).first()
    if not mention:
        return JSONResponse({"error": "You must be mentioned to repost"}, status_code=403)

    existing = db.query(Story).filter_by(author_id=user.id, repost_of_id=story_id).first()
    if existing:
        return JSONResponse({"status": "already_reposted", "story_id": existing.id})

    author_username = original.author.username
    author_avatar   = original.author.profile.avatar if original.author.profile else ""
    repost_overlay  = {
        "type": "repost_credit", "original_author": author_username,
        "original_author_avatar": author_avatar, "original_story_id": story_id,
        "x": 5, "y": 5,
    }
    new_overlays = [repost_overlay] + [
        ov for ov in (original.overlays or []) if ov.get("type") != "repost_credit"
    ]

    repost = Story(
        author_id=user.id, media_url=original.media_url, media_type=original.media_type,
        caption=original.caption, overlays=new_overlays,
        music_url=original.music_url, music_title=original.music_title,
        music_artist=original.music_artist, privacy=StoryPrivacy.PUBLIC,
        repost_of_id=story_id,
        expires_at=datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=24),
    )
    db.add(repost)
    db.commit()
    db.refresh(repost)

    await _emit("story_reposted", {
        "story_id": story_id, "from_username": user.username,
        "from_avatar": user.profile.avatar if user.profile else "",
    }, room=f"user_{original.author_id}")

    return JSONResponse({"success": True, "story_id": repost.id, "message": "Story added to your story!"})

# ── Mention Back ──────────────────────────────────────────────────────────────

@router.post("/{story_id}/mention/back")
async def mention_back(story_id: int, request: Request, db: Session = Depends(get_db)):
    """
    Viewer (mentioned user) → story author ને mention back request send કરે.
    Logic: author ની latest active story find કરીને, viewer ને mention request send.
    """
    user = get_current_user(request, db)
    data = await request.json()
    target_username = data.get("target_username", "").strip().lstrip("@")

    if not target_username:
        return JSONResponse({"error": "target_username required"}, status_code=400)

    # Original story
    original_story = db.query(Story).filter(Story.id == story_id).first()
    if not original_story:
        return JSONResponse({"error": "Story not found"}, status_code=404)

    # Target user (original story author)
    target_user = db.query(User).options(joinedload(User.profile)).filter(
        User.username == target_username
    ).first()
    if not target_user:
        return JSONResponse({"error": f"@{target_username} not found"}, status_code=404)

    # Current user ની latest active story find karo
    now = datetime.datetime.now(datetime.timezone.utc)
    my_story = (
        db.query(Story)
        .filter(
            Story.author_id  == user.id,
            Story.expires_at >  now,
            Story.is_archived == False,
        )
        .order_by(Story.created_at.desc())
        .first()
    )

    if not my_story:
        return JSONResponse({"error": "You have no active story to mention back from"}, status_code=400)

    # Duplicate check — already sent mention from my_story to target?
    existing = db.query(StoryMention).filter_by(
        story_id=my_story.id,
        mentioned_user_id=target_user.id,
    ).first()
    if existing:
        return JSONResponse({"success": True, "status": "already_sent"})

    # StoryMention row create
    mention = StoryMention(
        story_id          = my_story.id,
        author_id         = user.id,
        mentioned_user_id = target_user.id,
        status            = "pending",
        created_at        = datetime.datetime.now(datetime.timezone.utc),
    )
    db.add(mention)
    db.commit()
    db.refresh(mention)

    author_avatar = user.profile.avatar if user.profile else ""
    media_url     = _norm_story_url(my_story.media_url)

    # Chat mention request card
    await _send_chat_mention_message(
        sender_id    = str(user.id),
        recipient_id = str(target_user.id),
        message_type = "mention_request",
        meta={
            "mention_id":            mention.id,
            "story_id":              my_story.id,
            "story_media_url":       media_url,
            "story_media_type":      my_story.media_type or "image",
            "story_author_username": user.username,
            "story_author_avatar":   author_avatar,
            "mentioned_username":    target_username,
            "mentioned_user_id":     str(target_user.id),
        },
    )

    # Real-time socket notification
    await _emit("mention_request_notification", {
        "story_id":        my_story.id,
        "from_username":   user.username,
        "from_avatar":     author_avatar,
        "story_media_url": media_url,
    }, room=f"user_{target_user.id}")

    
    await _emit("mention_back_sent", {
        "from_username": user.username,
        "from_avatar":   author_avatar,
        "story_id":      story_id,
    }, room=f"user_{target_user.id}")

    return JSONResponse({
        "success": True,
        "status":  "sent",
        "mention_id": mention.id,
    })