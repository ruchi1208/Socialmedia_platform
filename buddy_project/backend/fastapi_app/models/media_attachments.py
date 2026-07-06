import uuid
from sqlalchemy import Column, String, Text, ForeignKey, DateTime, BigInteger, Integer
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from backend.fastapi_app.core.database import Base


class MediaAttachment(Base):
    __tablename__ = "media_attachments"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    message_id = Column(
        UUID(as_uuid=True),
        ForeignKey("messages.id", ondelete="CASCADE"),
        nullable=False,
        index=True  # 🔥 important for performance
    )

    file_url = Column(Text, nullable=False)
    file_name = Column(String(255))
    file_size = Column(BigInteger)
    file_type = Column(String(100))
    thumbnail_url = Column(Text)
    width = Column(Integer)
    height = Column(Integer)
    duration_seconds = Column(Integer)

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # 🔥 Relationship back to Message
    message = relationship(
        "Message",
        back_populates="media_attachments"
    )