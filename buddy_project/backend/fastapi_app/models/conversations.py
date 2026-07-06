import uuid
from sqlalchemy import (
    Column,
    String,
    Text,
    Boolean,
    ForeignKey,
    DateTime,
    BigInteger,
    Integer,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from backend.fastapi_app.core.database import Base


class Conversation(Base):
    __tablename__ = "conversations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    type = Column(String(10), nullable=False)

    name = Column(String(100))
    description = Column(Text)
    avatar_url = Column(Text)

    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id"))

    last_message_preview = Column(Text)
    last_message_at = Column(DateTime(timezone=True))

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationship to members
    members = relationship(
        "ConversationMember",
        back_populates="conversation",
    )

    # Relationship to messages
    messages = relationship("Message", back_populates="conversation")
