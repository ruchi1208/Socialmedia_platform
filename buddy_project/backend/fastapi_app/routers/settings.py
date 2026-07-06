import os
import uuid
import shutil
import random
import string
from typing import Any, Optional
from datetime import datetime, timezone, timedelta

from fastapi import APIRouter, Request, Depends, Form, UploadFile, File, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from passlib.context import CryptContext
from sqlalchemy.orm import Session
from pathlib import Path
from urllib.parse import quote

from backend.fastapi_app.core.database import get_db
from backend.fastapi_app.core.auth import get_current_user

from backend.fastapi_app.models.user             import User
from backend.fastapi_app.models.profile          import Profile
from backend.fastapi_app.models.follow           import Follow
from backend.fastapi_app.models.analytics_safety import UserBlock
from backend.fastapi_app.models.social           import CloseFriend
from backend.fastapi_app.models.username_history import UsernameHistory
from backend.fastapi_app.models.muted_users      import MutedUser
from backend.fastapi_app.models.login_session    import LoginSession
from backend.fastapi_app.models.otp              import OTP

router = APIRouter(prefix="/settings", tags=["settings"])

BASE_DIR      = Path(__file__).resolve().parent.parent.parent.parent
TEMPLATES_DIR = BASE_DIR / "frontend" / "templates"
AVATAR_DIR    = BASE_DIR / "frontend" / "static" / "avatars"

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
pwd_ctx   = CryptContext(schemes=["bcrypt"], deprecated="auto")

OTP_EXPIRY_MINS = 5

VALID_SECTIONS = {
    "edit-profile", "password", "notifications", "privacy", "account",
    "blocked", "close-friends", "linked", "ads", "activity", "security",
    "language", "data", "accessibility", "supervision",
    "deactivate", "username-history", "muted", "story-hide",
}

PATCHABLE_FIELDS: dict[str, dict[str, Any]] = {
    "full_name":  {"type": "str",  "max": 50},
    "bio":        {"type": "str",  "max": 150},
    "website":    {"type": "str",  "max": 200},
    "phone":      {"type": "str",  "max": 20},
    "gender":     {"type": "enum", "values": {"", "male", "female", "custom"}},
    "birthday":   {"type": "str",  "max": 10},
    "notif_likes":           {"type": "bool"},
    "notif_comments":        {"type": "bool"},
    "notif_comment_likes":   {"type": "bool"},
    "notif_follow_requests": {"type": "bool"},
    "notif_new_followers":   {"type": "bool"},
    "notif_dms":             {"type": "bool"},
    "notif_mentions":        {"type": "bool"},
    "notif_reminders":       {"type": "bool"},
    "notif_live":            {"type": "bool"},
    "notif_email":           {"type": "bool"},
    "notif_pause_all":       {"type": "bool"},
    "is_private":        {"type": "bool"},
    "show_activity":     {"type": "bool"},
    "allow_tags":        {"type": "bool"},
    "hide_like_count":   {"type": "bool"},
    "allow_comments":    {"type": "bool"},
    "allow_story_share": {"type": "bool"},
    "allow_reel_remix":  {"type": "bool"},
    "sensitive_filter":  {"type": "bool"},
    "location_sharing":  {"type": "bool"},
    "meta_data_share":   {"type": "bool"},
    "hidden_words":      {"type": "str",  "max": 500},
    "msg_control":       {"type": "enum", "values": {"everyone", "following", "nobody"}},
    "display_theme": {"type": "enum", "values": {"system", "light", "dark"}},
    "font_size":     {"type": "enum", "values": {"small", "medium", "large", "xlarge"}},
    "screen_reader": {"type": "bool"},
    "auto_captions": {"type": "bool"},
    "reduce_motion": {"type": "bool"},
    "high_contrast": {"type": "bool"},
    "language": {"type": "str", "max": 60},
    "ad_meta_data":       {"type": "bool"},
    "ad_advertiser_data": {"type": "bool"},
    "ad_social_actions":  {"type": "bool"},
    "ad_removed_topics":  {"type": "str", "max": 1000},
    "data_research_share": {"type": "bool"},
    "data_off_platform":   {"type": "bool"},
    "tfa_method":   {"type": "enum", "values": {"app", "sms", "whatsapp", "none"}},
    "saved_login":  {"type": "bool"},
    "login_alerts": {"type": "bool"},
    "daily_time_limit": {"type": "enum", "values": {"", "15", "30", "60", "120", "180"}},
    "supervision_enabled": {"type": "bool"},
}

