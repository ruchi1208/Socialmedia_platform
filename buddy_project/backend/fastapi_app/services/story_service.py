# app/services/story_service.py
"""
Story Service — Close Friends Visibility Filter
────────────────────────────────────────────────
Assumes your existing Story/Post model has:

    class Story(Base):
        __tablename__ = "stories"
        id          = Column(Integer, primary_key=True)
        owner_id    = Column(Integer, ForeignKey("users.id"))
        media_url   = Column(String)
        caption     = Column(String, nullable=True)
        audience    = Column(Enum("public","followers","close_friends"), default="followers")
        created_at  = Column(DateTime, default=datetime.utcnow)
        expires_at  = Column(DateTime, nullable=True)

Adjust imports and column names to match your project.
"""

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, or_
from datetime import datetime, timedelta
from fastapi import HTTPException

# from app.models import Story, Follow, User  # ← your models


class StoryService:

    # ── 1. Create story with audience control ─────────────────────────────────
    @staticmethod
    async def create_story(
        db: AsyncSession,
        owner_id: int,
        media_url: str,
        caption: str | None,
        audience: str,               # "public" | "followers" | "close_friends"
        exclude_user_ids: list[int], # 🆕 better than Instagram: exclude specific users
        expires_in_hours: int = 24,
    ) -> dict:
        story = Story(
            owner_id=owner_id,
            media_url=media_url,
            caption=caption,
            audience=audience,
            created_at=datetime.utcnow(),
            expires_at=datetime.utcnow() + timedelta(hours=expires_in_hours),
        )
        db.add(story)
        await db.flush()   # get story.id before commit

        # Store excluded users (needs a StoryExclusion join table in your models)
        # for uid in exclude_user_ids:
        #     db.add(StoryExclusion(story_id=story.id, user_id=uid))

        await db.commit()
        await db.refresh(story)
        return story

    # ── 2. Get stories visible to current user ────────────────────────────────
    @staticmethod
    async def get_visible_stories(
        db: AsyncSession,
        viewer_id: int,
        owner_id: int,
    ) -> list:
        """
        Core visibility logic — returns stories that viewer can see.

        Rules:
          audience = "public"        → everyone can see
          audience = "followers"     → only followers can see
          audience = "close_friends" → only close friends can see
          + excluded users cannot see regardless of audience
        """

        # Step 1: Is viewer following owner?
        follow_row = await db.scalar(
            select(Follow).where(
                and_(
                    Follow.follower_id == viewer_id,
                    Follow.following_id == owner_id,
                )
            )
        )
        is_following = follow_row is not None
        is_close_friend = follow_row.is_close_friend if follow_row else False

        # Step 2: Audience filter
        audience_conditions = [Story.audience == "public"]

        if is_following:
            audience_conditions.append(Story.audience == "followers")

        if is_close_friend:
            audience_conditions.append(Story.audience == "close_friends")

        # Step 3: Not expired
        now = datetime.utcnow()
        stmt = (
            select(Story)
            .where(
                and_(
                    Story.owner_id == owner_id,
                    or_(*audience_conditions),
                    or_(Story.expires_at == None, Story.expires_at > now),
                )
            )
            .order_by(Story.created_at.desc())
        )

        result = await db.execute(stmt)
        stories = result.scalars().all()

        # Step 4: Filter out excluded users (if StoryExclusion table exists)
        # excluded_story_ids = {
        #     row[0] for row in (await db.execute(
        #         select(StoryExclusion.story_id).where(StoryExclusion.user_id == viewer_id)
        #     )).all()
        # }
        # stories = [s for s in stories if s.id not in excluded_story_ids]

        return stories

    # ── 3. Get feed: stories from all followed users (with CF priority) ────────
    @staticmethod
    async def get_story_feed(db: AsyncSession, viewer_id: int) -> dict:
        """
        🆕 Better than Instagram:
        Returns two buckets — close friends stories first, then others.
        Frontend can render CF stories with a distinct gold ring.
        """

        # All follows
        follows = (
            await db.execute(
                select(Follow).where(Follow.follower_id == viewer_id)
            )
        ).scalars().all()

        close_friend_ids = {f.following_id for f in follows if f.is_close_friend}
        all_following_ids = {f.following_id for f in follows}

        now = datetime.utcnow()

        # Stories from close friends (CF audience + followers audience)
        cf_stories_stmt = (
            select(Story)
            .where(
                and_(
                    Story.owner_id.in_(close_friend_ids),
                    Story.audience.in_(["public", "followers", "close_friends"]),
                    or_(Story.expires_at == None, Story.expires_at > now),
                )
            )
            .order_by(Story.created_at.desc())
        )

        # Stories from non-CF follows (only public + followers audience)
        other_stories_stmt = (
            select(Story)
            .where(
                and_(
                    Story.owner_id.in_(all_following_ids - close_friend_ids),
                    Story.audience.in_(["public", "followers"]),
                    or_(Story.expires_at == None, Story.expires_at > now),
                )
            )
            .order_by(Story.created_at.desc())
        )

        cf_stories = (await db.execute(cf_stories_stmt)).scalars().all()
        other_stories = (await db.execute(other_stories_stmt)).scalars().all()

        return {
            "close_friends_stories": cf_stories,    # shown first with ⭐ ring
            "other_stories": other_stories,
        }

    # ── 4. Record story view ──────────────────────────────────────────────────
    @staticmethod
    async def record_view(db: AsyncSession, story_id: int, viewer_id: int):
        """Add viewer_id to story's view list (needs StoryView model)."""
        # story_view = StoryView(story_id=story_id, viewer_id=viewer_id, viewed_at=datetime.utcnow())
        # db.add(story_view)
        # await db.commit()
        pass