import logging
import uuid
from datetime import datetime, timezone, timedelta
from typing import Optional
import os
import re
import socketio
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from uuid import UUID
import shutil
from pathlib import Path
from fastapi import UploadFile, File, Query
from sqlalchemy.orm import selectinload
from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel
from typing import List, Optional
import socketio
from backend.fastapi_app.models import MessageReaction, MediaAttachment
from backend.fastapi_app.core.database import get_db, SessionLocal
from backend.fastapi_app.models.messages import Message
from backend.fastapi_app.models.conversations import Conversation
from backend.fastapi_app.models.conversation_members import ConversationMember
from backend.fastapi_app.models.message_reads import MessageRead
from backend.fastapi_app.models.message_deletion import MessageDeletion
from backend.fastapi_app.models.starred_messages import StarredMessage
from backend.fastapi_app.models.analytics_safety import UserBlock, Report
from backend.fastapi_app.models.conversation_clears import ConversationClear

BASE_DIR   = Path(__file__).resolve().parent.parent.parent.parent
UPLOAD_DIR = BASE_DIR / "media" / "chat_uploads"

log = logging.getLogger(__name__)

sio = socketio.AsyncServer(
    async_mode="asgi",
    cors_allowed_origins="*",
    logger=False,
    engineio_logger=False,
)

router = APIRouter(prefix="/api/chat", tags=["Chat"])

_sid_to_user: dict[str, str] = {}
_user_to_sids: dict[str, set] = {}
# Track last seen time per user  { user_id: datetime }
_user_last_seen: dict[str, datetime] = {}


def _register(sid: str, user_id: str):
    _sid_to_user[sid] = user_id
    _user_to_sids.setdefault(user_id, set()).add(sid)


def _unregister(sid: str) -> Optional[str]:
    user_id = _sid_to_user.pop(sid, None)
    if user_id:
        _user_to_sids.get(user_id, set()).discard(sid)
        if not _user_to_sids.get(user_id):
            _user_to_sids.pop(user_id, None)
            _user_last_seen[user_id] = datetime.now(timezone.utc)
    return user_id


def _online(user_id: str) -> bool:
    return bool(_user_to_sids.get(user_id))


def _last_seen_str(user_id: str) -> str:
    """Return human-readable last seen string."""
    if _online(user_id):
        return "Active now"
    ts = _user_last_seen.get(str(user_id))
    if not ts:
        return "Active status hidden"
    diff = datetime.now(timezone.utc) - ts
    secs = int(diff.total_seconds())
    if secs < 60:
        return "Active just now"
    elif secs < 3600:
        mins = secs // 60
        return f"Active {mins}m ago"
    elif secs < 86400:
        hrs = secs // 3600
        return f"Active {hrs}h ago"
    else:
        days = secs // 86400
        return f"Active {days}d ago"


def _room(a: str, b: str) -> str:
    uids = sorted([str(a), str(b)])
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{uids[0]}_{uids[1]}"))


def _normalize_url(url: str) -> str:
    if not url:
        return url
    if url.startswith("/media/chat_uploads/"):
        return url
    if "chat_uploads/" in url:
        return f"/media/chat_uploads/{url.split('chat_uploads/')[-1].split('/')[0]}"
    return f"/media/chat_uploads/{url.split('/')[-1]}"


