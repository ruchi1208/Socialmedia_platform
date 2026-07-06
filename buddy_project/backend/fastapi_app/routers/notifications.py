from fastapi import APIRouter, Request, Depends, Query
from fastapi.responses import RedirectResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import desc
from backend.fastapi_app.core.database import get_db
from backend.fastapi_app.models.notification import Notification
from backend.fastapi_app.models.user import User
from backend.fastapi_app.models.follow import Follow
# ── Optional model imports ────────────────────────────────────────────────────
# If your Post / Story models live elsewhere, update these paths.
# The app will still boot even if these models don't exist yet.
try:
    from backend.fastapi_app.models.post import Post
except ImportError:
    try:
        from backend.fastapi_app.models.posts import Post
    except ImportError:
        Post = None  # thumbnails/post URLs will be skipped

try:
    from backend.fastapi_app.models.story import Story
except ImportError:
    try:
        from backend.fastapi_app.models.stories import Story
    except ImportError:
        Story = None  # story thumbnails/URLs will be skipped
from datetime import datetime, timedelta, timezone
import json

router = APIRouter()
templates = Jinja2Templates(directory="frontend/templates")

PAGE_SIZE = 20   # items per page for /notifications (initial load)


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _enrich_notification(n: Notification, current_user_id, db: Session):
    """
    Attach computed fields used by the template and paginate endpoint:
      n.post_url        – URL to the related post or story
      n.post_thumbnail  – thumbnail of the related post
      n.story_url       – URL to the related story
      n.story_thumbnail – thumbnail of the related story
    """
    n.post_url        = None
    n.post_thumbnail  = None
    n.story_url       = None
    n.story_thumbnail = None

    # Post enrichment
    if n.post_id and Post is not None:
        post = db.query(Post).filter(Post.id == n.post_id).first()
        if post:
            n.post_url       = f"/posts/{post.id}"
            n.post_thumbnail = getattr(post, "thumbnail_url", None) or getattr(post, "image_url", None)

    # Story enrichment
    if n.story_id and Story is not None:
        story = db.query(Story).filter(Story.id == n.story_id).first()
        if story:
            n.story_url       = f"/stories/{story.id}"
            n.story_thumbnail = getattr(story, "thumbnail_url", None) or getattr(story, "image_url", None)

    # Follow check for sender
    if n.sender:
        is_followed = db.query(Follow).filter_by(
            follower_id=current_user_id,
            following_id=n.sender.id
        ).first() is not None
        n.sender.is_followed_by_current_user = is_followed

    return n


def _group_notifications(notifications):
    """Group notifications into Today / Yesterday / This Week / Earlier."""
    today     = datetime.now(timezone.utc).date()
    yesterday = today - timedelta(days=1)
    week_ago  = today - timedelta(days=7)

    grouped = {"Today": [], "Yesterday": [], "This Week": [], "Earlier": []}
    for n in notifications:
        if not n.created_at:
            grouped["Earlier"].append(n)
            continue
        try:
            d = n.created_at.date() if hasattr(n.created_at, "date") else n.created_at
        except Exception:
            grouped["Earlier"].append(n)
            continue

        if d == today:
            grouped["Today"].append(n)
        elif d == yesterday:
            grouped["Yesterday"].append(n)
        elif d >= week_ago:
            grouped["This Week"].append(n)
        else:
            grouped["Earlier"].append(n)
    return grouped


def _notification_to_dict(n: Notification) -> dict:
    """Serialize a notification for the paginate JSON endpoint."""
    sender = n.sender
    message_map = {
        "follow_request": "sent you a follow request.",
        "follow":         "started following you.",
        "mention_request": "mentioned you in their story. Accept to get tagged!",
        "mention_accepted": "accepted your mention — you're now tagged. 🏷️",
        "mention_declined": "declined your mention request.",
        "mention_back":    "mentioned you back in their story.",
        "comment":         "commented on your post.",
        "like":            "liked your photo.",
        "story_reply":     "replied to your story.",
        "story_reaction":  "reacted to your story.",
    }

    def fmt_time(dt):
        if not dt:
            return ""
        now  = datetime.now(timezone.utc)
        diff = (now - dt).total_seconds()
        if diff < 60:
            return "just now"
        if diff < 3600:
            return f"{int(diff // 60)}m ago"
        if diff < 86400:
            return f"{int(diff // 3600)}h ago"
        if diff < 604800:
            return f"{int(diff // 86400)}d ago"
        return dt.strftime("%b %d")

    return {
        "id":       n.id,
        "type":     n.type,
        "status":   n.status,
        "is_read":  n.is_read,
        "message":  message_map.get(n.type, n.content or ""),
        "username": sender.username if sender else "",
        "avatar":   (sender.profile.avatar if sender and sender.profile else None),
        "post_url":   n.post_url,
        "story_url":  n.story_url,
        "thumbnail":  n.post_thumbnail or n.story_thumbnail,
        "time_label": fmt_time(n.created_at),
    }


