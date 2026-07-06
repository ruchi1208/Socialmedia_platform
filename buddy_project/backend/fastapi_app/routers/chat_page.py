from fastapi import APIRouter, Request, Depends
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from backend.fastapi_app.core.database import get_db
from backend.fastapi_app.models.user import User          

router = APIRouter()
templates = Jinja2Templates(directory="frontend/templates")


@router.get("/chat", response_class=HTMLResponse)
def chat_page(request: Request, db: Session = Depends(get_db)):
    # Session માંથી user_id લો
    user_id = request.session.get("user_id")

    # Login નથી? redirect
    if not user_id:
        return RedirectResponse(url="/login", status_code=302)

    # DB માંથી user fetch કરો (base.html ને user object જોઈએ)
    from uuid import UUID
    try:
        user = db.query(User).filter(User.id == UUID(str(user_id))).first()
    except Exception:
        user = db.query(User).filter(User.id == user_id).first()

    if not user:
        return RedirectResponse(url="/login", status_code=302)

    return templates.TemplateResponse(
        "chat.html",
        {
            "request": request,
            "user": user,          # ✅ base.html + chat.html ને user જોઈએ
            "suggestions": [],     # right panel suggestions (optional)
            "unread_count": 0,     # notification badge (optional)
        }
    )