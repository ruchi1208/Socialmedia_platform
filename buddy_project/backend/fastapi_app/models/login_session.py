import uuid
from sqlalchemy import Column, String, Boolean, DateTime, Text, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from backend.fastapi_app.core.database import Base

class LoginSession(Base):
    __tablename__ = "login_sessions"

    id          = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id     = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    ip_address  = Column(String)
    user_agent  = Column(Text)
    device_type = Column(String)
    location    = Column(String)
    logged_in_at = Column(DateTime(timezone=True), server_default=func.now())
    is_active   = Column(Boolean, default=True)

    user = relationship("User", back_populates="login_sessions")