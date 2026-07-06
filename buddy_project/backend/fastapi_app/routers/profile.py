from fastapi import APIRouter, Request, Depends, HTTPException, UploadFile, File
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from sqlalchemy.orm import Session, joinedload
from backend.fastapi_app.core.database import get_db
from backend.fastapi_app.models.user import User
from backend.fastapi_app.models.profile import Profile
from backend.fastapi_app.models.posts import Post
from backend.fastapi_app.models.follow import Follow
from backend.fastapi_app.models.notification import Notification
from backend.fastapi_app.models.comments import Comment
from backend.fastapi_app.models.saved_post import SavedPost
from pathlib import Path
import shutil, uuid, os
from uuid import UUID
from backend.fastapi_app.core.templating import templates

router = APIRouter(prefix="/profile", tags=["Profile"])
AVATAR_DIR = Path("frontend/static/media/avatars")


@router.get("/posts/{post_id}", response_class=HTMLResponse)
async def post_detail(request: Request, post_id: int, db: Session = Depends(get_db)):
    current_user_id = request.session.get("user_id")
    if not current_user_id:
        return RedirectResponse("/auth/signin", status_code=302)
    try:
        uid = UUID(str(current_user_id))
    except (ValueError, AttributeError):
        uid = current_user_id
    current_user = db.query(User).filter(User.id == uid).first()
    if not current_user:
        return RedirectResponse("/auth/signin", status_code=302)

    post = (
        db.query(Post)
        .options(
            joinedload(Post.author).joinedload(User.profile),
            joinedload(Post.images)
        )
        .filter(Post.id == post_id)
        .first()
    )
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    comments = (
        db.query(Comment)
        .options(joinedload(Comment.user).joinedload(User.profile))
        .filter(Comment.post_id == post_id)
        .order_by(Comment.created_at.asc())
        .limit(50)
        .all()
    )

    likes_count = len(post.likes) if post.likes else 0
    is_liked = current_user in post.likes if post.likes else False
    is_saved = bool(
        db.query(SavedPost)
        .filter(SavedPost.post_id == post_id, SavedPost.user_id == current_user.id)
        .first()
    )
    is_following = False
    if current_user.id != post.author_id:
        is_following = bool(
            db.query(Follow)
            .filter(Follow.follower_id == current_user.id, Follow.following_id == post.author_id)
            .first()
        )
    for c in comments:
        c.is_liked = False
        c.likes_count = 0

    return templates.TemplateResponse("post_detail.html", {
        "request": request, "post": post, "comments": comments,
        "likes_count": likes_count, "is_liked": is_liked,
        "is_saved": is_saved, "is_following": is_following, "user": current_user,
    })


@router.get("/api/{user_id}/sheet")
def api_profile_sheet(user_id: str, request: Request, db: Session = Depends(get_db)):
    current_user_id = request.session.get("user_id")
    if not current_user_id:
        raise HTTPException(status_code=401, detail="Not logged in")
    try:
        uid = UUID(str(user_id))
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid user id")
    profile_user = db.query(User).filter(User.id == uid).first()
    if not profile_user:
        raise HTTPException(status_code=404, detail="User not found")
    profile = db.query(Profile).filter(Profile.user_id == uid).first()
    posts = (
        db.query(Post)
        .options(joinedload(Post.images))
        .filter(Post.author_id == uid)
        .order_by(Post.created_at.desc())
        .limit(9)
        .all()
    )
    followers_count = db.query(Follow).filter(Follow.following_id == uid).count()
    following_count = db.query(Follow).filter(Follow.follower_id == uid).count()
    posts_count = db.query(Post).filter(Post.author_id == uid).count()
    is_following = db.query(Follow).filter(
        Follow.follower_id == current_user_id,
        Follow.following_id == uid
    ).first()
    return JSONResponse({
        "id": str(profile_user.id), "username": profile_user.username,
        "full_name": profile.full_name if profile and hasattr(profile, "full_name") else "",
        "bio": profile.bio if profile and hasattr(profile, "bio") else "",
        "avatar": profile.avatar if profile else None,
        "posts_count": posts_count, "followers_count": followers_count,
        "following_count": following_count, "is_following": bool(is_following),
        "posts": [
            {
                "id": str(p.id),
                "image": p.images[0].image_url if p.images else p.image
            }
            for p in posts
        ]
    })


