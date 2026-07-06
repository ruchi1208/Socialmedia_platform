# backend/fastapi_app/services/message_service.py

from sqlalchemy.orm import Session
from buddy_project.backend.fastapi_app.models.messages import Message
from datetime import datetime

def create_message(db: Session, conversation_id, sender_id, content):
    new_message = Message(
        conversation_id=conversation_id,
        sender_id=sender_id,
        content=content,
        created_at=datetime.utcnow()
    )

    db.add(new_message)
    db.commit()
    db.refresh(new_message)

    return new_message
