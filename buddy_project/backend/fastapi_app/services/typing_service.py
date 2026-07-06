# backend/fastapi_app/services/typing_service.py

def typing_payload(user_id: str, is_typing: bool):
    return {
        "event": "typing",
        "data": {
            "user_id": user_id,
            "is_typing": is_typing
        }
    }
