from pydantic import BaseModel
from typing import Optional


class CommentCreate(BaseModel):
    content: str
    parent_id: Optional[int] = None


class CommentResponse(BaseModel):
    id: int
    content: str
    created_at: Optional[str]
    post_id: int
    user_id: str
    parent_id: Optional[int] = None
    likes_count: int = 0
    my_liked: bool = False
    user: Optional[dict] = None

    class Config:
        from_attributes = True