def _serialize(msg: Message, db=None, starred_ids: set = None) -> dict:
    try:
        import json

        media_list = []
        for m in (getattr(msg, "media_attachments", None) or []):
            url = _normalize_url(m.file_url or "")
            if url:
                media_list.append({
                    "url": url,
                    "type": m.file_type or "image",
                    "file_name": m.file_name or "",
                    "file_size": m.file_size,
                    "width": m.width,
                    "height": m.height,
                })

        if not media_list:
            col_url = getattr(msg, "media_url", None)
            if col_url:
                media_list.append({
                    "url":  _normalize_url(col_url),
                    "type": getattr(msg, "media_type", None) or "image",
                })

        reactions_list = [
            {"user_id": str(r.user_id), "emoji": r.reaction_type}
            for r in (getattr(msg, "reactions", None) or [])
        ]

        reply_to_content = None
        reply_to_sender  = None
        reply_to_id      = getattr(msg, "reply_to_id", None)
        if reply_to_id and db:
            try:
                orig = db.query(Message).filter_by(id=reply_to_id).first()
                if orig:
                    reply_to_content = orig.content or ("🎤 Voice" if orig.media_type == "audio" else "📷 Media")
                    reply_to_sender  = str(orig.sender_id)
            except Exception:
                pass

        # Forwarded from info
        forwarded_from_id = getattr(msg, "forwarded_from_id", None)
        forwarded_from_name = None
        if forwarded_from_id and db:
            try:
                orig = db.query(Message).filter_by(id=forwarded_from_id).first()
                if orig:
                    from backend.fastapi_app.models.user import User
                    sender = db.query(User).filter_by(id=orig.sender_id).first()
                    forwarded_from_name = sender.username if sender else "Someone"
            except Exception:
                pass

        post_data = None
        shared_post_id = getattr(msg, "shared_post_id", None)
        if shared_post_id and db:
            try:
                from backend.fastapi_app.models.posts import Post
                p = db.query(Post).filter(Post.id == int(shared_post_id)).first()
                if p:
                    post_data = {
                        "id":        str(p.id),
                        "thumbnail": p.image,
                        "caption":   (p.content or "")[:100],
                        "username":  p.author.username if p.author else "",
                        "avatar":    p.author.profile.avatar if (p.author and p.author.profile) else None,
                    }
            except Exception as e:
                log.warning("post_data fetch failed: %s", e)

        meta = {}
        raw_meta = getattr(msg, "message_metadata", None)
        if raw_meta:
            try:
                meta = json.loads(raw_meta) if isinstance(raw_meta, str) else dict(raw_meta or {})
            except Exception:
                meta = {}

        msg_type = getattr(msg, "message_type", None)

        reel_id        = None
        reel_video_url = None
        if msg_type == "reel_share":
            reel_id        = meta.get("reel_id") or str(shared_post_id or "")
            reel_video_url = meta.get("reel_video_url") or getattr(msg, "media_url", None)

        story_id              = meta.get("story_id")
        story_media_url       = meta.get("story_media_url") or (
                                    getattr(msg, "media_url", None)
                                    if msg_type == "story_share" else None
                                )
        story_media_type      = meta.get("story_media_type") or (
                                    getattr(msg, "media_type", None)
                                    if msg_type == "story_share" else None
                                )
        story_author_username = meta.get("story_author_username") or meta.get("reel_author_username")
        story_author_avatar   = meta.get("story_author_avatar") or meta.get("reel_author_avatar", "")

        # Is starred
        msg_id_str = str(msg.id)
        is_starred = msg_id_str in (starred_ids or set())

        # Disappears at
        disappears_at = getattr(msg, "disappears_at", None)

        # Is pinned in conversation
        is_pinned_msg = getattr(msg, "is_pinned", False)

        # Seen count from message_reads
        seen_count = 0
        if db:
            try:
                seen_count = db.query(MessageRead).filter_by(message_id=msg.id).count()
            except Exception:
                pass

        return {
            "id":                      str(msg.id),
            "conversation_id":         str(msg.conversation_id),
            "sender_id":               str(msg.sender_id),
            "content":                 msg.content or "",
            "created_at":              msg.created_at.isoformat() if msg.created_at else None,
            "is_edited":               bool(getattr(msg, "is_edited", False)),
            "is_deleted_for_everyone": bool(getattr(msg, "is_deleted_for_everyone", False)),
            "media":                   media_list,
            "reactions":               reactions_list,
            "duration_seconds":        getattr(msg, "duration_seconds", None),
            "reply_to_id":             str(reply_to_id) if reply_to_id else None,
            "reply_to_content":        reply_to_content,
            "reply_to_sender":         reply_to_sender,
            "forwarded_from_id":       str(forwarded_from_id) if forwarded_from_id else None,
            "forwarded_from_name":     forwarded_from_name,
            "message_type":            msg_type,
            "shared_post_id":          str(shared_post_id) if shared_post_id else None,
            "post_data":               post_data,
            "story_id":                story_id,
            "story_media_url":         story_media_url,
            "story_media_type":        story_media_type,
            "story_author_username":   story_author_username,
            "story_author_avatar":     story_author_avatar,
            "story_expired":           meta.get("story_expired", False),
            "reel_id":                 reel_id,
            "reel_video_url":          reel_video_url,
            "is_starred":              is_starred,
            "is_pinned":               bool(is_pinned_msg),
            "disappears_at":           disappears_at.isoformat() if disappears_at else None,
            "seen_count":              seen_count,
        }
    except Exception as e:
        log.error("_serialize error msg=%s: %s", getattr(msg, "id", "?"), e, exc_info=True)
        return {"id": str(getattr(msg, "id", "unknown")), "content": "Error", "media": [], "reactions": []}


# ─── Socket.IO Events ─────────────────────────────────────────────────────────

@sio.event
async def connect(sid, environ, auth=None):
    token = (auth or {}).get("token", "")
    if not token:
        return False
    _register(sid, token)
    await sio.enter_room(sid, f"user_{token}")
    await sio.emit("presence", {
        "user_id": token,
        "online": True,
        "last_seen": "Active now",
    })
    log.info("SIO connect user=%s sid=%s", token, sid)


@sio.event
async def disconnect(sid):
    user_id = _unregister(sid)
    if user_id:
        if not _online(user_id):
            await sio.emit("presence", {
                "user_id": user_id,
                "online": False,
                "last_seen": _last_seen_str(user_id),
            })
        log.info("SIO disconnect user=%s sid=%s", user_id, sid)


@sio.on("join_conversation")
async def handle_join(sid, data):
    user_id  = _sid_to_user.get(sid)
    other_id = str(data.get("other_user_id", ""))
    if not user_id or not other_id:
        return
    room_id = _room(user_id, other_id)
    await sio.enter_room(sid, room_id)
    await sio.emit("presence", {
        "user_id": other_id,
        "online": _online(other_id),
        "last_seen": _last_seen_str(other_id),
    }, to=sid)