ALLOWED_AVATAR_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}

PROFESSIONAL_CATEGORIES = [
    "Artist", "Blogger", "Coach", "Content Creator", "Digital Creator",
    "Editor", "Entrepreneur", "Fitness Professional", "Gamer", "Journalist",
    "Musician", "Photographer", "Public Figure", "Scientist", "Software Developer",
    "Teacher", "Travel Blogger", "Videographer", "Writer", "Other",
]

VERIFICATION_CATEGORIES = [
    "Journalist / Media", "Government", "Sports", "Music", "Acting / Entertainment",
    "Business / Brand", "Blogger / Influencer", "Activist / Public Figure", "Other",
]


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _flash_redirect(url: str, message: str, kind: str = "success") -> RedirectResponse:
    return RedirectResponse(
        f"{url}?flash_type={kind}&flash_msg={quote(message)}",
        status_code=303,
    )


def _get_or_create_profile(db: Session, user: User) -> Profile:
    profile = db.query(Profile).filter(Profile.user_id == user.id).first()
    if not profile:
        profile = Profile(user_id=user.id)
        db.add(profile)
        db.flush()
    return profile


def _coerce_field(field: str, value: Any) -> Any:
    meta = PATCHABLE_FIELDS[field]
    if meta["type"] == "bool":
        if not isinstance(value, bool):
            raise HTTPException(status_code=422, detail=f"'{field}' must be a boolean.")
        return bool(value)
    elif meta["type"] == "str":
        if not isinstance(value, str):
            raise HTTPException(status_code=422, detail=f"'{field}' must be a string.")
        return value.strip()[: meta.get("max", 255)]
    elif meta["type"] == "enum":
        if value not in meta["values"]:
            raise HTTPException(
                status_code=422,
                detail=f"'{field}' must be one of: {sorted(meta['values'])}",
            )
        return value
    raise HTTPException(status_code=400, detail="Unknown field type.")


def _detect_device(user_agent: str) -> str:
    ua = user_agent.lower()
    if "mobile" in ua or "android" in ua or "iphone" in ua:
        return "Mobile"
    elif "tablet" in ua or "ipad" in ua:
        return "Tablet"
    return "Desktop"


def _generate_otp() -> str:
    return ''.join(random.choices(string.digits, k=6))


# ─── 1. Redirect ──────────────────────────────────────────────────────────────

@router.get("", response_class=HTMLResponse)
async def settings_redirect():
    return RedirectResponse("/settings/edit-profile", status_code=302)


# ─── 2. Real-time Patch ───────────────────────────────────────────────────────

@router.patch("/realtime", name="settings_realtime_patch")
async def settings_realtime_patch(
    request: Request,
    db:      Session = Depends(get_db),
    user:    User    = Depends(get_current_user),
):
    body  = await request.json()
    field = body.get("field", "").strip()
    value = body.get("value")

    if field not in PATCHABLE_FIELDS:
        raise HTTPException(status_code=400, detail=f"Field '{field}' is not patchable.")

    coerced = _coerce_field(field, value)
    profile = _get_or_create_profile(db, user)
    setattr(profile, field, coerced)
    db.commit()

    return JSONResponse({"ok": True, "field": field, "value": coerced})


# ─── 3. Avatar Upload ─────────────────────────────────────────────────────────

@router.post("/realtime/avatar", name="settings_realtime_avatar")
async def settings_realtime_avatar(
    avatar: UploadFile = File(...),
    db:     Session    = Depends(get_db),
    user:   User       = Depends(get_current_user),
):
    ext = os.path.splitext(avatar.filename or "")[-1].lower()
    if ext not in ALLOWED_AVATAR_EXTS:
        raise HTTPException(status_code=422, detail="Only jpg, png, webp or gif allowed.")

    AVATAR_DIR.mkdir(parents=True, exist_ok=True)
    fname     = f"{user.id}_{uuid.uuid4().hex}{ext}"
    save_path = AVATAR_DIR / fname

    with open(save_path, "wb") as f:
        shutil.copyfileobj(avatar.file, f)

    profile        = _get_or_create_profile(db, user)
    profile.avatar = f"/static/avatars/{fname}"
    db.commit()

    return JSONResponse({"ok": True, "avatar_url": profile.avatar})


