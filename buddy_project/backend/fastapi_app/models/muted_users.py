import uuid
from sqlalchemy import Column, Boolean, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from backend.fastapi_app.core.database import Base

class MutedUser(Base):
    __tablename__ = "muted_users"

    id           = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    muter_id     = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    muted_id     = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    mute_posts   = Column(Boolean, default=True)
    mute_stories = Column(Boolean, default=True)
    created_at   = Column(DateTime(timezone=True), server_default=func.now())

    muter = relationship("User", foreign_keys=[muter_id], back_populates="muted_users")
    muted = relationship("User", foreign_keys=[muted_id], back_populates="muted_by_users")