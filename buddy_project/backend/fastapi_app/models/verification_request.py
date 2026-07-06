# backend/fastapi_app/models/verification_request.py

import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Text, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from backend.fastapi_app.core.database import Base


class VerificationRequest(Base):
    __tablename__ = "verification_requests"

    id           = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id      = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    full_name    = Column(String(100), nullable=False)
    category     = Column(String(100), nullable=False)
    reason       = Column(Text, nullable=False)
    links        = Column(Text, nullable=True)
    status       = Column(String(20), nullable=False, default="pending")  # pending / approved / rejected
    admin_note   = Column(Text, nullable=True)
    submitted_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    reviewed_at  = Column(DateTime(timezone=True), nullable=True)