@sio.on("send_message")
async def handle_send_message(sid, data):
    sender_id        = _sid_to_user.get(sid)
    other_user_id    = str(data.get("other_user_id", ""))
    content          = data.get("content", "")
    media_url        = data.get("media_url")
    media_type       = data.get("media_type")
    duration_seconds = data.get("duration_seconds")
    reply_to_id_raw  = data.get("reply_to")
    shared_post_id   = data.get("shared_post_id")
    message_type     = data.get("message_type")
    forwarded_from_id_raw = data.get("forwarded_from_id")
    disappear_seconds = data.get("disappear_seconds")  # NEW: e.g. 86400 for 24h

    if not sender_id or not other_user_id:
        return
    if not content and not media_url and not shared_post_id and not message_type:
        return

    room_id   = _room(sender_id, other_user_id)
    room_uuid = uuid.UUID(room_id)

    stored_url  = _normalize_url(media_url) if media_url else None
    stored_type = media_type or ("image" if stored_url else None)

    db = SessionLocal()
    try:
        conv = db.query(Conversation).filter_by(id=room_uuid).first()
        if not conv:
            conv = Conversation(id=room_uuid, type="dm", created_by=uuid.UUID(sender_id))
            db.add(conv)
            db.add_all([
                ConversationMember(conversation_id=room_uuid, member_id=uuid.UUID(sender_id)),
                ConversationMember(conversation_id=room_uuid, member_id=uuid.UUID(other_user_id)),
            ])
            db.flush()

        new_msg_id    = uuid.uuid4()
        reply_to_uuid = None
        if reply_to_id_raw:
            try:
                reply_to_uuid = uuid.UUID(str(reply_to_id_raw))
            except (ValueError, AttributeError):
                pass

        forwarded_uuid = None
        if forwarded_from_id_raw:
            try:
                forwarded_uuid = uuid.UUID(str(forwarded_from_id_raw))
            except (ValueError, AttributeError):
                pass

        # Disappearing messages
        disappears_at = None
        if disappear_seconds and int(disappear_seconds) > 0:
            disappears_at = datetime.now(timezone.utc) + timedelta(seconds=int(disappear_seconds))

        new_msg = Message(
            id              = new_msg_id,
            conversation_id = room_uuid,
            sender_id       = uuid.UUID(sender_id),
            content         = content,
            media_url       = stored_url,
            media_type      = stored_type,
            created_at      = datetime.now(timezone.utc),
        )

        if hasattr(new_msg, "duration_seconds") and duration_seconds is not None:
            new_msg.duration_seconds = int(duration_seconds)
        if hasattr(new_msg, "reply_to_id") and reply_to_uuid is not None:
            new_msg.reply_to_id = reply_to_uuid
        if hasattr(new_msg, "forwarded_from_id") and forwarded_uuid is not None:
            new_msg.forwarded_from_id = forwarded_uuid
        if hasattr(new_msg, "shared_post_id") and shared_post_id is not None:
            new_msg.shared_post_id = int(shared_post_id)
        if hasattr(new_msg, "message_type") and message_type:
            new_msg.message_type = message_type
        if hasattr(new_msg, "disappears_at") and disappears_at:
            new_msg.disappears_at = disappears_at

        db.add(new_msg)
        db.flush()

        if stored_url:
            db.add(MediaAttachment(
                id         = uuid.uuid4(),
                message_id = new_msg_id,
                file_url   = stored_url,
                file_name  = stored_url.split("/")[-1],
                file_type  = stored_type or "image",
            ))

        if stored_type == "audio":
            preview = "🎤 Voice message"
        elif stored_type == "video":
            preview = "📹 Video"
        elif stored_type in ("image", "photo"):
            preview = "📷 Photo"
        elif forwarded_uuid:
            preview = f"↪️ {content[:40] if content else 'Forwarded'}"
        else:
            preview = content[:50] if content else "[Media]"

        conv.last_message_preview = preview
        conv.last_message_at      = datetime.now(timezone.utc)
        db.commit()

        msg_to_send = (
            db.query(Message)
            .options(
                selectinload(Message.media_attachments),
                selectinload(Message.reactions),
            )
            .filter(Message.id == new_msg_id)
            .first()
        )
        if not msg_to_send:
            return

        payload            = _serialize(msg_to_send, db)
        payload["room_id"] = room_id

        await sio.emit("new_message", payload, room=room_id)

    except Exception as e:
        db.rollback()
        log.error("handle_send_message error: %s", e, exc_info=True)
    finally:
        db.close()


@sio.on("typing")
async def handle_typing(sid, data):
    room_id   = data.get("room_id")
    user_id   = data.get("user_id")
    is_typing = data.get("typing", False)
    if not room_id or not user_id:
        return
    await sio.emit("typing", {"user_id": user_id, "typing": is_typing}, room=room_id, skip_sid=sid)


@sio.on("add_reaction")
async def handle_reaction(sid, data):
    uid     = _sid_to_user.get(sid)
    msg_id  = data.get("message_id")
    emoji   = data.get("emoji")
    room_id = data.get("room_id")
    if not all([uid, msg_id, emoji]):
        return
    db = SessionLocal()
    try:
        existing = db.query(MessageReaction).filter_by(
            message_id=UUID(msg_id), user_id=UUID(uid)
        ).first()
        if existing:
            if existing.reaction_type == emoji:
                # Toggle off - remove reaction
                db.delete(existing)
            else:
                existing.reaction_type = emoji
        else:
            db.add(MessageReaction(message_id=UUID(msg_id), user_id=UUID(uid), reaction_type=emoji))
        db.commit()
        await sio.emit("reaction_update", {"message_id": msg_id, "user_id": uid, "emoji": emoji}, room=room_id)
    except Exception as e:
        db.rollback()
        log.error("handle_reaction: %s", e, exc_info=True)
    finally:
        db.close()


@sio.on("delete_message")
async def handle_delete_message(sid, data):
    message_id  = data.get("message_id")
    room_id     = data.get("room_id")
    delete_type = data.get("type")
    user_id     = data.get("user_id")
    if not message_id:
        return
    db = SessionLocal()
    try:
        msg = db.query(Message).filter(Message.id == uuid.UUID(str(message_id))).first()
        if not msg:
            return
        if delete_type == "everyone":
            msg.is_deleted_for_everyone = True
            db.commit()
            await sio.emit("message_deleted_soft", {"message_id": str(message_id)}, room=room_id)
        elif delete_type == "me" and user_id:
            exists = db.query(MessageDeletion).filter_by(
                message_id=uuid.UUID(str(message_id)),
                user_id=uuid.UUID(str(user_id)),
            ).first()
            if not exists:
                db.add(MessageDeletion(
                    message_id=uuid.UUID(str(message_id)),
                    user_id=uuid.UUID(str(user_id)),
                ))
                db.commit()
            await sio.emit("message_deleted_soft", {"message_id": str(message_id)}, to=sid)
    except Exception as e:
        db.rollback()
        log.error("handle_delete_message: %s", e, exc_info=True)
    finally:
        db.close()