# ─── 4. Close Friends Toggle ──────────────────────────────────────────────────

@router.post("/close-friends/toggle", name="settings_close_friend_toggle")
async def close_friend_toggle(
    request: Request,
    db:      Session = Depends(get_db),
    user:    User    = Depends(get_current_user),
):
    body = await request.json()
    try:
        friend_id = uuid.UUID(str(body.get("friend_id", "")))
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid friend_id.")

    add = bool(body.get("add", True))

    if add:
        exists = db.query(CloseFriend).filter(
            CloseFriend.user_id   == user.id,
            CloseFriend.friend_id == friend_id,
        ).first()
        if not exists:
            db.add(CloseFriend(user_id=user.id, friend_id=friend_id))
            db.commit()
    else:
        db.query(CloseFriend).filter(
            CloseFriend.user_id   == user.id,
            CloseFriend.friend_id == friend_id,
        ).delete()
        db.commit()

    return JSONResponse({"ok": True, "friend_id": str(friend_id), "added": add})


# ─── 5. Edit Profile Save ─────────────────────────────────────────────────────

@router.post("/edit-profile/save", name="settings_save_profile")
async def settings_save_profile(
    request:  Request,
    username: Optional[str]        = Form(None),
    email:    Optional[str]        = Form(None),
    avatar:   Optional[UploadFile] = File(None),
    db:       Session              = Depends(get_db),
    user:     User                 = Depends(get_current_user),
):
    back = "/settings/edit-profile"

    if username:
        new_uname = username.strip()
        if new_uname != user.username:
            last_change = (
                db.query(UsernameHistory)
                .filter(UsernameHistory.user_id == user.id)
                .order_by(UsernameHistory.changed_at.desc())
                .first()
            )
            if last_change:
                days_since = (datetime.now(timezone.utc) - last_change.changed_at).days
                if days_since < 14:
                    remaining = 14 - days_since
                    return _flash_redirect(back, f"Username can be changed after {remaining} more day(s)", "error")

            taken = db.query(User).filter(
                User.username == new_uname, User.id != user.id,
            ).first()
            if taken:
                return _flash_redirect(back, "Username already taken", "error")

            db.add(UsernameHistory(user_id=user.id, old_username=user.username))
            user.username = new_uname

    if email and email.strip() != user.email:
        taken = db.query(User).filter(
            User.email == email.strip(), User.id != user.id,
        ).first()
        if taken:
            return _flash_redirect(back, "Email already in use", "error")
        user.email = email.strip()

    if avatar and avatar.filename:
        ext = os.path.splitext(avatar.filename)[-1].lower()
        if ext not in ALLOWED_AVATAR_EXTS:
            return _flash_redirect(back, "Only jpg, png, webp or gif allowed", "error")
        AVATAR_DIR.mkdir(parents=True, exist_ok=True)
        fname     = f"{user.id}_{uuid.uuid4().hex}{ext}"
        save_path = AVATAR_DIR / fname
        with open(save_path, "wb") as f:
            shutil.copyfileobj(avatar.file, f)
        profile        = _get_or_create_profile(db, user)
        profile.avatar = f"/static/avatars/{fname}"

    db.commit()
    return _flash_redirect(back, "Profile saved successfully")


# ─── 6. Change Password ───────────────────────────────────────────────────────

@router.post("/password/save", name="settings_save_password")
async def settings_save_password(
    old_password:     Optional[str] = Form(None),
    new_password:     Optional[str] = Form(None),
    confirm_password: Optional[str] = Form(None),
    db:   Session = Depends(get_db),
    user: User    = Depends(get_current_user),
):
    back = "/settings/password"

    if not all([old_password, new_password, confirm_password]):
        return _flash_redirect(back, "All three fields are required", "error")
    if not pwd_ctx.verify(old_password, user.password):
        return _flash_redirect(back, "Current password is incorrect", "error")
    if new_password != confirm_password:
        return _flash_redirect(back, "New passwords do not match", "error")
    if len(new_password) < 6:
        return _flash_redirect(back, "Password must be at least 6 characters", "error")

    user.password = pwd_ctx.hash(new_password)
    db.commit()
    return _flash_redirect(back, "Password changed successfully")


