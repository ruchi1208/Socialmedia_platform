import uuid
import shutil
from pathlib import Path
from fastapi import APIRouter, Request, Form, UploadFile, File, Depends
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from datetime import datetime
from backend.fastapi_app.core.database import get_db
from backend.fastapi_app.models.profile import Profile
from backend.fastapi_app.models.user import User
from backend.fastapi_app.templates import templates
from backend.fastapi_app.core.auth import get_current_user

router = APIRouter()

UPLOAD_DIR = Path("frontend/static/avatars")


@router.get("/create-profile")
def create_profile_page(request: Request, db: Session = Depends(get_db),
                        current_user: User = Depends(get_current_user)):

    profile = db.query(Profile).filter(Profile.user_id == current_user.id).first()

    return templates.TemplateResponse("create_profile.html", {
        "request": request,
        "profile": profile
    })


@router.post("/create-profile")
async def create_profile(
    request: Request,
    full_name: str = Form(None),
    username: str = Form(None),
    email: str = Form(None),
    bio: str = Form(None),
    website: str = Form(None),
    interests: str = Form(None),
    date_of_birth: str = Form(None),
    gender: str = Form(None),
    social_facebook: str = Form(None),
    social_instagram: str = Form(None),
    social_twitter: str = Form(None),
    social_linkedin: str = Form(None),
    is_private: bool = Form(False),
    avatar: UploadFile = File(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):

    profile = db.query(Profile).filter(Profile.user_id == current_user.id).first()

    avatar_url = None

    # Only process avatar if a real file was uploaded (not empty/None)
    if avatar and avatar.filename and avatar.filename.strip():
        # Ensure upload directory exists (creates all parent dirs too)
        UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

        # Unique filename to avoid collisions
        ext = Path(avatar.filename).suffix.lower()  # e.g. ".jpg"
        unique_name = f"{uuid.uuid4().hex}{ext}"
        file_path = UPLOAD_DIR / unique_name

        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(avatar.file, buffer)

        avatar_url = f"/static/avatars/{unique_name}"

    if not profile:
        profile = Profile(user_id=current_user.id)
        db.add(profile)

    profile.full_name = full_name
    profile.username = username
    profile.email = email
    profile.bio = bio
    profile.website = website
    profile.interests = interests
    profile.gender = gender
    profile.social_facebook = social_facebook
    profile.social_instagram = social_instagram
    profile.social_twitter = social_twitter
    profile.social_linkedin = social_linkedin
    profile.is_private = is_private

    if date_of_birth:
        profile.date_of_birth = datetime.strptime(date_of_birth, "%Y-%m-%d")

    # Only overwrite avatar if a new one was uploaded
    if avatar_url:
        profile.avatar = avatar_url

    db.commit()
    db.refresh(profile)

    return RedirectResponse(url=f"/profile/{current_user.username}", status_code=303)