@sio.on("edit_message")
async def handle_edit(sid, data):
    user_id     = _sid_to_user.get(sid)
    message_id  = data.get("message_id")
    new_content = data.get("content")
    room_id     = data.get("room_id")
    if not all([user_id, message_id, new_content]):
        return
    db = SessionLocal()
    try:
        msg = db.query(Message).filter_by(id=uuid.UUID(message_id)).first()
        if not msg or str(msg.sender_id) != user_id:
            return
        msg.content   = new_content
        msg.is_edited = True
        msg.edited_at = datetime.now(timezone.utc)
        db.commit()
        actual_room = room_id or str(msg.conversation_id)
    except Exception as e:
        db.rollback()
        log.error("handle_edit: %s", e, exc_info=True)
        return
    finally:
        db.close()
    await sio.emit("message_edited", {
        "message_id": message_id,
        "content": new_content,
        "edited_at": datetime.now(timezone.utc).isoformat(),
    }, room=actual_room)


@sio.on("mark_seen")
async def handle_seen(sid, data):
    user_id    = _sid_to_user.get(sid)
    message_id = data.get("message_id")
    if not user_id or not message_id:
        return
    db = SessionLocal()
    try:
        msg = db.query(Message).filter_by(id=uuid.UUID(str(message_id))).first()
        if not msg or str(msg.sender_id) == user_id:
            return
        exists = db.query(MessageRead).filter_by(
            message_id=uuid.UUID(str(message_id)),
            user_id=uuid.UUID(user_id),
        ).first()
        if not exists:
            db.add(MessageRead(
                id         = uuid.uuid4(),
                message_id = uuid.UUID(str(message_id)),
                user_id    = uuid.UUID(user_id),
            ))
            db.commit()
        await sio.emit("seen_update", {
            "message_id": str(message_id),
            "seen_by": user_id,
            "seen_at": datetime.now(timezone.utc).isoformat(),
        }, room=f"user_{msg.sender_id}")
    except Exception as e:
        db.rollback()
        log.error("handle_seen: %s", e, exc_info=True)
    finally:
        db.close()


# ── PIN MESSAGE in conversation ───────────────────────────────  NEW
@sio.on("pin_message")
async def handle_pin_message(sid, data):
    user_id    = _sid_to_user.get(sid)
    message_id = data.get("message_id")
    room_id    = data.get("room_id")
    pinned     = data.get("pinned", True)
    if not user_id or not message_id:
        return
    db = SessionLocal()
    try:
        msg = db.query(Message).filter_by(id=uuid.UUID(str(message_id))).first()
        if not msg:
            return
        msg.is_pinned = pinned
        if pinned:
            msg.pinned_by = uuid.UUID(user_id)
        else:
            msg.pinned_by = None
        db.commit()
        await sio.emit("message_pinned", {
            "message_id": str(message_id),
            "pinned": pinned,
            "pinned_by": user_id,
        }, room=room_id)
    except Exception as e:
        db.rollback()
        log.error("handle_pin_message: %s", e, exc_info=True)
    finally:
        db.close()


# ── PIN / UNPIN CHAT ──────────────────────────────────────────
@sio.on("pin_chat")
async def handle_pin_chat(sid, data):
    user_id = _sid_to_user.get(sid)
    conv_id = data.get("conversation_id")
    pinned  = data.get("pinned", True)
    if not user_id or not conv_id:
        return
    db = SessionLocal()
    try:
        conv = db.query(Conversation).filter_by(id=uuid.UUID(conv_id)).first()
        if conv:
            conv.is_pinned = pinned
            if hasattr(conv, "pinned_by_user_id"):
                conv.pinned_by_user_id = uuid.UUID(user_id) if pinned else None
            db.commit()
        await sio.emit("chat_pinned", {"conversation_id": conv_id, "pinned": pinned}, to=sid)
    except Exception as e:
        db.rollback()
        log.error("handle_pin_chat: %s", e, exc_info=True)
    finally:
        db.close()


# ── MUTE / UNMUTE ─────────────────────────────────────────────
@sio.on("mute_chat")
async def handle_mute_chat(sid, data):
    user_id = _sid_to_user.get(sid)
    conv_id = data.get("conversation_id")
    muted   = data.get("muted", True)
    if not user_id or not conv_id:
        return
    db = SessionLocal()
    try:
        conv = db.query(Conversation).filter_by(id=uuid.UUID(conv_id)).first()
        if conv:
            conv.is_muted = muted
            if hasattr(conv, "muted_by_user_id"):
                conv.muted_by_user_id = uuid.UUID(user_id) if muted else None
            db.commit()
        await sio.emit("chat_muted", {"conversation_id": conv_id, "muted": muted}, to=sid)
    except Exception as e:
        db.rollback()
        log.error("handle_mute_chat: %s", e, exc_info=True)
    finally:
        db.close()


# ── ARCHIVE / UNARCHIVE ───────────────────────────────────────
@sio.on("archive_chat")
async def handle_archive_chat(sid, data):
    user_id  = _sid_to_user.get(sid)
    conv_id  = data.get("conversation_id")
    archived = data.get("archived", True)
    if not user_id or not conv_id:
        return
    db = SessionLocal()
    try:
        conv = db.query(Conversation).filter_by(id=uuid.UUID(conv_id)).first()
        if conv:
            conv.is_archived = archived
            if hasattr(conv, "archived_by_user_id"):
                conv.archived_by_user_id = uuid.UUID(user_id) if archived else None
            db.commit()
        await sio.emit("chat_archived", {"conversation_id": conv_id, "archived": archived}, to=sid)
    except Exception as e:
        db.rollback()
        log.error("handle_archive_chat: %s", e, exc_info=True)
    finally:
        db.close()


