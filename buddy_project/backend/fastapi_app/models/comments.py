from sqlalchemy import Column, Integer, String, ForeignKey, DateTime, Table
from sqlalchemy.orm import relationship
from datetime import datetime
from backend.fastapi_app.core.database import Base
from sqlalchemy.dialects.postgresql import UUID

# ✅ Comment likes association table
comment_likes = Table(
    "comment_likes",
    Base.metadata,
    Column("user_id", UUID(as_uuid=True), ForeignKey("users.id"), primary_key=True),
    Column("comment_id", Integer, ForeignKey("comments.id"), primary_key=True),
)


class Comment(Base):
    __tablename__ = "comments"

    id         = Column(Integer, primary_key=True, index=True)
    content    = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    user_id    = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    post_id    = Column(Integer, ForeignKey("posts.id"))
    parent_id  = Column(Integer, ForeignKey("comments.id"), nullable=True)  # ✅ replies mate

    user    = relationship("User", back_populates="comments", foreign_keys=[user_id])
    post    = relationship("Post", back_populates="comments")
    replies = relationship("Comment", remote_side=[id])                      # ✅ nested replies
    likes   = relationship("User", secondary=comment_likes, backref="liked_comments")  # ✅ likes
    