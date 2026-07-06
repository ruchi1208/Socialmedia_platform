from pydantic import BaseModel
from uuid import UUID
from typing import Optional


class MessageCreate(BaseModel):
    conversation_id: UUID
    content: Optional[str] = None
    message_type: str = "text"