# ── MARK UNREAD ───────────────────────────────────────────────
@sio.on("mark_chat_unread")
async def handle_mark_unread(sid, data):
    user_id = _sid_to_user.get(sid)
    conv_id = data.get("conversation_id")
    if not user_id or not conv_id:
        return
    db = SessionLocal()
    try:
        last_msg = (
            db.query(Message)
            .filter(
                Message.conversation_id == uuid.UUID(conv_id),
                Message.sender_id != uuid.UUID(user_id),
            )
            .order_by(Message.created_at.desc())
            .first()
        )
        if last_msg:
            db.query(MessageRead).filter_by(
                message_id=last_msg.id,
                user_id=uuid.UUID(user_id),
            ).delete()
            db.commit()
        await sio.emit("chat_marked_unread", {"conversation_id": conv_id}, to=sid)
    except Exception as e:
        db.rollback()
        log.error("handle_mark_unread: %s", e, exc_info=True)
    finally:
        db.close()


# ── CLEAR CHAT ────────────────────────────────────────────────
@sio.on("clear_chat")
async def handle_clear_chat(sid, data):
    user_id = _sid_to_user.get(sid)
    conv_id = data.get("conversation_id")
    if not user_id or not conv_id:
        return
    db = SessionLocal()
    try:
        existing = db.query(ConversationClear).filter_by(
            user_id=uuid.UUID(user_id),
            conversation_id=uuid.UUID(conv_id),
        ).first()
        if existing:
            existing.cleared_at = datetime.now(timezone.utc)
        else:
            db.add(ConversationClear(
                user_id=uuid.UUID(user_id),
                conversation_id=uuid.UUID(conv_id),
            ))
        db.commit()
        await sio.emit("chat_cleared", {"conversation_id": conv_id}, to=sid)
    except Exception as e:
        db.rollback()
        log.error("handle_clear_chat: %s", e, exc_info=True)
    finally:
        db.close()


# ── DELETE CHAT ───────────────────────────────────────────────
@sio.on("delete_chat")
async def handle_delete_chat(sid, data):
    await handle_clear_chat(sid, data)
    conv_id = data.get("conversation_id")
    await sio.emit("chat_deleted", {"conversation_id": conv_id}, to=sid)


# ── BLOCK USER ────────────────────────────────────────────────
@sio.on("block_user")
async def handle_block_user(sid, data):
    blocker_id = _sid_to_user.get(sid)
    blocked_id = str(data.get("target_user_id", ""))
    if not blocker_id or not blocked_id:
        return
    db = SessionLocal()
    try:
        exists = db.query(UserBlock).filter_by(
            blocker_id=uuid.UUID(blocker_id),
            blocked_id=uuid.UUID(blocked_id),
        ).first()
        if not exists:
            db.add(UserBlock(
                blocker_id=uuid.UUID(blocker_id),
                blocked_id=uuid.UUID(blocked_id),
            ))
            db.commit()
        await sio.emit("user_blocked", {"user_id": blocked_id}, to=sid)
        await sio.emit("you_were_blocked", {"by_user_id": blocker_id}, room=f"user_{blocked_id}")
    except Exception as e:
        db.rollback()
        log.error("handle_block_user: %s", e, exc_info=True)
    finally:
        db.close()


# ── REPORT USER ───────────────────────────────────────────────
@sio.on("report_user")
async def handle_report_user(sid, data):
    reporter_id      = _sid_to_user.get(sid)
    reported_user_id = str(data.get("target_user_id", ""))
    reason           = data.get("reason", "other")
    if not reporter_id or not reported_user_id:
        return
    db = SessionLocal()
    try:
        from backend.fastapi_app.models.enums import ReportReason
        try:
            reason_enum = ReportReason(reason)
        except ValueError:
            reason_enum = ReportReason.other
        db.add(Report(
            reporter_id=uuid.UUID(reporter_id),
            reported_user_id=uuid.UUID(reported_user_id),
            reason=reason_enum,
        ))
        db.commit()
        await sio.emit("user_reported", {"success": True}, to=sid)
    except Exception as e:
        db.rollback()
        log.error("handle_report_user: %s", e, exc_info=True)
    finally:
        db.close()


# ── STAR / UNSTAR MESSAGE ─────────────────────────────────────
@sio.on("star_message")
async def handle_star_message(sid, data):
    user_id    = _sid_to_user.get(sid)
    message_id = str(data.get("message_id", ""))
    starred    = data.get("starred", True)
    if not user_id or not message_id:
        return
    db = SessionLocal()
    try:
        if starred:
            exists = db.query(StarredMessage).filter_by(
                user_id=uuid.UUID(user_id),
                message_id=uuid.UUID(message_id),
            ).first()
            if not exists:
                db.add(StarredMessage(
                    id=uuid.uuid4(),
                    user_id=uuid.UUID(user_id),
                    message_id=uuid.UUID(message_id),
                ))
                db.commit()
        else:
            db.query(StarredMessage).filter_by(
                user_id=uuid.UUID(user_id),
                message_id=uuid.UUID(message_id),
            ).delete()
            db.commit()
        await sio.emit("message_starred", {"message_id": message_id, "starred": starred}, to=sid)
    except Exception as e:
        db.rollback()
        log.error("handle_star_message: %s", e, exc_info=True)
    finally:
        db.close()


# ── DELETE FOR ME ─────────────────────────────────────────────
@sio.on("delete_message_for_me")
async def handle_delete_for_me(sid, data):
    user_id    = _sid_to_user.get(sid)
    message_id = str(data.get("message_id", ""))
    if not user_id or not message_id:
        return
    db = SessionLocal()
    try:
        exists = db.query(MessageDeletion).filter_by(
            user_id=uuid.UUID(user_id),
            message_id=uuid.UUID(message_id),
        ).first()
        if not exists:
            db.add(MessageDeletion(
                message_id=uuid.UUID(message_id),
                user_id=uuid.UUID(user_id),
            ))
            db.commit()
        await sio.emit("message_deleted_for_me", {"message_id": message_id}, to=sid)
    except Exception as e:
        db.rollback()
        log.error("handle_delete_for_me: %s", e, exc_info=True)
    finally:
        db.close()


