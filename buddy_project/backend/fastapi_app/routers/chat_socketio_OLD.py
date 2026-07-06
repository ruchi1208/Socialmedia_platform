import logging
import uuid
from datetime import datetime, timezone
from typing import Optional
import os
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


def _register(sid: str, user_id: str):
    _sid_to_user[sid] = user_id
    _user_to_sids.setdefault(user_id, set()).add(sid)


def _unregister(sid: str) -> Optional[str]:
    user_id = _sid_to_user.pop(sid, None)
    if user_id:
        _user_to_sids.get(user_id, set()).discard(sid)
        if not _user_to_sids.get(user_id):
            _user_to_sids.pop(user_id, None)
    return user_id


def _online(user_id: str) -> bool:
    return bool(_user_to_sids.get(user_id))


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


def _serialize(msg: Message, db=None) -> dict:
    try:
        import json

        media_list = []
        for m in (getattr(msg, "media_attachments", None) or []):
            url = _normalize_url(m.file_url or "")
            if url:
                media_list.append({"url": url, "type": m.file_type or "image"})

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

        # ── message_metadata parse karo ──
        meta = {}
        raw_meta = getattr(msg, "message_metadata", None)
        if raw_meta:
            try:
                meta = json.loads(raw_meta) if isinstance(raw_meta, str) else dict(raw_meta or {})
            except Exception:
                meta = {}

        msg_type = getattr(msg, "message_type", None)

        # ── Reel fields ──
        reel_id        = None
        reel_video_url = None
        if msg_type == "reel_share":
            reel_id        = meta.get("reel_id") or str(shared_post_id or "")
            reel_video_url = meta.get("reel_video_url") or getattr(msg, "media_url", None)

        # ── Story fields ──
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
            "message_type":            msg_type,
            "shared_post_id":          str(shared_post_id) if shared_post_id else None,
            "post_data":               post_data,
            # Story fields
            "story_id":                story_id,
            "story_media_url":         story_media_url,
            "story_media_type":        story_media_type,
            "story_author_username":   story_author_username,
            "story_author_avatar":     story_author_avatar,
            "story_expired":           meta.get("story_expired", False),
            # Reel fields
            "reel_id":                 reel_id,
            "reel_video_url":          reel_video_url,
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
    await sio.emit("presence", {"user_id": token, "online": True})
    log.info("SIO connect user=%s sid=%s", token, sid)


@sio.event
async def disconnect(sid):
    user_id = _unregister(sid)
    if user_id:
        if not _online(user_id):
            await sio.emit("presence", {"user_id": user_id, "online": False})
        log.info("SIO disconnect user=%s sid=%s", user_id, sid)


@sio.on("join_conversation")
async def handle_join(sid, data):
    user_id  = _sid_to_user.get(sid)
    other_id = str(data.get("other_user_id", ""))
    if not user_id or not other_id:
        return
    room_id = _room(user_id, other_id)
    await sio.enter_room(sid, room_id)
    await sio.emit("presence", {"user_id": other_id, "online": _online(other_id)}, to=sid)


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

    log.info("send_message sender=%s other=%s media_type=%s reply_to=%s",
             sender_id, other_user_id, media_type, reply_to_id_raw)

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
                ConversationMember(conversation_id=room_uuid, user_id=uuid.UUID(sender_id)),
                ConversationMember(conversation_id=room_uuid, user_id=uuid.UUID(other_user_id)),
            ])
            db.flush()

        new_msg_id = uuid.uuid4()

        reply_to_uuid = None
        if reply_to_id_raw:
            try:
                reply_to_uuid = uuid.UUID(str(reply_to_id_raw))
            except (ValueError, AttributeError):
                pass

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
          # ★ ADD THESE:
        if hasattr(new_msg, "shared_post_id") and shared_post_id is not None:
            new_msg.shared_post_id = int(shared_post_id) 
        if hasattr(new_msg, "message_type") and message_type:
            new_msg.message_type = message_type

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
        db.commit()
        actual_room = room_id or str(msg.conversation_id)
    except Exception as e:
        db.rollback()
        log.error("handle_edit: %s", e, exc_info=True)
        return
    finally:
        db.close()

    await sio.emit("message_edited", {"message_id": message_id, "content": new_content}, room=actual_room)


@sio.on("mark_seen")
async def handle_seen(sid, data):
    user_id    = _sid_to_user.get(sid)
    message_id = data.get("message_id")
    if not user_id or not message_id:
        return

    db = SessionLocal()
    try:
        msg = db.query(Message).filter_by(id=uuid.UUID(str(message_id))).first()
        if not msg:
            return
        if str(msg.sender_id) == user_id:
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

        sender_room = f"user_{msg.sender_id}"
        await sio.emit("seen_update", {"message_id": str(message_id), "seen_by": user_id}, room=sender_room)

    except Exception as e:
        db.rollback()
        log.error("handle_seen: %s", e, exc_info=True)
    finally:
        db.close()


# ─── REST Endpoints ───────────────────────────────────────────────────────────

@router.get("/id/{other_user_id}")
async def get_conversation_id(other_user_id: str, current_user_id: str):
    return {"conversation_id": _room(current_user_id, other_user_id)}


@router.get("/{conversation_id}")
def get_messages(
    conversation_id: str,
    limit: int = 50,
    current_user_id: str = Query(...),
    db: Session = Depends(get_db),
):
    try:
        messages = (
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
            .order_by(Message.created_at.desc())
            .limit(limit)
            .all()
        )
        return {
            "messages": [_serialize(m, db) for m in reversed(messages)],
            "has_more": len(messages) == limit,
        }
    except Exception as e:
        log.error("get_messages: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Error fetching messages")