# ─── 7. Delete Account ────────────────────────────────────────────────────────

@router.post("/account/delete", name="settings_delete_account")
async def delete_account(
    confirm_password: Optional[str] = Form(None),
    db:   Session = Depends(get_db),
    user: User    = Depends(get_current_user),
):
    if not confirm_password:
        return _flash_redirect("/settings/account", "Password confirmation required", "error")
    if not pwd_ctx.verify(confirm_password, user.password):
        return _flash_redirect("/settings/account", "Incorrect password", "error")

    db.delete(user)
    db.commit()
    return RedirectResponse("/auth/logout", status_code=303)


# ─── 8. Unblock User ──────────────────────────────────────────────────────────

@router.post("/blocked/{user_id}/unblock", name="unblock_user")
async def unblock_user(
    user_id: uuid.UUID,
    db:      Session = Depends(get_db),
    user:    User    = Depends(get_current_user),
):
    db.query(UserBlock).filter(
        UserBlock.blocker_id == user.id,
        UserBlock.blocked_id == user_id,
    ).delete()
    db.commit()
    return JSONResponse({"ok": True})


# ─── 9. Linked Accounts Disconnect ───────────────────────────────────────────

@router.post("/linked/disconnect/{platform}", name="settings_linked_disconnect")
async def linked_disconnect(
    platform: str,
    db:       Session = Depends(get_db),
    user:     User    = Depends(get_current_user),
):
    try:
        from backend.fastapi_app.models.linked_account import LinkedAccount
        db.query(LinkedAccount).filter(
            LinkedAccount.user_id  == user.id,
            LinkedAccount.platform == platform.lower(),
        ).delete()
        db.commit()
    except Exception:
        pass
    return JSONResponse({"ok": True, "platform": platform})


# ─── 10. Logout All Sessions ──────────────────────────────────────────────────

@router.post("/security/logout-all", name="settings_logout_all")
async def logout_all_sessions(
    request: Request,
    db:      Session = Depends(get_db),
    user:    User    = Depends(get_current_user),
):
    db.query(LoginSession).filter(
        LoginSession.user_id  == user.id,
        LoginSession.is_active == True,
    ).update({"is_active": False})
    db.commit()
    return JSONResponse({"ok": True})


# ─── 11. Data Download Request ────────────────────────────────────────────────

@router.post("/data/request-download", name="settings_data_download")
async def request_data_download(
    db:   Session = Depends(get_db),
    user: User    = Depends(get_current_user),
):
    return JSONResponse({"ok": True})


# ─── 12. Deactivate Account ───────────────────────────────────────────────────

@router.post("/deactivate/confirm", name="settings_deactivate")
async def deactivate_account(
    confirm_password: Optional[str] = Form(None),
    duration_days:    Optional[int] = Form(30),
    db:   Session = Depends(get_db),
    user: User    = Depends(get_current_user),
):
    back = "/settings/deactivate"
    if not confirm_password:
        return _flash_redirect(back, "Password required to deactivate", "error")
    if not pwd_ctx.verify(confirm_password, user.password):
        return _flash_redirect(back, "Incorrect password", "error")

    user.is_deactivated = True
    user.deactivated_at = datetime.now(timezone.utc)
    user.reactivate_at  = datetime.now(timezone.utc) + timedelta(days=duration_days or 30)
    db.commit()
    return RedirectResponse("/auth/logout", status_code=303)


# ─── 13. Email OTP — Send ─────────────────────────────────────────────────────

@router.post("/email/send-otp", name="settings_email_send_otp")
async def email_send_otp(
    request: Request,
    db:      Session = Depends(get_db),
    user:    User    = Depends(get_current_user),
):
    body      = await request.json()
    new_email = body.get("email", "").strip()

    if not new_email:
        raise HTTPException(status_code=422, detail="Email required")

    taken = db.query(User).filter(User.email == new_email, User.id != user.id).first()
    if taken:
        raise HTTPException(status_code=409, detail="Email already in use")

    otp_code = _generate_otp()
    db.query(OTP).filter(OTP.email == new_email).delete()
    db.add(OTP(email=new_email, otp_code=otp_code, created_at=datetime.now(timezone.utc)))
    db.commit()

    return JSONResponse({"ok": True, "dev_otp": otp_code})