@router.post("/upload-avatar")
async def upload_avatar(request: Request, avatar: UploadFile = File(...), db: Session = Depends(get_db)):
    user_id = request.session.get("user_id")
    if not user_id:
        return RedirectResponse("/login", status_code=302)
    allowed = {"image/jpeg", "image/png", "image/webp", "image/gif"}
    if avatar.content_type not in allowed:
        raise HTTPException(status_code=400, detail="Only images allowed")
    AVATAR_DIR.mkdir(parents=True, exist_ok=True)
    ext = (avatar.filename or "avatar.jpg").rsplit(".", 1)[-1].lower()
    filename = f"{uuid.uuid4()}.{ext}"
    dest = AVATAR_DIR / filename
    with open(dest, "wb") as buf:
        shutil.copyfileobj(avatar.file, buf)
    avatar_url = f"/static/media/avatars/{filename}"
    try:
        uid = UUID(str(user_id))
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid user id")
    profile = db.query(Profile).filter(Profile.user_id == uid).first()
    if profile:
        if profile.avatar:
            old_path = Path("frontend") / profile.avatar.lstrip("/")
            if old_path.exists():
                old_path.unlink(missing_ok=True)
        profile.avatar = avatar_url
    else:
        db.add(Profile(user_id=uid, avatar=avatar_url))
    db.commit()
    user = db.query(User).filter(User.id == uid).first()
    return RedirectResponse(url=f"/profile/{user.username}", status_code=303)


@router.post("/delete-avatar")
def delete_avatar(request: Request, db: Session = Depends(get_db)):
    user_id = request.session.get("user_id")
    if not user_id:
        return RedirectResponse("/login", status_code=302)
    uid = UUID(str(user_id))
    user = db.query(User).filter(User.id == uid).first()
    if not user:
        raise HTTPException(status_code=404)
    profile = db.query(Profile).filter(Profile.user_id == uid).first()
    if profile and profile.avatar:
        old_path = Path("frontend") / profile.avatar.lstrip("/")
        if old_path.exists():
            old_path.unlink(missing_ok=True)
        profile.avatar = None
        db.commit()
    return RedirectResponse(url=f"/profile/{user.username}", status_code=303)


@router.get("/{username}", response_class=HTMLResponse)
def view_profile(username: str, request: Request, db: Session = Depends(get_db)):
    current_user_id = request.session.get("user_id")
    if not current_user_id:
        return RedirectResponse("/login", status_code=302)
    current_user = db.query(User).filter(User.id == current_user_id).first()
    if not current_user:
        return RedirectResponse("/login", status_code=302)
    profile_user = db.query(User).filter(User.username == username).first()
    if not profile_user:
        raise HTTPException(status_code=404, detail="User not found")
    profile = db.query(Profile).filter(Profile.user_id == profile_user.id).first()
    posts = (
        db.query(Post)
        .options(joinedload(Post.images))
        .filter(Post.author_id == profile_user.id)
        .order_by(Post.created_at.desc())
        .all()
    )
    followers_count = db.query(Follow).filter(Follow.following_id == profile_user.id).count()
    following_count = db.query(Follow).filter(Follow.follower_id == profile_user.id).count()
    is_following = db.query(Follow).filter(
        Follow.follower_id == current_user_id,
        Follow.following_id == profile_user.id
    ).first()
    unread_count = db.query(Notification).filter(
        Notification.receiver_id == current_user_id,
        Notification.is_read == False
    ).count()
    return templates.TemplateResponse("profile_view.html", {
        "request": request, "user": current_user, "profile_user": profile_user,
        "profile": profile, "posts": posts, "followers_count": followers_count,
        "following_count": following_count, "is_following": bool(is_following),
        "unread_count": unread_count,
    })