@router.post("/upload-media")
async def upload_media(file: UploadFile = File(...)):
    try:
        os.makedirs(UPLOAD_DIR, exist_ok=True)
        ext = file.filename.rsplit(".", 1)[-1].lower() if "." in (file.filename or "") else "jpg"
        filename = f"{uuid.uuid4()}.{ext}"
        dest     = UPLOAD_DIR / filename

        with open(dest, "wb") as buf:
            shutil.copyfileobj(file.file, buf)

        if not dest.exists() or dest.stat().st_size == 0:
            raise RuntimeError(f"File not written: {dest}")

        if ext in {"mp4", "mov", "avi", "webm", "mkv"}:
            media_type = "video"
        elif ext in {"mp3", "ogg", "wav", "m4a", "aac", "flac"}:
            media_type = "audio"
        elif ext in {"webm"}:
            media_type = "audio" if "audio" in (file.content_type or "") else "video"
        else:
            media_type = "image"

        if file.content_type and "audio" in file.content_type:
            media_type = "audio"

        media_url = f"/media/chat_uploads/{filename}"
        log.info("upload_media: %s (%s) %d bytes", media_url, media_type, dest.stat().st_size)
        return {"url": media_url, "type": media_type}

    except Exception as e:
        log.error("upload_media: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Upload failed: {e}")


# ── Pydantic model ────────────────────────────────────────
class StorySendRequest(BaseModel):
    story_id: int = 0
    story_media_url: str = ""
    story_media_type: str = "image"
    story_author_username: str = ""
    story_author_avatar: str = ""
    recipient_ids: List[str]
    sender_id: str = ""
    # Reel fields
    reel_id: str = ""
    reel_video_url: str = ""
    reel_thumbnail_url: str = ""
    message_type: str = "story_share"  # "reel_share" or "story_share"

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
        msg_type = req.message_type or "story_share"

        for recipient_id in req.recipient_ids:
            try:
                conv = get_or_create_conversation(db, str(sender_id), str(recipient_id))

                if msg_type == "reel_share":
                    # Reel data ko message_metadata ma store karo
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
                    # message_metadata column hoy to store karo
                    if hasattr(msg, "message_metadata"):
                        msg.message_metadata = json.dumps(meta)

                else:
                    # Story - existing columns use karo jo available hoy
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

                # Socket payload — frontend ne shu joie che te sab pass karo
                if msg_type == "reel_share":
                    payload = {
                        "id":               str(msg.id),
                        "sender_id":        str(sender_id),
                        "conversation_id":  str(conv.id),
                        "message_type":     "reel_share",
                        "reel_id":          req.reel_id,
                        "reel_video_url":   req.reel_video_url,
                        "story_author_username": req.story_author_username,
                        "story_author_avatar":   req.story_author_avatar or "",
                        "content":          "",
                        "created_at":       msg.created_at.isoformat(),
                        "media":            [],
                        "reactions":        [],
                    }
                else:
                    payload = {
                        "id":               str(msg.id),
                        "sender_id":        str(sender_id),
                        "conversation_id":  str(conv.id),
                        "message_type":     "story_share",
                        "story_id":         req.story_id,
                        "story_media_url":  req.story_media_url,
                        "story_media_type": req.story_media_type,
                        "story_author_username": req.story_author_username,
                        "story_author_avatar":   req.story_author_avatar or "",
                        "story_expired":    False,
                        "content":          "",
                        "created_at":       msg.created_at.isoformat(),
                        "media":            [],
                        "reactions":        [],
                    }

                await sio.emit("new_message", payload, room=room_id)
                sent_count += 1

            except Exception as e:
                db.rollback()
                log.error("send_story recipient=%s error: %s", recipient_id, e, exc_info=True)
                print(f"SEND_STORY_LOOP_ERROR: {e}")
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
    log.info("call_offer from=%s to=%s type=%s", _sid_to_user.get(sid), to_uid, data.get("call_type"))


@sio.on("call_answer")
async def handle_call_answer(sid, data):
    to_uid = str(data.get("to", ""))
    if not to_uid:
        return
    await sio.emit("call_answer", {
        "from": _sid_to_user.get(sid, ""),
        "sdp":  data.get("sdp"),
    }, room=f"user_{to_uid}")
    log.info("call_answer from=%s to=%s", _sid_to_user.get(sid), to_uid)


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
    await sio.emit("call_end", {
        "from": _sid_to_user.get(sid, ""),
    }, room=f"user_{to_uid}")
    log.info("call_end from=%s to=%s", _sid_to_user.get(sid), to_uid)
    
    
def get_or_create_conversation(
    db: Session, sender_id, recipient_id
) -> Conversation:
    room_id   = _room(str(sender_id), str(recipient_id))
    room_uuid = uuid.UUID(room_id)
    conv      = db.query(Conversation).filter_by(id=room_uuid).first()
    if not conv:
        conv = Conversation(
            id=room_uuid,
            type="dm",
            created_by=uuid.UUID(str(sender_id)),
        )
        db.add(conv)
        db.add_all([
        ConversationMember(
            conversation_id=room_uuid,
            user_id=uuid.UUID(str(sender_id)),     # ← user_id
        ),
        ConversationMember(
            conversation_id=room_uuid,
            user_id=uuid.UUID(str(recipient_id)),  # ← user_id
        ),
        ])
        db.flush()
    return conv