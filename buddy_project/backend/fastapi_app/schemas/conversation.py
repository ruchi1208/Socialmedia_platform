from pydantic import BaseModel
from uuid import UUID
from typing import List, Optional
from datetime import datetime


# ----------------------------
# Create Conversation
# ----------------------------
class ConversationCreate(BaseModel):
    is_group: bool = False
    name: Optional[str] = None
    member_ids: List[UUID]

# ----------------------------
# Conversation Response (THIS WAS MISSING)
# ----------------------------
class ConversationResponse(BaseModel):
    id: UUID
    is_group: bool
    name: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True

# ----------------------------
# Message Response
# ----------------------------
class MessageResponse(BaseModel):
    id: UUID
    conversation_id: UUID
    sender_id: UUID
    content: str
    message_type: str
    created_at: datetime
    
    # These are likely the ones causing the 400 if they are NULL in DB
    is_deleted: Optional[bool] = False
    media_url: Optional[str] = None
    media_type: Optional[str] = None
    reply_to_id: Optional[UUID] = None
    is_pinned: Optional[bool] = False
    
    class Config:
        from_attributes = True