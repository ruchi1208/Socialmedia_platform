# backend/fastapi_app/services/close_friend_service.py

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update, and_, func
from fastapi import HTTPException
import uuid

from backend.fastapi_app.models.follow import Follow
from backend.fastapi_app.models.user import User
from backend.fastapi_app.models.cf_models import PrivacySettings, Notification

DEFAULT_MAX_CLOSE_FRIENDS = 50


class CloseFriendService:

    # ── 1. My close friends list ──────────────────────────────────────────────
    @staticmethod
    async def get_close_friends(db: AsyncSession, current_user_id: uuid.UUID) -> list:
        stmt = (
            select(Follow, User)
            .join(User, User.id == Follow.following_id)
            .where(
                and_(
                    Follow.follower_id     == current_user_id,
                    Follow.is_close_friend == True,
                )
            )
        )
        rows = (await db.execute(stmt)).all()
        return [
            {
                "id":              user.id,           # UUID object — schema serialize karase
                "username":        user.username,
                "full_name":       getattr(user, "full_name", user.username),
                "profile_pic_url": getattr(user, "profile_picture", None),
                "is_close_friend": True,
            }
            for follow, user in rows
        ]

    # ── 2. Add to close friends ───────────────────────────────────────────────
    @staticmethod
    async def add_close_friend(
        db: AsyncSession,
        current_user_id: uuid.UUID,
        target_user_id:  uuid.UUID,
    ) -> dict:
        if current_user_id == target_user_id:
            raise HTTPException(400, "You cannot add yourself as a close friend.")

        follow = await db.scalar(
            select(Follow).where(
                and_(
                    Follow.follower_id  == current_user_id,
                    Follow.following_id == target_user_id,
                )
            )
        )
        if not follow:
            raise HTTPException(400, "Follow the user first before adding as close friend.")
        if follow.is_close_friend:
            raise HTTPException(409, "Already a close friend.")

        # FIX: per-user limit — PrivacySettings mathi lao, fallback DEFAULT
        privacy = await db.scalar(
            select(PrivacySettings).where(PrivacySettings.user_id == current_user_id)
        )
        limit = privacy.max_close_friends_limit if privacy else DEFAULT_MAX_CLOSE_FRIENDS

        count = await db.scalar(
            select(func.count()).where(
                and_(
                    Follow.follower_id     == current_user_id,
                    Follow.is_close_friend == True,
                )
            )
        )
        if count >= limit:
            raise HTTPException(
                400,
                f"Close friends limit ({limit}) reached. Remove someone first."
            )

        follow.is_close_friend = True
        await db.commit()

        await CloseFriendService._notify_added(db, target_user_id, current_user_id)

        target = await db.get(User, target_user_id)
        name   = target.username if target else "User"
        return {"success": True, "message": f"⭐ {name} added to close friends!"}

    # ── 3. Remove from close friends ─────────────────────────────────────────
    @staticmethod
    async def remove_close_friend(
        db: AsyncSession,
        current_user_id: uuid.UUID,
        target_user_id:  uuid.UUID,
    ) -> dict:
        follow = await db.scalar(
            select(Follow).where(
                and_(
                    Follow.follower_id     == current_user_id,
                    Follow.following_id    == target_user_id,
                    Follow.is_close_friend == True,
                )
            )
        )
        if not follow:
            raise HTTPException(404, "User is not in your close friends.")

        follow.is_close_friend = False
        await db.commit()

        target = await db.get(User, target_user_id)
        name   = target.username if target else "User"
        return {"success": True, "message": f"{name} removed from close friends."}

    # ── 4. Check if user is my close friend ──────────────────────────────────
    @staticmethod
    async def is_close_friend(
        db: AsyncSession,
        current_user_id: uuid.UUID,
        target_user_id:  uuid.UUID,
    ) -> bool:
        result = await db.scalar(
            select(Follow.is_close_friend).where(
                and_(
                    Follow.follower_id  == current_user_id,
                    Follow.following_id == target_user_id,
                )
            )
        )
        return bool(result)

    # ── 5. Sync full list (frontend "Done" button mate) ───────────────────────
    @staticmethod
    async def sync_close_friends(
        db: AsyncSession,
        current_user_id: uuid.UUID,
        new_ids:         list[uuid.UUID],
    ) -> dict:
        # FIX: sync ma pan limit check karo
        privacy = await db.scalar(
            select(PrivacySettings).where(PrivacySettings.user_id == current_user_id)
        )
        limit = privacy.max_close_friends_limit if privacy else DEFAULT_MAX_CLOSE_FRIENDS
        if len(new_ids) > limit:
            raise HTTPException(
                400,
                f"Cannot set more than {limit} close friends at once."
            )

        current_cf = set(
            row[0]
            for row in (
                await db.execute(
                    select(Follow.following_id).where(
                        and_(
                            Follow.follower_id     == current_user_id,
                            Follow.is_close_friend == True,
                        )
                    )
                )
            ).all()
        )
        new_set   = set(new_ids)
        to_add    = new_set - current_cf
        to_remove = current_cf - new_set

        if to_add:
            await db.execute(
                update(Follow)
                .where(
                    and_(
                        Follow.follower_id      == current_user_id,
                        Follow.following_id.in_(to_add),
                    )
                )
                .values(is_close_friend=True)
            )
        if to_remove:
            await db.execute(
                update(Follow)
                .where(
                    and_(
                        Follow.follower_id      == current_user_id,
                        Follow.following_id.in_(to_remove),
                    )
                )
                .values(is_close_friend=False)
            )
        await db.commit()
        return {"added": len(to_add), "removed": len(to_remove)}

    # ── 6. Following list with CF status (UI mate) ────────────────────────────
    @staticmethod
    async def get_following_with_cf_status(
        db: AsyncSession, current_user_id: uuid.UUID
    ) -> list:
        stmt = (
            select(Follow, User)
            .join(User, User.id == Follow.following_id)
            .where(Follow.follower_id == current_user_id)
        )
        rows = (await db.execute(stmt)).all()
        return [
            {
                "id":              user.id,
                "username":        user.username,
                "full_name":       getattr(user, "full_name", user.username),
                "profile_pic_url": getattr(user, "profile_picture", None),
                "is_close_friend": follow.is_close_friend,
            }
            for follow, user in rows
        ]

    # ── Internal: notification helper ─────────────────────────────────────────
    @staticmethod
    async def _notify_added(
        db: AsyncSession, to_user_id: uuid.UUID, from_user_id: uuid.UUID
    ):
        """
        FIX: PrivacySettings check kari, notify_me_when_added True hoy to j notification banao.
        """
        privacy = await db.scalar(
            select(PrivacySettings).where(PrivacySettings.user_id == to_user_id)
        )
        if not privacy or not privacy.notify_me_when_added:
            return

        from_user = await db.get(User, from_user_id)
        username  = from_user.username if from_user else "Someone"

        notif = Notification(
            to_user_id   = to_user_id,
            from_user_id = from_user_id,
            notif_type   = "close_friend_added",
            message      = f"{username} added you as a close friend ⭐",
            is_priority  = True,
        )
        db.add(notif)
        await db.commit()