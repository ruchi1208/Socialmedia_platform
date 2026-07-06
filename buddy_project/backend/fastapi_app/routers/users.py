from fastapi import APIRouter, Request, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import or_
from uuid import UUID

from backend.fastapi_app.core.database import get_db
from backend.fastapi_app.models.user import User
from backend.fastapi_app.models.profile import Profile
from backend.fastapi_app.models.posts import Post
from backend.fastapi_app.models.notification import Notification
from backend.fastapi_app.models.follow import Follow

router = APIRouter(
    prefix="/api/users",
    tags=["users"]
)

templates = Jinja2Templates(directory="frontend/templates")

# ================= GET FOLLOWERS =================
@router.get("/followers")
def get_followers(
    user_id: UUID = Query(...),
    search: str = Query(None),
    db: Session = Depends(get_db)
):
    query = (
        db.query(User)
        .join(Follow, Follow.follower_id == User.id)
        .filter(Follow.following_id == user_id)
        .options(joinedload(User.profile))
    )

    if search:
        query = query.filter(
            or_(
                User.username.ilike(f"%{search}%"),
                User.email.ilike(f"%{search}%")
            )
        )

    followers = query.all()

    return [
        {
            "id": str(user.id),
            "username": user.username,
            "avatar": user.profile.avatar if user.profile else None
        }
        for user in followers
    ]


# ================= GET FOLLOWING =================
@router.get("/following")
def get_following(
    user_id: UUID = Query(...),
    search: str = Query(None),
    db: Session = Depends(get_db)
):
    query = (
        db.query(User)
        .join(Follow, Follow.following_id == User.id)
        .filter(Follow.follower_id == user_id)
        .options(joinedload(User.profile))
    )

    if search:
        query = query.filter(
            or_(
                User.username.ilike(f"%{search}%"),
                User.email.ilike(f"%{search}%")
            )
        )

    following = query.all()

    return [
        {
            "id": str(user.id),
            "username": user.username,
            "avatar": user.profile.avatar if user.profile else None
        }
        for user in following
    ]


# ================= USER PROFILE (DYNAMIC - ALWAYS LAST) =================
@router.get("/{username}")
def user_profile(
    username: str,
    request: Request,
    db: Session = Depends(get_db)
):
    current_user_id = request.session.get("user_id")
    if not current_user_id:
        return RedirectResponse("/auth/signin", status_code=303)

    user = (
        db.query(User)
        .options(
            joinedload(User.profile),
            joinedload(User.followers),
            joinedload(User.following)
        )
        .filter(User.username == username)
        .first()
    )

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    posts = (
        db.query(Post)
        .options(
            joinedload(Post.comments),
            joinedload(Post.likes)
        )
        .filter(Post.author_id == user.id)
        .order_by(Post.created_at.desc())
        .all()
    )

    unread_count = (
        db.query(Notification)
        .filter(
            Notification.receiver_id == current_user_id,
            Notification.is_read == False
        )
        .count()
    )

    return templates.TemplateResponse(
        "user_profile.html",
        {
            "request": request,
            "profile_user": user,
            "profile": user.profile,
            "posts": posts,
            "unread_count": unread_count
        }
    )