# backend/fastapi_app/services/all_services.py

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, update, delete
from datetime import datetime, timedelta
from fastapi import HTTPException
import uuid

from backend.fastapi_app.models.follow import Follow
from backend.fastapi_app.models.user import User

# FIX: cf_models.py mathi directly import karo — commented out hata te fix
from backend.fastapi_app.models.cf_models import (
    Notification,
    PrivacySettings,
    MoodStatus,
    Chat,
    ChatMember,
    ChatMessage,
)

MOOD_EMOJI = {
    "happy":    "😄",
    "sad":      "😢",
    "excited":  "🤩",
    "tired":    "😴",
    "anxious":  "😰",
    "grateful": "🙏",
    "bored":    "😑",
    "in_love":  "🥰",
    "focused":  "🎯",
    "chaotic":  "🌀",
}


# ── Notification Service ──────────────────────────────────────────────────────

class NotificationService:

    @staticmethod
    async def create_notification(
        db:           AsyncSession,
        to_user_id:   uuid.UUID,
        from_user_id: uuid.UUID,
        notif_type:   str,
        message:      str,
    ):
        is_cf = await db.scalar(
            select(Follow.is_close_friend).where(
                and_(
                    Follow.follower_id  == to_user_id,
                    Follow.following_id == from_user_id,
                )
            )
        )
        # FIX: notif_type field use karo ("type" nahi — Python built-in sathe clash)
        notif = Notification(
            to_user_id   = to_user_id,
            from_user_id = from_user_id,
            notif_type   = notif_type,
            message      = message,
            is_priority  = bool(is_cf),
        )
        db.add(notif)
        await db.commit()
        return notif

    @staticmethod
    async def get_notifications(
        db:            AsyncSession,
        user_id:       uuid.UUID,
        priority_only: bool = False,
        limit:         int  = 30,
    ) -> list:
        stmt = select(Notification).where(Notification.to_user_id == user_id)
        if priority_only:
            stmt = stmt.where(Notification.is_priority == True)
        stmt = stmt.order_by(
            Notification.is_priority.desc(),
            Notification.created_at.desc(),
        ).limit(limit)
        return (await db.execute(stmt)).scalars().all()

    @staticmethod
    async def mark_all_read(db: AsyncSession, user_id: uuid.UUID):
        await db.execute(
            update(Notification)
            .where(
                and_(
                    Notification.to_user_id == user_id,
                    Notification.is_read    == False,
                )
            )
            .values(is_read=True)
        )
        await db.commit()


# ── Privacy Service ───────────────────────────────────────────────────────────

class PrivacyService:

    @staticmethod
    async def get_settings(db: AsyncSession, user_id: uuid.UUID):
        # FIX: variable name "settings" Python built-in module sathe clash kartu — "ps" use karyu
        ps = await db.scalar(
            select(PrivacySettings).where(PrivacySettings.user_id == user_id)
        )
        if not ps:
            ps = PrivacySettings(user_id=user_id)
            db.add(ps)
            await db.commit()
            await db.refresh(ps)
        return ps

    @staticmethod
    async def update_settings(db: AsyncSession, user_id: uuid.UUID, updates: dict):
        ps = await PrivacyService.get_settings(db, user_id)
        for key, val in updates.items():
            if val is not None and hasattr(ps, key):
                setattr(ps, key, val)
        await db.commit()
        await db.refresh(ps)
        return ps


# ── Mood Service ──────────────────────────────────────────────────────────────

class MoodService:

    @staticmethod
    async def set_mood(
        db:               AsyncSession,
        user_id:          uuid.UUID,
        mood:             str,
        note:             str | None,
        expires_in_hours: int,
    ):
        await db.execute(delete(MoodStatus).where(MoodStatus.user_id == user_id))
        obj = MoodStatus(
            user_id    = user_id,
            mood       = mood,
            note       = note,
            expires_at = datetime.utcnow() + timedelta(hours=expires_in_hours),
        )
        db.add(obj)
        await db.commit()
        await db.refresh(obj)
        return obj

    @staticmethod
    async def get_close_friends_moods(db: AsyncSession, viewer_id: uuid.UUID) -> list:
        cf_ids = (
            await db.execute(
                select(Follow.following_id).where(
                    and_(
                        Follow.follower_id     == viewer_id,
                        Follow.is_close_friend == True,
                    )
                )
            )
        ).scalars().all()

        if not cf_ids:
            return []

        rows = (
            await db.execute(
                select(MoodStatus, User)
                .join(User, User.id == MoodStatus.user_id)
                .where(
                    and_(
                        MoodStatus.user_id.in_(cf_ids),
                        MoodStatus.expires_at > datetime.utcnow(),
                    )
                )
                .order_by(MoodStatus.set_at.desc())
            )
        ).all()

        return [
            {
                "user_id":         user.id,
                "username":        user.username,
                "profile_pic_url": getattr(user, "profile_picture", None),
                "mood":            mood_row.mood,
                "note":            mood_row.note,
                "emoji":           MOOD_EMOJI.get(mood_row.mood, "✨"),
                "set_at":          mood_row.set_at,
                "expires_at":      mood_row.expires_at,
            }
            for mood_row, user in rows
        ]

    @staticmethod
    async def clear_mood(db: AsyncSession, user_id: uuid.UUID):
        await db.execute(delete(MoodStatus).where(MoodStatus.user_id == user_id))
        await db.commit()
        return {"success": True}


# ── Chat Service ──────────────────────────────────────────────────────────────

class ChatService:

    @staticmethod
    async def create_exclusive_chat(
        db:         AsyncSession,
        creator_id: uuid.UUID,
        name:       str,
        member_ids: list[uuid.UUID],
    ):
        cf_ids = set(
            (
                await db.execute(
                    select(Follow.following_id).where(
                        and_(
                            Follow.follower_id      == creator_id,
                            Follow.following_id.in_(member_ids),
                            Follow.is_close_friend  == True,
                        )
                    )
                )
            ).scalars().all()
        )
        non_cf = set(member_ids) - cf_ids
        if non_cf:
            raise HTTPException(
                400,
                f"Users {[str(u) for u in non_cf]} are not your close friends."
            )

        chat = Chat(name=name, creator_id=creator_id, is_close_friends_only=True)
        db.add(chat)
        await db.flush()

        all_members = set(list(member_ids) + [creator_id])
        for uid in all_members:
            db.add(ChatMember(chat_id=chat.id, user_id=uid))

        await db.commit()
        await db.refresh(chat)
        return chat

    @staticmethod
    async def send_message(
        db:                  AsyncSession,
        chat_id:             int,
        sender_id:           uuid.UUID,
        content:             str,
        reply_to_message_id: int | None = None,
    ):
        is_member = await db.scalar(
            select(ChatMember).where(
                and_(
                    ChatMember.chat_id == chat_id,
                    ChatMember.user_id == sender_id,
                )
            )
        )
        if not is_member:
            raise HTTPException(403, "You are not a member of this chat.")

        msg = ChatMessage(
            chat_id   = chat_id,
            sender_id = sender_id,
            content   = content,
            reply_to  = reply_to_message_id,
        )
        db.add(msg)
        await db.commit()
        await db.refresh(msg)
        return msg