# ─── Main page ─────────────────────────────────────────────────────────────────

@router.get("/notifications")
def notifications_page(request: Request, db: Session = Depends(get_db)):
    user_id = request.session.get("user_id")
    if not user_id:
        return RedirectResponse("/login")

    notifications = (
        db.query(Notification)
        .filter(Notification.receiver_id == user_id)
        .options(
            joinedload(Notification.sender).joinedload(User.profile)
        )
        .order_by(desc(Notification.created_at))
        .limit(PAGE_SIZE)          # initial page only
        .all()
    )

    total_count = (
        db.query(Notification)
        .filter(Notification.receiver_id == user_id)
        .count()
    )

    for n in notifications:
        _enrich_notification(n, user_id, db)

    grouped     = _group_notifications(notifications)
    unread_count = sum(1 for n in notifications if not n.is_read)

    return templates.TemplateResponse(
        "notifications.html",
        {
            "request":               request,
            "grouped_notifications": grouped,
            "unread_count":          unread_count,
            "notifications_shown":   len(notifications),
            "total_count":           total_count,
        }
    )


# ─── Pagination endpoint ───────────────────────────────────────────────────────

@router.get("/notifications/paginate")
def paginate_notifications(
    request: Request,
    offset: int = Query(0, ge=0),
    limit:  int = Query(PAGE_SIZE, ge=1, le=50),
    db: Session = Depends(get_db),
):
    user_id = request.session.get("user_id")
    if not user_id:
        return JSONResponse({"success": False, "error": "Not logged in"}, status_code=401)

    items = (
        db.query(Notification)
        .filter(Notification.receiver_id == user_id)
        .options(joinedload(Notification.sender).joinedload(User.profile))
        .order_by(desc(Notification.created_at))
        .offset(offset)
        .limit(limit)
        .all()
    )

    total = (
        db.query(Notification)
        .filter(Notification.receiver_id == user_id)
        .count()
    )

    for n in items:
        _enrich_notification(n, user_id, db)

    return JSONResponse({
        "items":    [_notification_to_dict(n) for n in items],
        "has_more": (offset + len(items)) < total,
        "total":    total,
    })


# ─── Unread count ──────────────────────────────────────────────────────────────

@router.get("/unread-count")
def get_unread_count(request: Request, db: Session = Depends(get_db)):
    user_id = request.session.get("user_id")
    if not user_id:
        return JSONResponse({"count": 0})
    count = (
        db.query(Notification)
        .filter(Notification.receiver_id == user_id, Notification.is_read == False)
        .count()
    )
    return JSONResponse({"count": count})


# ─── Mark read ─────────────────────────────────────────────────────────────────

@router.post("/notifications/{notif_id}/mark_read")
def mark_single_read(notif_id: int, request: Request, db: Session = Depends(get_db)):
    user_id = request.session.get("user_id")
    if not user_id:
        return JSONResponse({"success": False}, status_code=401)
    n = db.query(Notification).filter(
        Notification.id == notif_id, Notification.receiver_id == user_id
    ).first()
    if n:
        n.is_read = True
        db.commit()
    return JSONResponse({"success": True})


@router.post("/notifications/mark_all_read")
def mark_all_read(request: Request, db: Session = Depends(get_db)):
    user_id = request.session.get("user_id")
    if not user_id:
        return JSONResponse({"success": False}, status_code=401)
    db.query(Notification).filter(
        Notification.receiver_id == user_id,
        Notification.is_read == False,
    ).update({"is_read": True})
    db.commit()
    return JSONResponse({"success": True})


# ─── Delete ────────────────────────────────────────────────────────────────────

@router.delete("/notifications/{notif_id}/delete")
def delete_notification(notif_id: int, request: Request, db: Session = Depends(get_db)):
    user_id = request.session.get("user_id")
    if not user_id:
        return JSONResponse({"success": False}, status_code=401)
    deleted = db.query(Notification).filter(
        Notification.id == notif_id, Notification.receiver_id == user_id
    ).delete()
    db.commit()
    return JSONResponse({"success": bool(deleted)})


@router.delete("/notifications/clear_all")
def clear_all_notifications(request: Request, db: Session = Depends(get_db)):
    user_id = request.session.get("user_id")
    if not user_id:
        return JSONResponse({"success": False}, status_code=401)
    db.query(Notification).filter(Notification.receiver_id == user_id).delete()
    db.commit()
    return JSONResponse({"success": True})


# ─── Follow request ────────────────────────────────────────────────────────────
# NOTE: routes are ordered specific-to-generic to avoid FastAPI path conflicts.
# accept/reject must come BEFORE the generic /{target_user_id} sender route.

