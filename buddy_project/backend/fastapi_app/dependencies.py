from fastapi import Header, HTTPException
from backend.fastapi_app.core.database import get_db



def get_current_user(authorization: str = Header(...)):
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Invalid token format")

    token = authorization.split(" ")[1]

    try:
        client = get_supabase(user_jwt=token)
        user = client.auth.get_user(token)

        if not user.user:
            raise HTTPException(status_code=401, detail="Unauthorized")

        return {
            "user_id": user.user.id,
            "token": token,
            "client": client
        }

    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")
