# backend/fastapi_app/routers/chat_page.py
from fastapi import APIRouter, Request
from backend.fastapi_app.main import templates

router = APIRouter()

@router.get("/chat")
def chat_page(request: Request):
    return templates.TemplateResponse(
        "chat.html",
        {"request": request}
    )