from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import func
from uuid import UUID, uuid4
from backend.fastapi_app.core.database import get_db
from backend.fastapi_app.models import MessageReaction

router = APIRouter(prefix="/api/reactions", tags=["Reactions"])


class ReactionToggle(BaseModel):
    message_id: UUID
    user_id: UUID
    reaction_type: str


@router.post("/toggle")
def toggle_reaction(payload: ReactionToggle, db: Session = Depends(get_db)):

    existing = db.query(MessageReaction).filter(
        MessageReaction.message_id == payload.message_id,
        MessageReaction.user_id == payload.user_id
    ).first()

    # 🔁 REMOVE reaction if same
    if existing and existing.reaction_type == payload.reaction_type:
        db.delete(existing)
        db.commit()
        return {"status": "removed"}

    # 🔄 UPDATE reaction if different
    if existing:
        existing.reaction_type = payload.reaction_type
        db.commit()
        db.refresh(existing)
        return {"status": "updated"}

    # ➕ ADD new reaction
    new_reaction = MessageReaction(
        id=uuid4(),
        message_id=payload.message_id,
        user_id=payload.user_id,
        reaction_type=payload.reaction_type
    )

    db.add(new_reaction)
    db.commit()

    return {"status": "added"}


# 🔥 Get reaction counts for message
@router.get("/{message_id}")
def get_reactions(message_id: UUID, db: Session = Depends(get_db)):

    reactions = db.query(
        MessageReaction.reaction_type,
        func.count(MessageReaction.id)
    ).filter(
        MessageReaction.message_id == message_id
    ).group_by(
        MessageReaction.reaction_type
    ).all()

    return [
        {"reaction_type": r[0], "count": r[1]}
        for r in reactions
    ]