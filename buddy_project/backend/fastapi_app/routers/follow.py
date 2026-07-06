from fastapi import APIRouter, Depends, Request, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from backend.fastapi_app.core.database import get_db
from backend.fastapi_app.models.user import User
from backend.fastapi_app.models.follow import Follow
from uuid import UUID

router = APIRouter(prefix="/api", tags=["Follow API"])
templates = Jinja2Templates(directory="frontend/templates")


# ─────────────────────────────────────────────
#  PAGE ROUTE  →  /profile/{username}/connections
#  Yahi tumhare template ko render karega
# ─────────────────────────────────────────────
@router.get("/profile/{username}/connections", response_class=HTMLResponse)
def connections_page(username: str, request: Request, db: Session = Depends(get_db)):

    # 1. Session check — login zaroori hai
    user_id_str = request.session.get("user_id")
    if not user_id_str:
        raise HTTPException(status_code=401, detail="Not signed in")

    current_user_id = UUID(user_id_str)

    # 2. Logged-in user fetch karo
    current_user = db.query(User).filter(User.id == current_user_id).first()
    if not current_user:
        raise HTTPException(status_code=401, detail="User not found")

    # 3. Jiska profile dekhna hai usse fetch karo
    profile_user = db.query(User).filter(User.username == username).first()
    if not profile_user:
        raise HTTPException(status_code=404, detail="User not found")

    # 4. Follower count
    followers_count = (
        db.query(Follow)
        .filter(Follow.following_id == profile_user.id)
        .count()
    )

    # 5. Following count
    following_count = (
        db.query(Follow)
        .filter(Follow.follower_id == profile_user.id)
        .count()
    )

    return templates.TemplateResponse("followers_following.html", {
        "request":         request,
        "user":            current_user,      # logged-in user
        "profile_user":    profile_user,      # jiska page hai
        "profile":         getattr(profile_user, "profile", None),  # profile relation
        "followers_count": followers_count,
        "following_count": following_count,
    })


# ─────────────────────────────────────────────
#  API: Followers list  →  GET /api/followers?user_id=...
# ─────────────────────────────────────────────
@router.get("/followers")
def get_followers(user_id: str, db: Session = Depends(get_db)):

    followers = (
        db.query(User)
        .join(Follow, Follow.follower_id == User.id)
        .filter(Follow.following_id == UUID(user_id))
        .all()
    )

    return [
        {
            "id":       str(u.id),
            "username": u.username,
            "name": getattr(u, "name", None) or getattr(u, "full_name", None) or "",
            "avatar": getattr(getattr(u, "profile", None), "avatar", None),
        }
        for u in followers
    ]


# ─────────────────────────────────────────────
#  API: Following list  →  GET /api/following
#  (session se current user ka following)
# ─────────────────────────────────────────────
@router.get("/following")
def get_following(request: Request, db: Session = Depends(get_db)):

    user_id_str = request.session.get("user_id")
    if not user_id_str:
        raise HTTPException(status_code=401, detail="Not signed in")

    current_user_id = UUID(user_id_str)

    following = (
        db.query(User)
        .join(Follow, Follow.following_id == User.id)
        .filter(Follow.follower_id == current_user_id)
        .all()
    )

    return [
        {
            "id":       str(f.id),
            "username": f.username,
            "email":    f.email,
            "avatar":   getattr(getattr(f, "profile", None), "avatar", None),
        }
        for f in following
    ]


# ─────────────────────────────────────────────
#  API: Remove a follower  →  DELETE /api/followers/remove/{user_id}
#  (template ke "Remove" button ke liye)
# ─────────────────────────────────────────────
@router.delete("/followers/remove/{target_user_id}")
def remove_follower(target_user_id: str, request: Request, db: Session = Depends(get_db)):

    user_id_str = request.session.get("user_id")
    if not user_id_str:
        raise HTTPException(status_code=401, detail="Not signed in")

    current_user_id = UUID(user_id_str)

    # Follow record dhundho: target → current (matlab target ne current ko follow kiya hai)
    follow = (
        db.query(Follow)
        .filter(
            Follow.follower_id  == UUID(target_user_id),
            Follow.following_id == current_user_id,
        )
        .first()
    )

    if not follow:
        raise HTTPException(status_code=404, detail="Follow record not found")

    db.delete(follow)
    db.commit()

    return {"message": "Follower removed successfully"}