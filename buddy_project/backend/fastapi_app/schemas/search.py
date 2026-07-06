# backend/fastapi_app/schemas/search.py
from __future__ import annotations

from pydantic import BaseModel
from typing import Optional, List
from uuid import UUID


# ── User result ──────────────────────────────
class SearchUserResult(BaseModel):
    id: UUID
    username: str
    full_name: Optional[str] = None
    avatar: Optional[str] = None
    is_private: bool = False
    is_verified: bool = False
    followers_count: int = 0
    is_following: bool = False

    class Config:
        from_attributes = True


# ── Hashtag result ───────────────────────────
class SearchHashtagResult(BaseModel):
    id: UUID
    tag: str
    use_count: int
    is_trending: bool

    class Config:
        from_attributes = True


# ── Combined search response ─────────────────
class SearchResponse(BaseModel):
    users: List[SearchUserResult] = []
    hashtags: List[SearchHashtagResult] = []
    query: str


# ── Explore grid item ─────────────────────────
class ExploreReelItem(BaseModel):
    id: str
    thumbnail_url: Optional[str] = None
    video_url: Optional[str] = None
    likes_count: int = 0
    comments_count: int = 0
    views_count: int = 0
    is_reel: bool
    username: str
    avatar: Optional[str] = None
    post_url: str

    class Config:
        from_attributes = True