# ─── 14. Email OTP — Verify ───────────────────────────────────────────────────

@router.post("/email/verify-otp", name="settings_email_verify_otp")
async def email_verify_otp(
    request: Request,
    db:      Session = Depends(get_db),
    user:    User    = Depends(get_current_user),
):
    body      = await request.json()
    new_email = body.get("email", "").strip()
    otp_code  = body.get("otp", "").strip()

    otp_row = db.query(OTP).filter(
        OTP.email    == new_email,
        OTP.otp_code == otp_code
    ).first()

    if not otp_row:
        raise HTTPException(status_code=400, detail="Galat OTP")

    if otp_row.created_at:
        record_time = otp_row.created_at
        if record_time.tzinfo is None:
            record_time = record_time.replace(tzinfo=timezone.utc)
    else:
        record_time = datetime.now(timezone.utc)  # B12: prevent UnboundLocalError
    age = datetime.now(timezone.utc) - record_time
    if age > timedelta(minutes=OTP_EXPIRY_MINS):
        db.delete(otp_row)
        db.commit()
        raise HTTPException(status_code=400, detail="OTP expired!")
    user.email = new_email
    db.delete(otp_row)
    db.commit()

    return JSONResponse({"ok": True, "new_email": new_email})


# ─── 15. QR Code ──────────────────────────────────────────────────────────────

@router.get("/qr-code", name="settings_qr_code")
async def get_qr_code(
    request: Request,
    db:      Session = Depends(get_db),
    user:    User    = Depends(get_current_user),
):
    profile_url = f"{request.base_url}profile/{user.username}"
    return JSONResponse({"ok": True, "profile_url": profile_url, "username": user.username})


# ─── 16. Mute User Toggle ─────────────────────────────────────────────────────

@router.post("/muted/toggle", name="settings_mute_toggle")
async def mute_toggle(
    request: Request,
    db:      Session = Depends(get_db),
    user:    User    = Depends(get_current_user),
):
    body = await request.json()
    try:
        target_id = uuid.UUID(str(body.get("user_id", "")))
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid user_id")

    mute_posts   = bool(body.get("mute_posts", True))
    mute_stories = bool(body.get("mute_stories", True))
    action       = body.get("action", "mute")

    if action == "unmute":
        db.query(MutedUser).filter(
            MutedUser.muter_id == user.id,
            MutedUser.muted_id == target_id,
        ).delete()
        db.commit()
        return JSONResponse({"ok": True, "muted": False})

    existing = db.query(MutedUser).filter(
        MutedUser.muter_id == user.id,
        MutedUser.muted_id == target_id,
    ).first()

    if existing:
        existing.mute_posts   = mute_posts
        existing.mute_stories = mute_stories
    else:
        db.add(MutedUser(
            muter_id=user.id, muted_id=target_id,
            mute_posts=mute_posts, mute_stories=mute_stories,
        ))
    db.commit()
    return JSONResponse({"ok": True, "muted": True})


# ─── 17. Story Hide Toggle ────────────────────────────────────────────────────

@router.post("/story-hide/toggle", name="settings_story_hide_toggle")
async def story_hide_toggle(
    request: Request,
    db:      Session = Depends(get_db),
    user:    User    = Depends(get_current_user),
):
    body = await request.json()
    try:
        target_id = uuid.UUID(str(body.get("user_id", "")))
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid user_id")

    hide = bool(body.get("hide", True))

    existing = db.query(MutedUser).filter(
        MutedUser.muter_id == user.id,
        MutedUser.muted_id == target_id,
    ).first()

    if hide:
        if existing:
            existing.mute_stories = True
        else:
            db.add(MutedUser(
                muter_id=user.id, muted_id=target_id,
                mute_posts=False, mute_stories=True,
            ))
    else:
        if existing:
            existing.mute_stories = False
            if not existing.mute_posts:
                db.delete(existing)

    db.commit()
    return JSONResponse({"ok": True, "hidden": hide})


# ─── 18. Login Session Record (auth.py thi call karo) ─────────────────────────

