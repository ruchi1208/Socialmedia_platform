# backend/fastapi_app/routers/groups_router.py
"""
Complete Group System
=====================
Features:
  - Create group (any authenticated user)
  - Get my groups
  - Get group detail + member list
  - Add / remove members  (any member can add; only adder/admin can remove)
  - Edit group name & avatar
  - Leave group
  - Delete group (creator only)
  - Voice/video call signalling via Socket.IO (reuses chat_socketio.py sio)

DB tables used:
  - conversations   (type="group", name, avatar, created_by)
  - conversation_members (conversation_id, user_id, role: "admin"|"member")
  - messages        (for system messages like "X joined", "X left")

Mount in main.py:
  from backend.fastapi_app.routers.groups_router import router as groups_router
  app.include_router(groups_router)
"""

import uuid
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete, and_
from sqlalchemy.orm import selectinload

from backend.fastapi_app.core.deps import get_db, get_current_user_id
from backend.fastapi_app.models.conversations import Conversation
from backend.fastapi_app.models.conversation_members import ConversationMember
from backend.fastapi_app.models.messages import Message
from backend.fastapi_app.models.user import User

router = APIRouter(prefix="/api/groups", tags=["Groups"])


# ─── Pydantic schemas ─────────────────────────────────────────────────────────

class GroupCreate(BaseModel):
    name: str
    member_ids: List[uuid.UUID] = []   # optional initial members besides creator


class GroupUpdate(BaseModel):
    name: Optional[str] = None
    avatar: Optional[str] = None       # URL after upload


class MembersAdd(BaseModel):
    user_ids: List[uuid.UUID]


# ─── Helpers ──────────────────────────────────────────────────────────────────

async def _get_group_or_404(db: AsyncSession, group_id: uuid.UUID) -> Conversation:
    result = await db.execute(
        select(Conversation).where(
            Conversation.id == group_id,
            Conversation.type == "group",
        )
    )
    group = result.scalar_one_or_none()
    if not group:
        raise HTTPException(status_code=404, detail="Group not found.")
    return group


async def _require_member(
    db: AsyncSession,
    group_id: uuid.UUID,
    user_id: uuid.UUID,
) -> ConversationMember:
    result = await db.execute(
        select(ConversationMember).where(
            ConversationMember.conversation_id == group_id,
            ConversationMember.user_id == user_id,
        )
    )
    member = result.scalar_one_or_none()
    if not member:
        raise HTTPException(status_code=403, detail="You are not a member of this group.")
    return member


async def _require_admin(
    db: AsyncSession,
    group_id: uuid.UUID,
    user_id: uuid.UUID,
) -> ConversationMember:
    member = await _require_member(db, group_id, user_id)
    if member.role != "admin":
        raise HTTPException(status_code=403, detail="Only admins can do this.")
    return member


async def _post_system_message(
    db: AsyncSession,
    group_id: uuid.UUID,
    text: str,
) -> None:
    """Post a system notification message (e.g. 'Alice joined')."""
    msg = Message(
        id              = uuid.uuid4(),
        conversation_id = group_id,
        sender_id       = None,          # None = system message
        content         = text,
        message_type    = "system",
        created_at      = datetime.now(timezone.utc),
    )
    db.add(msg)


async def _user_display(db: AsyncSession, user_id: uuid.UUID) -> dict:
    result = await db.execute(select(User).where(User.id == user_id))
    u = result.scalar_one_or_none()
    if not u:
        return {"id": str(user_id), "username": "Unknown", "avatar": None}
    return {
        "id":       str(u.id),
        "username": u.username,
        "avatar":   getattr(u, "profile_picture", None),
    }


# ─── 1. Create Group ──────────────────────────────────────────────────────────

