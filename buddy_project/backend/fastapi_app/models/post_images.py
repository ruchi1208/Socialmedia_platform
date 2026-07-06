from __future__ import annotations
from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, ForeignKey, DateTime, Text
from sqlalchemy.orm import relationship
from backend.fastapi_app.core.database import Base


class PostImage(Base):
    __tablename__ = "post_images"

    id          = Column(Integer, primary_key=True, index=True)
    post_id     = Column(Integer, ForeignKey("posts.id", ondelete="CASCADE"), nullable=False, index=True)
    image_url   = Column(String(500), nullable=False)
    alt_text    = Column(Text, nullable=True)
    order_index = Column(Integer, default=0, nullable=False)
    created_at  = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    post = relationship("Post", back_populates="images")