async def record_login_session(request: Request, user: User, db: Session):
    ua          = request.headers.get("user-agent", "")
    ip          = request.client.host if request.client else "unknown"
    device_type = _detect_device(ua)

    try:
        db.add(LoginSession(
            user_id=user.id, ip_address=ip, user_agent=ua,
            device_type=device_type, location="Unknown", is_active=True,
        ))
        db.commit()
    except Exception as e:
        db.rollback()
        print(f"Login session record failed: {e}")

def record_login_session_sync(request: Request, user: User, db: Session):
    ua          = request.headers.get("user-agent", "")
    ip          = request.client.host if request.client else "unknown"
    device_type = _detect_device(ua)
    try:
        db.add(LoginSession(
            user_id=user.id, ip_address=ip, user_agent=ua,
            device_type=device_type, location="Unknown", is_active=True,
        ))
        db.commit()
    except Exception as e:
        db.rollback()
        print(f"Login session record failed: {e}")

# ─── 19. Switch to Professional ───────────────────────────────────────────────

@router.post("/account/switch-professional", name="settings_switch_professional")
async def switch_to_professional(
    request: Request,
    db:      Session = Depends(get_db),
    user:    User    = Depends(get_current_user),
):
    body          = await request.json()
    account_type  = body.get("account_type", "creator")
    category      = body.get("category", "").strip()

    if account_type not in ("creator", "business"):
        raise HTTPException(status_code=422, detail="Invalid account type")
    if not category:
        raise HTTPException(status_code=422, detail="Category required")

    user.account_type            = account_type
    user.professional_category   = category
    db.commit()

    return JSONResponse({
        "ok": True,
        "account_type": account_type,
        "category": category,
    })


# ─── 20. Switch back to Personal ──────────────────────────────────────────────

@router.post("/account/switch-personal", name="settings_switch_personal")
async def switch_to_personal(
    db:   Session = Depends(get_db),
    user: User    = Depends(get_current_user),
):
    user.account_type          = "personal"
    user.professional_category = None
    db.commit()
    return JSONResponse({"ok": True})


# ─── 21. Request Verification ─────────────────────────────────────────────────

@router.post("/account/request-verification", name="settings_request_verification")
async def request_verification(
    request:  Request,
    db:       Session = Depends(get_db),
    user:     User    = Depends(get_current_user),
):
    body = await request.json()
    full_name = body.get("full_name", "").strip()
    category  = body.get("category", "").strip()
    reason    = body.get("reason", "").strip()
    links     = body.get("links", "").strip()

    if not full_name or not category or not reason:
        raise HTTPException(status_code=422, detail="Name, category and reason required")

    # Check pending request already che ke nai
    try:
        from backend.fastapi_app.models.verification_request import VerificationRequest
        existing = db.query(VerificationRequest).filter(
            VerificationRequest.user_id == user.id,
            VerificationRequest.status  == "pending",
        ).first()

        if existing:
            raise HTTPException(status_code=409, detail="Ek pending request already che")

        db.add(VerificationRequest(
            user_id   = user.id,
            full_name = full_name,
            category  = category,
            reason    = reason,
            links     = links or None,
        ))
        db.commit()
    except HTTPException:
        raise
    except Exception as e:
        # Model nathi hoy to graceful fallback
        print(f"VerificationRequest save failed: {e}")

    return JSONResponse({"ok": True})


# ─── 22. Add Account (Multi-login) ────────────────────────────────────────────

@router.get("/account/add-account-url", name="settings_add_account_url")
async def add_account_url(request: Request):
    # Add account = new login window open karo sathe ?add_account=1 param
    login_url = str(request.base_url) + "auth/signin?add_account=1"
    return JSONResponse({"ok": True, "url": login_url})

@router.get("/security/backup-codes", name="settings_backup_codes")
async def backup_codes(
    request: Request,
    user: User = Depends(get_current_user),
):
    # TODO: actual backup code generation
    return JSONResponse({"ok": True, "codes": []})

@router.get("/data/access", response_class=HTMLResponse, name="settings_data_access")
async def data_access(request: Request, user: User = Depends(get_current_user)):
    return HTMLResponse("<h2>Data access tool — coming soon</h2>")





# ─── 23. Settings Page ────────────────────────────────────────────────────────

