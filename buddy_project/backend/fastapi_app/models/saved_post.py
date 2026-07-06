# backend/fastapi_app/models/saved_post.py

from sqlalchemy import Column, Integer, ForeignKey, TIMESTAMP, UniqueConstraint
from sqlalchemy.orm import relationship
from backend.fastapi_app.core.database import Base
from sqlalchemy.dialects.postgresql import UUID

class SavedPost(Base):
    __tablename__ = "saved_posts"
    id = Column(Integer, primary_key=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    post_id = Column(Integer, ForeignKey("posts.id", ondelete="CASCADE"), nullable=False)  # ← Integer, not UUID
    created_at = Column(TIMESTAMP(timezone=True))

    __table_args__ = (
        UniqueConstraint("user_id", "post_id", name="uq_user_saved_post"),
    )

    user = relationship("User", back_populates="saved_posts")
    post = relationship("Post", back_populates="saved_by")