@router.post("")
async def create_group(
    payload:         GroupCreate,
    db:              AsyncSession = Depends(get_db),
    current_user_id: uuid.UUID    = Depends(get_current_user_id),
):
    """Create a new group. Creator becomes admin automatically."""
    if not payload.name.strip():
        raise HTTPException(status_code=400, detail="Group name cannot be empty.")

    group = Conversation(
        id         = uuid.uuid4(),
        type       = "group",
        name       = payload.name.strip(),
        created_by = current_user_id,
        created_at = datetime.now(timezone.utc),
    )
    db.add(group)
    await db.flush()

    # Creator → admin
    db.add(ConversationMember(
        conversation_id = group.id,
        user_id         = current_user_id,
        role            = "admin",
        joined_at       = datetime.now(timezone.utc),
    ))

    # Initial members → role "member"
    seen = {current_user_id}
    for uid in payload.member_ids:
        if uid not in seen:
            db.add(ConversationMember(
                conversation_id = group.id,
                user_id         = uid,
                role            = "member",
                joined_at       = datetime.now(timezone.utc),
            ))
            seen.add(uid)

    await _post_system_message(db, group.id, f"Group '{payload.name}' created.")
    await db.commit()

    return {
        "id":         str(group.id),
        "name":       group.name,
        "created_by": str(current_user_id),
        "members":    len(seen),
    }


# ─── 2. My Groups ─────────────────────────────────────────────────────────────

@router.get("")
async def get_my_groups(
    db:              AsyncSession = Depends(get_db),
    current_user_id: uuid.UUID    = Depends(get_current_user_id),
):
    """Return all groups the current user belongs to."""
    result = await db.execute(
        select(Conversation)
        .join(ConversationMember, ConversationMember.conversation_id == Conversation.id)
        .where(
            ConversationMember.user_id == current_user_id,
            Conversation.type == "group",
        )
        .order_by(Conversation.created_at.desc())
    )
    groups = result.scalars().all()

    return {
        "groups": [
            {
                "id":     str(g.id),
                "name":   g.name,
                "avatar": getattr(g, "avatar", None),
            }
            for g in groups
        ]
    }


# ─── 3. Group Detail + Member List ───────────────────────────────────────────

@router.get("/{group_id}")
async def get_group_detail(
    group_id:        uuid.UUID,
    db:              AsyncSession = Depends(get_db),
    current_user_id: uuid.UUID    = Depends(get_current_user_id),
):
    group = await _get_group_or_404(db, group_id)
    await _require_member(db, group_id, current_user_id)

    result = await db.execute(
        select(ConversationMember, User)
        .join(User, User.id == ConversationMember.user_id)
        .where(ConversationMember.conversation_id == group_id)
    )
    rows = result.all()

    members = [
        {
            "id":        str(user.id),
            "username":  user.username,
            "avatar":    getattr(user, "profile_picture", None),
            "role":      member.role,
            "joined_at": member.joined_at.isoformat() if member.joined_at else None,
        }
        for member, user in rows
    ]

    return {
        "id":         str(group.id),
        "name":       group.name,
        "avatar":     getattr(group, "avatar", None),
        "created_by": str(group.created_by),
        "created_at": group.created_at.isoformat() if group.created_at else None,
        "members":    members,
        "total":      len(members),
    }


# ─── 4. Edit Group Name / Avatar ─────────────────────────────────────────────

@router.patch("/{group_id}")
async def update_group(
    group_id:        uuid.UUID,
    payload:         GroupUpdate,
    db:              AsyncSession = Depends(get_db),
    current_user_id: uuid.UUID    = Depends(get_current_user_id),
):
    """Any member can edit name/avatar."""
    group = await _get_group_or_404(db, group_id)
    await _require_member(db, group_id, current_user_id)

    if payload.name is not None:
        if not payload.name.strip():
            raise HTTPException(status_code=400, detail="Group name cannot be empty.")
        group.name = payload.name.strip()

    if payload.avatar is not None:
        group.avatar = payload.avatar

    await db.commit()
    return {"success": True, "name": group.name, "avatar": getattr(group, "avatar", None)}


@router.post("/{group_id}/avatar")
async def upload_group_avatar(
    group_id:        uuid.UUID,
    file:            UploadFile = File(...),
    db:              AsyncSession = Depends(get_db),
    current_user_id: uuid.UUID    = Depends(get_current_user_id),
):
    """Upload group avatar image. Returns URL to pass into PATCH /avatar."""
    import os, shutil
    from pathlib import Path

    group = await _get_group_or_404(db, group_id)
    await _require_member(db, group_id, current_user_id)

    upload_dir = Path("media/group_avatars")
    os.makedirs(upload_dir, exist_ok=True)
    ext      = (file.filename or "jpg").rsplit(".", 1)[-1].lower()
    filename = f"{group_id}.{ext}"
    dest     = upload_dir / filename

    with open(dest, "wb") as buf:
        shutil.copyfileobj(file.file, buf)

    avatar_url    = f"/media/group_avatars/{filename}"
    group.avatar  = avatar_url
    await db.commit()

    return {"url": avatar_url}