@router.get("/{section}", response_class=HTMLResponse, name="settings_page")
async def settings_page(
    request:    Request,
    section:    str,
    flash_type: Optional[str] = None,
    flash_msg:  Optional[str] = None,
    db:         Session       = Depends(get_db),
    user:       User          = Depends(get_current_user),
):
    if section not in VALID_SECTIONS:
        raise HTTPException(status_code=404, detail="Settings section not found")

    ctx: dict = {
        "request":                request,
        "user":                   user,
        "section":                section,
        "flash":                  {"type": flash_type, "message": flash_msg}
                                  if flash_type and flash_msg else None,
        "prefs":                  user.profile or Profile(),
        "professional_categories": PROFESSIONAL_CATEGORIES,
        "verification_categories": VERIFICATION_CATEGORIES,
    }

    if section == "blocked":
        ctx["blocked_users"] = (
            db.query(User)
            .join(UserBlock, UserBlock.blocked_id == User.id)
            .filter(UserBlock.blocker_id == user.id)
            .all()
        )

    elif section == "close-friends":
        ctx["following"] = (
            db.query(User)
            .join(Follow, Follow.following_id == User.id)
            .filter(Follow.follower_id == user.id)
            .all()
        )
        ctx["close_friend_ids"] = {
            row.friend_id
            for row in db.query(CloseFriend)
            .filter(CloseFriend.user_id == user.id)
            .all()
        }

    elif section == "username-history":
        ctx["username_history"] = (
            db.query(UsernameHistory)
            .filter(UsernameHistory.user_id == user.id)
            .order_by(UsernameHistory.changed_at.desc())
            .all()
        )
        last = (
            db.query(UsernameHistory)
            .filter(UsernameHistory.user_id == user.id)
            .order_by(UsernameHistory.changed_at.desc())
            .first()
        )
        if last:
            days_since = (datetime.now(timezone.utc) - last.changed_at).days
            ctx["days_until_change"]   = max(0, 14 - days_since)
            ctx["can_change_username"] = days_since >= 14
        else:
            ctx["days_until_change"]   = 0
            ctx["can_change_username"] = True

    elif section == "muted":
        muted_rows     = db.query(MutedUser).filter(MutedUser.muter_id == user.id).all()
        muted_user_ids = [m.muted_id for m in muted_rows]
        muted_map      = {m.muted_id: m for m in muted_rows}
        muted_users    = db.query(User).filter(User.id.in_(muted_user_ids)).all()
        ctx["muted_users"] = muted_users
        ctx["muted_map"]   = muted_map

    elif section == "story-hide":
        hidden_rows = (
            db.query(MutedUser)
            .filter(MutedUser.muter_id == user.id, MutedUser.mute_stories == True)
            .all()
        )
        hidden_ids = [r.muted_id for r in hidden_rows]
        ctx["story_hidden_users"] = db.query(User).filter(User.id.in_(hidden_ids)).all()
        ctx["following_for_hide"] = (
            db.query(User)
            .join(Follow, Follow.following_id == User.id)
            .filter(Follow.follower_id == user.id)
            .all()
        )
        ctx["story_hidden_ids"] = set(hidden_ids)

    elif section == "security":
        ctx["login_sessions"] = (
            db.query(LoginSession)
            .filter(LoginSession.user_id == user.id, LoginSession.is_active == True)
            .order_by(LoginSession.logged_in_at.desc())
            .limit(10)
            .all()
        )

    elif section == "account":
        # Pending verification request check karo
        try:
            from backend.fastapi_app.models.verification_request import VerificationRequest
            ctx["pending_verification"] = db.query(VerificationRequest).filter(
                VerificationRequest.user_id == user.id,
                VerificationRequest.status  == "pending",
            ).first()
            ctx["last_verification"] = db.query(VerificationRequest).filter(
                VerificationRequest.user_id == user.id,
            ).order_by(VerificationRequest.submitted_at.desc()).first()
        except Exception:
            ctx["pending_verification"] = None
            ctx["last_verification"]    = None

        # Linked accounts
        try:
            from backend.fastapi_app.models.linked_account import LinkedAccount
            linked_rows = db.query(LinkedAccount).filter(
                LinkedAccount.user_id == user.id
            ).all()
            ctx["linked_platforms_set"] = {row.platform for row in linked_rows}
        except Exception:
            ctx["linked_platforms_set"] = set()

    return templates.TemplateResponse("settings.html", ctx)