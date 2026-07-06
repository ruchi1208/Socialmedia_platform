from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from backend.fastapi_app.core.database import get_db
from backend.fastapi_app.models import Conversation
from backend.fastapi_app.schemas.conversation import ConversationCreate
from uuid import uuid4

router = APIRouter(prefix="/conversations", tags=["Conversations"])


@router.post("/")
def create_conversation(payload: ConversationCreate, db: Session = Depends(get_db)):
    conversation = Conversation(
        id=uuid4(),
        is_group=payload.is_group
    )
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return conversation


@router.get("/")
def get_all_conversations(db: Session = Depends(get_db)):
    return db.query(Conversation).all()