# ─── 5. Add Members ───────────────────────────────────────────────────────────

@router.post("/{group_id}/members")
async def add_members(
    group_id:        uuid.UUID,
    payload:         MembersAdd,
    db:              AsyncSession = Depends(get_db),
    current_user_id: uuid.UUID    = Depends(get_current_user_id),
):
    """Any member can add new members."""
    await _get_group_or_404(db, group_id)
    await _require_member(db, group_id, current_user_id)

    # Existing members
    result = await db.execute(
        select(ConversationMember.user_id).where(
            ConversationMember.conversation_id == group_id
        )
    )
    existing = {row[0] for row in result.all()}

    added = []
    for uid in payload.user_ids:
        if uid not in existing:
            db.add(ConversationMember(
                conversation_id = group_id,
                user_id         = uid,
                role            = "member",
                joined_at       = datetime.now(timezone.utc),
            ))
            existing.add(uid)
            added.append(uid)

    for uid in added:
        info = await _user_display(db, uid)
        await _post_system_message(db, group_id, f"{info['username']} joined the group.")

    await db.commit()
    return {"success": True, "added": len(added)}


# ─── 6. Remove Member (admin only) ───────────────────────────────────────────

@router.delete("/{group_id}/members/{target_user_id}")
async def remove_member(
    group_id:        uuid.UUID,
    target_user_id:  uuid.UUID,
    db:              AsyncSession = Depends(get_db),
    current_user_id: uuid.UUID    = Depends(get_current_user_id),
):
    """Only admins can remove other members (cannot remove creator)."""
    group = await _get_group_or_404(db, group_id)
    await _require_admin(db, group_id, current_user_id)

    if target_user_id == group.created_by:
        raise HTTPException(status_code=400, detail="Cannot remove the group creator.")

    result = await db.execute(
        select(ConversationMember).where(
            ConversationMember.conversation_id == group_id,
            ConversationMember.user_id == target_user_id,
        )
    )
    member = result.scalar_one_or_none()
    if not member:
        raise HTTPException(status_code=404, detail="User is not in this group.")

    info = await _user_display(db, target_user_id)
    await db.delete(member)
    await _post_system_message(db, group_id, f"{info['username']} was removed from the group.")
    await db.commit()

    return {"success": True}


# ─── 7. Make Admin / Remove Admin ────────────────────────────────────────────

@router.patch("/{group_id}/members/{target_user_id}/role")
async def change_member_role(
    group_id:        uuid.UUID,
    target_user_id:  uuid.UUID,
    role:            str,               # "admin" or "member"
    db:              AsyncSession = Depends(get_db),
    current_user_id: uuid.UUID    = Depends(get_current_user_id),
):
    """Promote/demote a member. Only admins can do this."""
    if role not in ("admin", "member"):
        raise HTTPException(status_code=400, detail="role must be 'admin' or 'member'.")

    await _get_group_or_404(db, group_id)
    await _require_admin(db, group_id, current_user_id)

    result = await db.execute(
        select(ConversationMember).where(
            ConversationMember.conversation_id == group_id,
            ConversationMember.user_id == target_user_id,
        )
    )
    member = result.scalar_one_or_none()
    if not member:
        raise HTTPException(status_code=404, detail="User is not in this group.")

    member.role = role
    await db.commit()
    return {"success": True, "user_id": str(target_user_id), "role": role}


# ─── 8. Leave Group ───────────────────────────────────────────────────────────

