# backend/fastapi_app/tasks/story_cleanup.py
"""
Background task / APScheduler job to auto-remove expired stories.
Add to your FastAPI startup with APScheduler or a simple asyncio loop.
"""

import os
import datetime
import asyncio
import logging

from sqlalchemy.orm import Session
from backend.fastapi_app.core.database import SessionLocal
from backend.fastapi_app.models.stories import Story

logger = logging.getLogger(__name__)


def cleanup_expired_stories_sync():
    """
    Synchronous cleanup — call from APScheduler or background thread.
    Removes expired stories (that are not highlights or archived) every 5 minutes.
    """
    db: Session = SessionLocal()
    try:
        now = datetime.datetime.utcnow()
        expired = (
            db.query(Story)
            .filter(
                Story.expires_at <= now,
                Story.is_highlight == False,
                Story.is_archived == False,
            )
            .all()
        )

        count = 0
        for story in expired:
            # Remove media file
            filepath = story.media_url.replace("/static/", "frontend/static/", 1)
            if os.path.exists(filepath):
                try:
                    os.remove(filepath)
                except Exception as e:
                    logger.warning(f"Could not delete file {filepath}: {e}")

            db.delete(story)
            count += 1

        if count > 0:
            db.commit()
            logger.info(f"Cleaned up {count} expired stories")

    except Exception as e:
        logger.error(f"Story cleanup error: {e}")
        db.rollback()
    finally:
        db.close()


async def cleanup_expired_stories_async():
    """Async wrapper for use in asyncio context."""
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, cleanup_expired_stories_sync)


# ── APScheduler integration ────────────────────────────────────────────────
# In your main.py or app startup:
#
# from apscheduler.schedulers.asyncio import AsyncIOScheduler
# from backend.fastapi_app.tasks.story_cleanup import cleanup_expired_stories_async
#
# scheduler = AsyncIOScheduler()
#
# @app.on_event("startup")
# async def start_scheduler():
#     scheduler.add_job(cleanup_expired_stories_async, 'interval', minutes=5)
#     scheduler.start()
#
# @app.on_event("shutdown")
# async def stop_scheduler():
#     scheduler.shutdown()
#
# ─────────────────────────────────────────────────────────────────────────────

# ── Simple asyncio periodic task (alternative) ────────────────────────────
async def periodic_story_cleanup(interval_seconds: int = 300):
    """Run cleanup every `interval_seconds` seconds indefinitely."""
    while True:
        await cleanup_expired_stories_async()
        await asyncio.sleep(interval_seconds)