@router.post("/follow/request/{notif_id}/accept")
def accept_follow_request(notif_id: int, request: Request, db: Session = Depends(get_db)):
    user_id = request.session.get("user_id")
    if not user_id:
        return JSONResponse({"success": False}, status_code=401)

    notif = db.query(Notification).filter(
        Notification.id == notif_id,
        Notification.receiver_id == user_id,
        Notification.type == "follow_request",
    ).first()
    if not notif:
        return JSONResponse({"success": False, "error": "Not found"}, status_code=404)

    notif.status  = "accepted"
    notif.is_read = True

    if not db.query(Follow).filter_by(follower_id=notif.sender_id, following_id=user_id).first():
        db.add(Follow(follower_id=notif.sender_id, following_id=user_id))

    db.add(Notification(
        sender_id=user_id, receiver_id=notif.sender_id,
        type="follow", is_read=False,
        created_at=datetime.now(timezone.utc),
    ))
    db.commit()
    return JSONResponse({"success": True})


@router.post("/follow/request/{notif_id}/reject")
def reject_follow_request(notif_id: int, request: Request, db: Session = Depends(get_db)):
    user_id = request.session.get("user_id")
    if not user_id:
        return JSONResponse({"success": False}, status_code=401)

    notif = db.query(Notification).filter(
        Notification.id == notif_id,
        Notification.receiver_id == user_id,
        Notification.type == "follow_request",
    ).first()
    if not notif:
        return JSONResponse({"success": False, "error": "Not found"}, status_code=404)

    notif.status  = "rejected"
    notif.is_read = True
    db.commit()
    return JSONResponse({"success": True})


@router.post("/follow/request/{target_user_id}")
def send_follow_request(target_user_id: str, request: Request, db: Session = Depends(get_db)):
    sender_id = request.session.get("user_id")
    if not sender_id:
        return JSONResponse({"success": False, "error": "Not logged in"}, status_code=401)

    existing = db.query(Notification).filter(
        Notification.sender_id   == sender_id,
        Notification.receiver_id == target_user_id,
        Notification.type        == "follow_request",
        Notification.status      == "pending",
    ).first()
    if existing:
        return JSONResponse({"success": False, "error": "Request already sent"})

    db.add(Notification(
        sender_id=sender_id, receiver_id=target_user_id,
        type="follow_request", status="pending",
        is_read=False, created_at=datetime.now(timezone.utc),
    ))
    db.commit()
    return JSONResponse({"success": True})


# ─── Follow / Unfollow ─────────────────────────────────────────────────────────

@router.post("/follow/{target_user_id}")
def follow_user(target_user_id: str, request: Request, db: Session = Depends(get_db)):
    user_id = request.session.get("user_id")
    if not user_id:
        return JSONResponse({"success": False}, status_code=401)
    if not db.query(Follow).filter_by(follower_id=user_id, following_id=target_user_id).first():
        db.add(Follow(follower_id=user_id, following_id=target_user_id))
        db.commit()
    return JSONResponse({"success": True})


@router.post("/follow/unfollow/{target_user_id}")
def unfollow_user(target_user_id: str, request: Request, db: Session = Depends(get_db)):
    user_id = request.session.get("user_id")
    if not user_id:
        return JSONResponse({"success": False}, status_code=401)
    db.query(Follow).filter_by(follower_id=user_id, following_id=target_user_id).delete()
    db.commit()
    return JSONResponse({"success": True})


# ─── Mention request ───────────────────────────────────────────────────────────

@router.post("/stories/mention/request/{notif_id}/accept")
def accept_mention_request(notif_id: int, request: Request, db: Session = Depends(get_db)):
    user_id = request.session.get("user_id")
    if not user_id:
        return JSONResponse({"success": False}, status_code=401)

    notif = db.query(Notification).filter(
        Notification.id == notif_id,
        Notification.receiver_id == user_id,
        Notification.type == "mention_request",
    ).first()
    if not notif:
        return JSONResponse({"success": False, "error": "Not found"}, status_code=404)

    notif.status  = "accepted"
    notif.is_read = True

    # Notify the requester that the mention was accepted
    db.add(Notification(
        sender_id=user_id, receiver_id=notif.sender_id,
        type="mention_accepted", is_read=False,
        story_id=notif.story_id,
        created_at=datetime.now(timezone.utc),
    ))
    db.commit()
    return JSONResponse({"success": True})


@router.post("/stories/mention/request/{notif_id}/reject")
def reject_mention_request(notif_id: int, request: Request, db: Session = Depends(get_db)):
    user_id = request.session.get("user_id")
    if not user_id:
        return JSONResponse({"success": False}, status_code=401)

    notif = db.query(Notification).filter(
        Notification.id == notif_id,
        Notification.receiver_id == user_id,
        Notification.type == "mention_request",
    ).first()
    if not notif:
        return JSONResponse({"success": False, "error": "Not found"}, status_code=404)

    notif.status  = "declined"
    notif.is_read = True

    # Notify the requester that the mention was declined
    db.add(Notification(
        sender_id=user_id, receiver_id=notif.sender_id,
        type="mention_declined", is_read=False,
        story_id=notif.story_id,
        created_at=datetime.now(timezone.utc),
    ))
    db.commit()
    return JSONResponse({"success": True})