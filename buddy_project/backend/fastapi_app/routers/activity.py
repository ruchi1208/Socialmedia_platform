# navo activity.py router banavo
from fastapi import APIRouter, Request, Depends
from fastapi.responses import HTMLResponse
from backend.fastapi_app.core.auth import get_current_user
from backend.fastapi_app.models.user import User

router = APIRouter(prefix="/activity", tags=["activity"])

@router.get("/liked-posts",  response_class=HTMLResponse)
@router.get("/liked-reels",  response_class=HTMLResponse)
@router.get("/comments",     response_class=HTMLResponse)
@router.get("/search",       response_class=HTMLResponse)
@router.get("/deleted",      response_class=HTMLResponse)
async def activity_page(request: Request, user: User = Depends(get_current_user)):
    # TODO: implement each page
    return HTMLResponse("<h2>Coming soon</h2>")