# ── SET DISAPPEARING MESSAGES ─────────────────────────────────  NEW
@sio.on("set_disappearing")
async def handle_set_disappearing(sid, data):
    """Set disappearing message timer for a conversation."""
    user_id  = _sid_to_user.get(sid)
    conv_id  = data.get("conversation_id")
    seconds  = data.get("seconds", 0)  # 0 = off, 86400 = 24h, 604800 = 7d
    room_id  = data.get("room_id")
    if not user_id or not conv_id:
        return
    await sio.emit("disappearing_set", {
        "conversation_id": conv_id,
        "seconds": seconds,
        "set_by": user_id,
    }, room=room_id)


# ─── REST Endpoints ───────────────────────────────────────────────────────────

@router.get("/id/{other_user_id}")
async def get_conversation_id(other_user_id: str, current_user_id: str):
    return {"conversation_id": _room(current_user_id, other_user_id)}


# ── PAGINATED MESSAGES ────────────────────────────────────────  UPDATED
@router.get("/{conversation_id}")
def get_messages(
    conversation_id: str,
    limit: int = 50,
    before_id: Optional[str] = Query(None),     # NEW: cursor-based pagination
    current_user_id: str = Query(...),
    db: Session = Depends(get_db),
):
    try:
        # Get starred messages for this user
        starred_rows = db.query(StarredMessage).filter_by(
            user_id=uuid.UUID(current_user_id)
        ).all()
        starred_ids = {str(r.message_id) for r in starred_rows}

        q = (
            db.query(Message)
            .options(selectinload(Message.media_attachments), selectinload(Message.reactions))
            .filter(Message.conversation_id == uuid.UUID(conversation_id))
            .filter(Message.is_deleted_for_everyone == False)
            .filter(
                ~Message.id.in_(
                    db.query(MessageDeletion.message_id).filter(
                        MessageDeletion.user_id == uuid.UUID(current_user_id)
                    )
                )
            )
        )

        # Filter out cleared messages
        clear = db.query(ConversationClear).filter_by(
            user_id=uuid.UUID(current_user_id),
            conversation_id=uuid.UUID(conversation_id),
        ).first()
        if clear:
            q = q.filter(Message.created_at > clear.cleared_at)

        # Filter out expired disappearing messages
        q = q.filter(
            (Message.disappears_at == None) | (Message.disappears_at > datetime.now(timezone.utc))
        )

        # Cursor-based pagination
        if before_id:
            try:
                ref_msg = db.query(Message).filter_by(id=uuid.UUID(before_id)).first()
                if ref_msg:
                    q = q.filter(Message.created_at < ref_msg.created_at)
            except Exception:
                pass

        messages = q.order_by(Message.created_at.desc()).limit(limit).all()

        return {
            "messages": [_serialize(m, db, starred_ids) for m in reversed(messages)],
            "has_more": len(messages) == limit,
            "oldest_id": str(messages[-1].id) if messages else None,
        }
    except Exception as e:
        log.error("get_messages: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Error fetching messages")


