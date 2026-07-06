from fastapi import APIRouter, Request, Depends
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from backend.fastapi_app.core.auth import get_current_user
from backend.fastapi_app.core.database import get_db
from backend.fastapi_app.models.profile import Profile

router = APIRouter()
templates = Jinja2Templates(directory="frontend/templates")


@router.get("/")
async def root(
    request: Request,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    if not current_user:
        return RedirectResponse("/auth/signin", status_code=303)

    profile = db.query(Profile).filter(
        Profile.user_id == current_user.id
    ).first()

    if not profile:
        return RedirectResponse("/users/create-profile", status_code=303)

    return templates.TemplateResponse(
        "home.html",
        {
            "request": request,
            "user": current_user,
            "profile": profile
        }
    )
