from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import RedirectResponse
from starlette.middleware.sessions import SessionMiddleware
from fastapi.middleware.cors import CORSMiddleware
from fastapi.templating import Jinja2Templates
from pathlib import Path
import socketio
import os

from backend.fastapi_app.routers import admin
from backend.fastapi_app.core.database import Base, engine

# ── Models ────────────────────────────────────────────────
from backend.fastapi_app.models.user import User
from backend.fastapi_app.models.profile import Profile
from backend.fastapi_app.models.posts import Post
from backend.fastapi_app.models.comments import Comment
from backend.fastapi_app.models.conversations import Conversation
from backend.fastapi_app.models.messages import Message
from backend.fastapi_app.models.notification import Notification
from backend.fastapi_app.models.message_deletion import MessageDeletion
from backend.fastapi_app.models.stories import Story, StoryView, StoryReaction
from backend.fastapi_app.models.core import Reel, ReelClip
from backend.fastapi_app.models.media import AudioTrack, ReelAudio, ArEffect, ReelOverlay, MediaProcessingJob
from backend.fastapi_app.models.social import Reaction, ReelComment, ReelCommentLike, Save, SaveCollection, CloseFriend
from backend.fastapi_app.models.discovery import Hashtag, ReelHashtag, Mention
from backend.fastapi_app.models.creator import Product, ReelProductTag, AffiliateLink, BrandedContent, CreatorEarning
from backend.fastapi_app.models.analytics_safety import ReelView, ReelAnalyticsDaily, UserBlock, Report, SavedAudio

# ── Routers ───────────────────────────────────────────────
from backend.fastapi_app.routers.home import home_router
from backend.fastapi_app.routers.auth import router as auth_router
from backend.fastapi_app.routers.users import router as users_router
from backend.fastapi_app.routers.posts import router as posts_router, api_router, router
from backend.fastapi_app.routers.comment import router as comments_router
from backend.fastapi_app.routers.profile import router as profile_router
from backend.fastapi_app.routers.follow import router as follow_router
from backend.fastapi_app.routers.notifications import router as notifications_router
from backend.fastapi_app.routers import create_profile, conversations, groups, media, reactions
from backend.fastapi_app.routers import chat_page
from backend.fastapi_app.routers.chat_socketio import router as chat_router, sio, _sid_to_user  # ✅ _sid_to_user import
from backend.fastapi_app.routers.stories import router as stories_router
from backend.fastapi_app.routers import search
from backend.fastapi_app.routers.settings import router as settings_router
from backend.fastapi_app.core.templating import templates
from backend.fastapi_app.routers import activity
from backend.fastapi_app.routers.groups import router as groups_router, register_group_call_events
from backend.fastapi_app.routers.reels_router import router as reels_router, page_router as reels_page_router

# ── App ───────────────────────────────────────────────────
fastapi_app = FastAPI(title="Buddy Social API")

Base.metadata.create_all(bind=engine)

# ── Paths ─────────────────────────────────────────────────
BASE_DIR      = Path(__file__).resolve().parent.parent.parent
MEDIA_DIR     = BASE_DIR / "media"
STATIC_DIR    = BASE_DIR / "frontend" / "static"
TEMPLATES_DIR = BASE_DIR / "frontend" / "templates"

os.makedirs(MEDIA_DIR, exist_ok=True)
os.makedirs(MEDIA_DIR / "reels", exist_ok=True)

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

# ── Middleware ────────────────────────────────────────────
fastapi_app.add_middleware(SessionMiddleware, secret_key="super-secret-key")
fastapi_app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routers ───────────────────────────────────────────────
fastapi_app.include_router(home_router)
fastapi_app.include_router(auth_router)
fastapi_app.include_router(users_router)
fastapi_app.include_router(comments_router, prefix="/api/comments")
fastapi_app.include_router(posts_router)
fastapi_app.include_router(profile_router)
fastapi_app.include_router(follow_router)
fastapi_app.include_router(notifications_router)
fastapi_app.include_router(conversations.router)
fastapi_app.include_router(groups.router)
fastapi_app.include_router(groups_router)          # ✅ fastapi_app, not app
fastapi_app.include_router(media.router)
fastapi_app.include_router(reactions.router)
fastapi_app.include_router(create_profile.router, prefix="/users")
fastapi_app.include_router(chat_page.router)
fastapi_app.include_router(chat_router)
fastapi_app.include_router(stories_router)
fastapi_app.include_router(search.router)
fastapi_app.include_router(settings_router)
fastapi_app.include_router(admin.router)
fastapi_app.include_router(activity.router)
fastapi_app.include_router(router)
fastapi_app.include_router(api_router)
fastapi_app.include_router(reels_page_router)
fastapi_app.include_router(reels_router)

# ✅ Register group call Socket.IO events
register_group_call_events(sio, _sid_to_user)

# ── Static/Media (AFTER routers) ─────────────────────────
fastapi_app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
fastapi_app.mount("/media",  StaticFiles(directory=str(MEDIA_DIR)),  name="media")

# ── Root ─────────────────────────────────────────────────
@fastapi_app.get("/")
def root():
    return RedirectResponse("/auth/signin")

# ── Socket.IO ASGI Entrypoint ─────────────────────────────
app = socketio.ASGIApp(
    socketio_server=sio,
    other_asgi_app=fastapi_app,
    socketio_path="socket.io",
)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)