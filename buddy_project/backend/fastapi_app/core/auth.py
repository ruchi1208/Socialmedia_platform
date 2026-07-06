# backend/fastapi_app/core/auth.py
from fastapi import Depends, Request
from sqlalchemy.orm import Session
from backend.fastapi_app.models.user import User
from backend.fastapi_app.core.database import get_db

def get_current_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    """
    Dummy auth dependency for logged-in user.
    You can replace with session or JWT-based authentication later.
    """
    user_id = request.session.get("user_id")  # assumes session stores 'user_id'
    if user_id:
        user = db.query(User).filter(User.id == user_id).first()
        return user
    return None