@router.post("/{group_id}/leave")
async def leave_group(
    group_id:        uuid.UUID,
    db:              AsyncSession = Depends(get_db),
    current_user_id: uuid.UUID    = Depends(get_current_user_id),
):
    """Leave a group. Creator must transfer admin first."""
    group = await _get_group_or_404(db, group_id)

    if current_user_id == group.created_by:
        # Check if another admin exists
        result = await db.execute(
            select(ConversationMember).where(
                ConversationMember.conversation_id == group_id,
                ConversationMember.role == "admin",
                ConversationMember.user_id != current_user_id,
            )
        )
        other_admin = result.scalar_one_or_none()
        if not other_admin:
            raise HTTPException(
                status_code=400,
                detail="You are the only admin. Promote another member to admin before leaving.",
            )

    result = await db.execute(
        select(ConversationMember).where(
            ConversationMember.conversation_id == group_id,
            ConversationMember.user_id == current_user_id,
        )
    )
    member = result.scalar_one_or_none()
    if not member:
        raise HTTPException(status_code=400, detail="You are not in this group.")

    info = await _user_display(db, current_user_id)
    await db.delete(member)
    await _post_system_message(db, group_id, f"{info['username']} left the group.")
    await db.commit()

    return {"success": True}


# ─── 9. Delete Group (creator only) ──────────────────────────────────────────

@router.delete("/{group_id}")
async def delete_group(
    group_id:        uuid.UUID,
    db:              AsyncSession = Depends(get_db),
    current_user_id: uuid.UUID    = Depends(get_current_user_id),
):
    """Permanently delete the group. Only the creator can do this."""
    group = await _get_group_or_404(db, group_id)

    if group.created_by != current_user_id:
        raise HTTPException(status_code=403, detail="Only the group creator can delete this group.")

    # Cascade: members → messages → group
    await db.execute(
        delete(ConversationMember).where(ConversationMember.conversation_id == group_id)
    )
    await db.execute(
        delete(Message).where(Message.conversation_id == group_id)
    )
    await db.delete(group)
    await db.commit()

    return {"success": True, "message": "Group deleted."}


# ─── 10. Voice / Video Call (Socket.IO signalling) ───────────────────────────
# Group calls reuse the same sio instance from chat_socketio.py.
# Import it and register group-call events on it.
#
# Add this block at the bottom of your main.py AFTER importing sio:
#
#   from backend.fastapi_app.routers.groups_router import register_group_call_events
#   register_group_call_events(sio)
#
# Frontend emits:
#   socket.emit("group_call_start",  { group_id, call_type: "voice"|"video", from_name, sdp })
#   socket.emit("group_call_join",   { group_id, sdp })
#   socket.emit("group_call_leave",  { group_id })
#   socket.emit("group_ice",         { group_id, candidate })

def register_group_call_events(sio, sid_to_user: dict):
    """Register group voice/video call Socket.IO events on the shared sio instance."""

    @sio.on("group_call_start")
    async def handle_group_call_start(sid, data):
        group_id  = data.get("group_id")
        caller_id = sid_to_user.get(sid, "")
        if not group_id:
            return
        # Notify everyone in the group room (group_<id>)
        await sio.emit("group_call_incoming", {
            "group_id":  group_id,
            "from":      caller_id,
            "from_name": data.get("from_name", ""),
            "call_type": data.get("call_type", "voice"),
            "sdp":       data.get("sdp"),
        }, room=f"group_{group_id}", skip_sid=sid)

    @sio.on("group_call_join")
    async def handle_group_call_join(sid, data):
        group_id = data.get("group_id")
        user_id  = sid_to_user.get(sid, "")
        if not group_id:
            return
        await sio.enter_room(sid, f"group_{group_id}")
        await sio.emit("group_call_peer_joined", {
            "group_id": group_id,
            "from":     user_id,
            "sdp":      data.get("sdp"),
        }, room=f"group_{group_id}", skip_sid=sid)

    @sio.on("group_call_leave")
    async def handle_group_call_leave(sid, data):
        group_id = data.get("group_id")
        user_id  = sid_to_user.get(sid, "")
        if not group_id:
            return
        await sio.leave_room(sid, f"group_{group_id}")
        await sio.emit("group_call_peer_left", {
            "group_id": group_id,
            "from":     user_id,
        }, room=f"group_{group_id}")

    @sio.on("group_ice")
    async def handle_group_ice(sid, data):
        group_id = data.get("group_id")
        if not group_id:
            return
        await sio.emit("group_ice_candidate", {
            "from":      sid_to_user.get(sid, ""),
            "candidate": data.get("candidate"),
        }, room=f"group_{group_id}", skip_sid=sid)