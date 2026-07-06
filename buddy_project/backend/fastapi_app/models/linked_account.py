# backend/fastapi_app/models/linked_account.py

import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Text, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from backend.fastapi_app.core.database import Base

class LinkedAccount(Base):
    __tablename__ = "linked_accounts"

    id           = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id      = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    platform     = Column(String(50), nullable=False)
    platform_uid = Column(String(200), nullable=True)
    access_token = Column(Text, nullable=True)
    connected_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))