# ── UNREAD COUNTS ─────────────────────────────────────────────  NEW
@router.get("/unread-counts")
def get_unread_counts(current_user_id: str = Query(...), db: Session = Depends(get_db)):
    """Return unread message count per conversation."""
    try:
        # Get all conversation IDs this user is in
        memberships = db.query(ConversationMember).filter_by(
            member_id=uuid.UUID(current_user_id)
        ).all()

        result = {}
        for m in memberships:
            conv_id = str(m.conversation_id)
            # Count messages from others that user hasn't read
            unread = (
                db.query(Message)
                .filter(
                    Message.conversation_id == m.conversation_id,
                    Message.sender_id != uuid.UUID(current_user_id),
                    Message.is_deleted_for_everyone == False,
                    ~Message.id.in_(
                        db.query(MessageRead.message_id).filter(
                            MessageRead.user_id == uuid.UUID(current_user_id)
                        )
                    ),
                )
                .count()
            )
            if unread > 0:
                result[conv_id] = unread

        return result
    except Exception as e:
        log.error("get_unread_counts: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


# ── STARRED MESSAGES ──────────────────────────────────────────  NEW
@router.get("/starred/{conversation_id}")
def get_starred_messages(
    conversation_id: str,
    current_user_id: str = Query(...),
    db: Session = Depends(get_db),
):
    try:
        starred_rows = (
            db.query(StarredMessage)
            .filter_by(user_id=uuid.UUID(current_user_id))
            .all()
        )
        starred_ids = {str(r.message_id) for r in starred_rows}

        messages = (
            db.query(Message)
            .options(selectinload(Message.media_attachments), selectinload(Message.reactions))
            .filter(Message.conversation_id == uuid.UUID(conversation_id))
            .filter(Message.id.in_([uuid.UUID(sid) for sid in starred_ids]))
            .filter(Message.is_deleted_for_everyone == False)
            .order_by(Message.created_at.desc())
            .all()
        )
        return {
            "starred_messages": [_serialize(m, db, starred_ids) for m in messages]
        }
    except Exception as e:
        log.error("get_starred_messages: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


# ── PINNED MESSAGES ───────────────────────────────────────────  NEW
@router.get("/pinned/{conversation_id}")
def get_pinned_messages(
    conversation_id: str,
    current_user_id: str = Query(...),
    db: Session = Depends(get_db),
):
    try:
        messages = (
            db.query(Message)
            .options(selectinload(Message.media_attachments), selectinload(Message.reactions))
            .filter(
                Message.conversation_id == uuid.UUID(conversation_id),
                Message.is_pinned == True,
                Message.is_deleted_for_everyone == False,
            )
            .order_by(Message.created_at.desc())
            .all()
        )
        return {
            "pinned_messages": [_serialize(m, db) for m in messages]
        }
    except Exception as e:
        log.error("get_pinned_messages: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


# ── SEARCH MESSAGES ───────────────────────────────────────────  NEW
@router.get("/search/{conversation_id}")
def search_messages(
    conversation_id: str,
    q: str = Query(..., min_length=1),
    current_user_id: str = Query(...),
    db: Session = Depends(get_db),
):
    try:
        messages = (
            db.query(Message)
            .options(selectinload(Message.media_attachments), selectinload(Message.reactions))
            .filter(
                Message.conversation_id == uuid.UUID(conversation_id),
                Message.content.ilike(f"%{q}%"),
                Message.is_deleted_for_everyone == False,
                ~Message.id.in_(
                    db.query(MessageDeletion.message_id).filter(
                        MessageDeletion.user_id == uuid.UUID(current_user_id)
                    )
                ),
            )
            .order_by(Message.created_at.desc())
            .limit(50)
            .all()
        )
        return {
            "results": [_serialize(m, db) for m in messages],
            "count": len(messages),
        }
    except Exception as e:
        log.error("search_messages: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


# ── LINK PREVIEW ──────────────────────────────────────────────  NEW
@router.get("/link-preview")
async def get_link_preview(url: str = Query(...)):
    """Basic OG/meta tag extraction for link preview."""
    import urllib.request
    import html
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            raw = resp.read(32768).decode("utf-8", errors="ignore")

        def og(prop: str) -> str:
            m = re.search(rf'<meta[^>]+property=["\']og:{prop}["\'][^>]+content=["\']([^"\']*)["\']', raw, re.I)
            if m:
                return html.unescape(m.group(1))
            m = re.search(rf'<meta[^>]+content=["\']([^"\']*)["\'][^>]+property=["\']og:{prop}["\']', raw, re.I)
            return html.unescape(m.group(1)) if m else ""

        title = og("title") or re.search(r"<title>(.*?)</title>", raw, re.I | re.S)
        if hasattr(title, "group"):
            title = html.unescape(title.group(1).strip())

        return {
            "url": url,
            "title": title if isinstance(title, str) else "",
            "description": og("description"),
            "image": og("image"),
            "site_name": og("site_name"),
        }
    except Exception as e:
        return {"url": url, "title": "", "description": "", "image": "", "error": str(e)}


# ── MESSAGE INFO ──────────────────────────────────────────────
@router.get("/message-info/{message_id}")
def get_message_info(
    message_id: str,
    current_user_id: str = Query(...),
    db: Session = Depends(get_db),
):
    try:
        msg = db.query(Message).filter(Message.id == uuid.UUID(message_id)).first()
        if not msg:
            raise HTTPException(status_code=404, detail="Not found")

        from backend.fastapi_app.models.user import User
        sender  = db.query(User).filter_by(id=msg.sender_id).first()

        reads = db.query(MessageRead).filter_by(message_id=msg.id).all()
        seen_by = []
        for r in reads:
            u = db.query(User).filter_by(id=r.user_id).first()
            seen_by.append({
                "user_id": str(r.user_id),
                "username": u.username if u else "Unknown",
                "read_at": r.read_at.isoformat() if r.read_at else None,
            })

        return {
            "id":          str(msg.id),
            "content":     msg.content or "",
            "sent_at":     msg.created_at.isoformat() if msg.created_at else None,
            "edited_at":   msg.edited_at.isoformat() if getattr(msg, "edited_at", None) else None,
            "is_edited":   bool(getattr(msg, "is_edited", False)),
            "sender_name": sender.username if sender else "Unknown",
            "seen_by":     seen_by,
            "disappears_at": msg.disappears_at.isoformat() if getattr(msg, "disappears_at", None) else None,
        }
    except HTTPException:
        raise
    except Exception as e:
        log.error("get_message_info: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/upload-media")
async def upload_media(file: UploadFile = File(...)):
    try:
        os.makedirs(UPLOAD_DIR, exist_ok=True)
        ext      = file.filename.rsplit(".", 1)[-1].lower() if "." in (file.filename or "") else "jpg"
        filename = f"{uuid.uuid4()}.{ext}"
        dest     = UPLOAD_DIR / filename

        with open(dest, "wb") as buf:
            shutil.copyfileobj(file.file, buf)

        if not dest.exists() or dest.stat().st_size == 0:
            raise RuntimeError(f"File not written: {dest}")

        # Media type detection
        if file.content_type and "audio" in file.content_type:
            media_type = "audio"
        elif file.content_type and "video" in file.content_type:
            media_type = "video"
        elif ext in {"mp4", "mov", "avi", "mkv", "webm"}:
            media_type = "video"
        elif ext in {"mp3", "ogg", "wav", "m4a", "aac", "flac"}:
            media_type = "audio"
        elif ext in {"pdf"}:
            media_type = "document"
        elif ext in {"doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt", "csv"}:
            media_type = "document"
        else:
            media_type = "image"

        file_size = dest.stat().st_size
        media_url = f"/media/chat_uploads/{filename}"
        log.info("upload_media: %s (%s) %d bytes", media_url, media_type, file_size)
        return {
            "url": media_url,
            "type": media_type,
            "file_name": file.filename,
            "file_size": file_size,
        }

    except Exception as e:
        log.error("upload_media: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Upload failed: {e}")


# ── Pydantic model ────────────────────────────────────────────
class StorySendRequest(BaseModel):
    story_id: int = 0
    story_media_url: str = ""
    story_media_type: str = "image"
    story_author_username: str = ""
    story_author_avatar: str = ""
    recipient_ids: List[str]
    sender_id: str = ""
    reel_id: str = ""
    reel_video_url: str = ""
    reel_thumbnail_url: str = ""
    message_type: str = "story_share"


@router.post("/send-story")
async def send_story_in_chat(
    req: StorySendRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    import traceback, json
    try:
        sender_id = req.sender_id or request.session.get("user_id")
        if not sender_id:
            raise HTTPException(status_code=401, detail="Not authenticated")

        sent_count = 0
        msg_type   = req.message_type or "story_share"

        for recipient_id in req.recipient_ids:
            try:
                conv = get_or_create_conversation(db, str(sender_id), str(recipient_id))

                if msg_type == "reel_share":
                    meta = {
                        "reel_id":              req.reel_id,
                        "reel_video_url":       req.reel_video_url,
                        "reel_author_username": req.story_author_username,
                        "reel_author_avatar":   req.story_author_avatar or "",
                    }
                    msg = Message(
                        id              = uuid.uuid4(),
                        conversation_id = conv.id,
                        sender_id       = uuid.UUID(str(sender_id)),
                        content         = "",
                        message_type    = "reel_share",
                        media_url       = req.reel_video_url,
                        media_type      = "video",
                        created_at      = datetime.now(timezone.utc),
                    )
                    if hasattr(msg, "message_metadata"):
                        msg.message_metadata = json.dumps(meta)
                else:
                    msg = Message(
                        id              = uuid.uuid4(),
                        conversation_id = conv.id,
                        sender_id       = uuid.UUID(str(sender_id)),
                        content         = "",
                        message_type    = "story_share",
                        media_url       = req.story_media_url,
                        media_type      = req.story_media_type or "image",
                        created_at      = datetime.now(timezone.utc),
                    )
                    if hasattr(msg, "message_metadata"):
                        msg.message_metadata = json.dumps({
                            "story_id":              req.story_id,
                            "story_author_username": req.story_author_username,
                            "story_author_avatar":   req.story_author_avatar or "",
                        })

                db.add(msg)
                db.commit()
                db.refresh(msg)

                room_id = _room(str(sender_id), str(recipient_id))

                if msg_type == "reel_share":
                    payload = {
                        "id": str(msg.id), "sender_id": str(sender_id),
                        "conversation_id": str(conv.id), "message_type": "reel_share",
                        "reel_id": req.reel_id, "reel_video_url": req.reel_video_url,
                        "story_author_username": req.story_author_username,
                        "story_author_avatar": req.story_author_avatar or "",
                        "content": "", "created_at": msg.created_at.isoformat(),
                        "media": [], "reactions": [],
                    }
                else:
                    payload = {
                        "id": str(msg.id), "sender_id": str(sender_id),
                        "conversation_id": str(conv.id), "message_type": "story_share",
                        "story_id": req.story_id, "story_media_url": req.story_media_url,
                        "story_media_type": req.story_media_type,
                        "story_author_username": req.story_author_username,
                        "story_author_avatar": req.story_author_avatar or "",
                        "story_expired": False, "content": "",
                        "created_at": msg.created_at.isoformat(),
                        "media": [], "reactions": [],
                    }

                await sio.emit("new_message", payload, room=room_id)
                sent_count += 1

            except Exception as e:
                db.rollback()
                log.error("send_story recipient=%s error: %s", recipient_id, e, exc_info=True)
                continue

        return {"success": True, "sent_to": sent_count}

    except HTTPException:
        raise
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@sio.on("call_offer")
async def handle_call_offer(sid, data):
    to_uid = str(data.get("to", ""))
    if not to_uid:
        return
    await sio.emit("call_offer", {
        "from":      _sid_to_user.get(sid, ""),
        "from_name": data.get("from_name", ""),
        "call_type": data.get("call_type", "voice"),
        "sdp":       data.get("sdp"),
    }, room=f"user_{to_uid}")


@sio.on("call_answer")
async def handle_call_answer(sid, data):
    to_uid = str(data.get("to", ""))
    if not to_uid:
        return
    await sio.emit("call_answer", {
        "from": _sid_to_user.get(sid, ""),
        "sdp":  data.get("sdp"),
    }, room=f"user_{to_uid}")


@sio.on("ice_candidate")
async def handle_ice_candidate(sid, data):
    to_uid = str(data.get("to", ""))
    if not to_uid:
        return
    await sio.emit("ice_candidate", {
        "from":      _sid_to_user.get(sid, ""),
        "candidate": data.get("candidate"),
    }, room=f"user_{to_uid}")


@sio.on("call_end")
async def handle_call_end(sid, data):
    to_uid = str(data.get("to", ""))
    if not to_uid:
        return
    await sio.emit("call_end", {"from": _sid_to_user.get(sid, "")}, room=f"user_{to_uid}")


def get_or_create_conversation(db: Session, sender_id, recipient_id) -> Conversation:
    room_id   = _room(str(sender_id), str(recipient_id))
    room_uuid = uuid.UUID(room_id)
    conv      = db.query(Conversation).filter_by(id=room_uuid).first()
    if not conv:
        conv = Conversation(id=room_uuid, type="dm", created_by=uuid.UUID(str(sender_id)))
        db.add(conv)
        db.add_all([
            ConversationMember(conversation_id=room_uuid, member_id=uuid.UUID(str(sender_id))),
            ConversationMember(conversation_id=room_uuid, member_id=uuid.UUID(str(recipient_id))),
        ])
        db.flush()
    return conv


from backend.fastapi_app.routers.chat_socketio_mention import register_mention_events
register_mention_events(sio, _sid_to_user)