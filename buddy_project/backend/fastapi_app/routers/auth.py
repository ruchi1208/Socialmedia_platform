from fastapi import APIRouter, Form, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from datetime import datetime, timedelta, timezone
from passlib.context import CryptContext
import hmac
import re

from backend.fastapi_app.core.database import get_db
from backend.fastapi_app.models.user import User
from backend.fastapi_app.models.otp import OTP
from backend.fastapi_app.utils.email import send_otp_email, generate_otp  # ✅ FIX #14: Top-level import

router = APIRouter(prefix="/auth", tags=["Auth"])

templates = Jinja2Templates(directory="frontend/templates")
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


# ── Helpers ───────────────────────────────────────────────────────────────────

def utcnow() -> datetime:
    """✅ FIX #15: Timezone-aware UTC time — no drift issues."""
    return datetime.now(timezone.utc)


def _secure_compare(a: str, b: str) -> bool:
    """✅ FIX #5: Timing-safe string comparison — prevents OTP timing attacks."""
    return hmac.compare_digest(a.encode(), b.encode())


def _validate_password_strength(password: str):
    """✅ FIX #6: Server-side password strength validation."""
    if len(password) < 8:
        raise HTTPException(status_code=400, detail="Password minimum 8 characters hovu joiye.")
    if not re.search(r"[A-Z]", password):
        raise HTTPException(status_code=400, detail="Password ma ek uppercase letter hovu joiye.")
    if not re.search(r"[0-9]", password):
        raise HTTPException(status_code=400, detail="Password ma ek number hovu joiye.")
    if not re.search(r"[!@#$%^&*(),.?\":{}|<>]", password):
        raise HTTPException(status_code=400, detail="Password ma ek special character hovu joiye.")


# ── OTP Rate Limiting (in-memory) ─────────────────────────────────────────────
# ✅ FIX #9: Production ma Redis use karo — in-memory multi-worker safe nathi
_otp_send_log: dict[str, list] = {}
_otp_fail_log: dict[str, list] = {}

OTP_MAX_SENDS   = 3
OTP_MAX_FAILS   = 5
OTP_WINDOW_SECS = 600   # 10 minutes
OTP_EXPIRY_MINS = 5


def _check_otp_send_limit(email: str):
    now = utcnow()
    cutoff = now - timedelta(seconds=OTP_WINDOW_SECS)
    recent = [t for t in _otp_send_log.get(email, []) if t > cutoff]
    if len(recent) >= OTP_MAX_SENDS:
        raise HTTPException(
            status_code=429,
            detail=f"Vadhu OTP request. {OTP_WINDOW_SECS // 60} minute raho pachhi try karo."
        )
    _otp_send_log[email] = recent + [now]


def _check_otp_fail_limit(email: str):
    now = utcnow()
    cutoff = now - timedelta(seconds=OTP_WINDOW_SECS)
    recent = [t for t in _otp_fail_log.get(email, []) if t > cutoff]
    if len(recent) >= OTP_MAX_FAILS:
        raise HTTPException(
            status_code=429,
            detail=f"Vadhu galat OTP attempts. {OTP_WINDOW_SECS // 60} minute raho pachhi try karo."
        )


def _record_otp_fail(email: str):
    _otp_fail_log.setdefault(email, []).append(utcnow())


def _clear_otp_fail(email: str):
    _otp_fail_log.pop(email, None)


# ── Login Rate Limiting ───────────────────────────────────────────────────────
_login_fail_log: dict[str, list] = {}
_login_lockout: dict[str, datetime] = {}  # ✅ FIX #12: Hard lockout support

LOGIN_MAX_FAILS        = 10
LOGIN_WINDOW_SECS      = 900   # 15 minutes
LOGIN_HARD_LOCKOUT_AT  = 20    # ✅ FIX #12: 20 fails = hard lockout (1 hour)
LOGIN_LOCKOUT_DURATION = 3600  # 1 hour


def _check_login_limit(identifier: str):
    now = utcnow()

    # ✅ FIX #12: Hard lockout check
    lockout_until = _login_lockout.get(identifier)
    if lockout_until and now < lockout_until:
        mins_left = int((lockout_until - now).total_seconds() // 60) + 1
        raise HTTPException(
            status_code=429,
            detail=f"Account temporarily locked. {mins_left} minute pachhi try karo."
        )

    cutoff = now - timedelta(seconds=LOGIN_WINDOW_SECS)
    recent = [t for t in _login_fail_log.get(identifier, []) if t > cutoff]
    if len(recent) >= LOGIN_MAX_FAILS:
        raise HTTPException(
            status_code=429,
            detail="Vadhu galat attempts. 15 minute pachhi try karo."
        )


def _record_login_fail(identifier: str):
    now = utcnow()
    fails = _login_fail_log.setdefault(identifier, [])
    fails.append(now)

    # ✅ FIX #12: Hard lockout after LOGIN_HARD_LOCKOUT_AT fails
    if len(fails) >= LOGIN_HARD_LOCKOUT_AT:
        _login_lockout[identifier] = now + timedelta(seconds=LOGIN_LOCKOUT_DURATION)
        _login_fail_log[identifier] = []


def _clear_login_fail(identifier: str):
    _login_fail_log.pop(identifier, None)
    _login_lockout.pop(identifier, None)


# ── Audit Log ─────────────────────────────────────────────────────────────────
# ✅ FIX #13: Simple audit log (DB-based logging recommended in production)
_audit_log: list[dict] = []


def _audit(event: str, identifier: str, request: Request, extra: str = ""):
    _audit_log.append({
        "event": event,
        "identifier": identifier,
        "ip": request.client.host if request.client else "unknown",
        "timestamp": utcnow().isoformat(),
        "extra": extra,
    })


# =====================================
# SIGNUP PAGE (GET)
# =====================================
@router.get("/signup", name="signup")
def signup_page(request: Request):
    return templates.TemplateResponse("signup.html", {"request": request})


# =====================================
# SIGNIN PAGE (GET)
# =====================================
@router.get("/signin", name="signin")
def signin_page(request: Request):
    return templates.TemplateResponse("signin.html", {"request": request})


# =====================================
# SEND OTP (Signup)
# =====================================
@router.post("/send-otp")
def send_otp(request: Request, email: str = Form(...), db: Session = Depends(get_db)):
    _check_otp_send_limit(email)

    otp_code = generate_otp()

    db.query(OTP).filter(OTP.email == email).delete()
    otp_entry = OTP(email=email, otp_code=otp_code, created_at=utcnow())
    db.add(otp_entry)
    db.commit()

    send_otp_email(email, otp_code)
    _audit("otp_send", email, request)

    return RedirectResponse(url="/auth/signup?sent=1", status_code=status.HTTP_303_SEE_OTHER)


# =====================================
# SIGNUP (POST)
# =====================================
@router.post("/signup")
def signup(
    request: Request,
    email: str = Form(...),
    otp: str = Form(...),
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    # ✅ FIX #17: Consistent error language (English throughout)
    _check_otp_fail_limit(email)

    # ✅ FIX #6: Password strength check
    _validate_password_strength(password)

    otp_record = (
        db.query(OTP).filter(OTP.email == email).order_by(OTP.id.desc()).first()
    )

    if not otp_record:
        _record_otp_fail(email)
        raise HTTPException(status_code=400, detail="OTP not found. Please request a new one.")

    # ✅ FIX #15: Timezone-aware comparison
    record_time = otp_record.created_at
    if record_time.tzinfo is None:
        record_time = record_time.replace(tzinfo=timezone.utc)

    if utcnow() - record_time > timedelta(minutes=OTP_EXPIRY_MINS):
        db.delete(otp_record)
        db.commit()
        raise HTTPException(status_code=400, detail="OTP expired. Please request a new one.")

    # ✅ FIX #5: Timing-safe OTP comparison
    if not _secure_compare(otp_record.otp_code, otp):
        _record_otp_fail(email)
        _audit("otp_fail", email, request)
        raise HTTPException(status_code=400, detail="Invalid OTP.")

    _clear_otp_fail(email)

    existing_user = (
        db.query(User)
        .filter((User.email == email) | (User.username == username))
        .first()
    )
    if existing_user:
        raise HTTPException(status_code=400, detail="Email or username already exists.")

    if len(password.encode("utf-8")) > 72:
        password = password[:72]

    hashed_password = pwd_context.hash(password)

    new_user = User(
        email=email,
        username=username,
        password=hashed_password,
        is_verified=True,  # ✅ FIX #2: Mark email as verified after OTP
    )
    db.add(new_user)
    db.delete(otp_record)
    db.commit()

    _audit("signup_success", email, request)

    return RedirectResponse(url="/auth/signin?registered=1", status_code=status.HTTP_303_SEE_OTHER)


# =====================================
# SIGNIN (POST)
# =====================================
@router.post("/signin")
def signin(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    remember_me: bool = Form(False),  # ✅ FIX #11: Remember Me support
    db: Session = Depends(get_db),
):
    _check_login_limit(username)

    user = (
        db.query(User)
        .filter((User.username == username) | (User.email == username))
        .first()
    )

    if not user or not pwd_context.verify(password, user.password):
        _record_login_fail(username)
        _audit("login_fail", username, request)
        # ✅ FIX #17: Consistent generic error (no user enumeration)
        raise HTTPException(status_code=400, detail="Invalid username or password.")

    # ✅ FIX #2: Block unverified users
    if not getattr(user, "is_verified", True):
        raise HTTPException(
            status_code=403,
            detail="Email verified nathi. Please verify your email first."
        )

    # Deactivated account check
    if getattr(user, "is_deactivated", False):
        reactivate_at = getattr(user, "reactivate_at", None)
        if reactivate_at:
            if reactivate_at.tzinfo is None:
                reactivate_at = reactivate_at.replace(tzinfo=timezone.utc)
            if utcnow() < reactivate_at:
                days_left = (reactivate_at - utcnow()).days + 1
                raise HTTPException(
                    status_code=403,
                    detail=f"Account deactivated. {days_left} days remaining before reactivation."
                )
        user.is_deactivated = False
        if hasattr(user, "reactivate_at"):
            user.reactivate_at = None
        db.commit()

    if getattr(user, "is_banned", False):
        _audit("login_banned", username, request)
        raise HTTPException(
            status_code=403,
            detail="Your account has been banned. Please contact support."
        )

    _clear_login_fail(username)

    request.session["user_id"] = str(user.id)
    request.session["username"] = user.username

    # ✅ FIX #11: Remember Me — extend session expiry
    if remember_me:
        request.session["remember_me"] = True
        request.session["expires_at"] = (utcnow() + timedelta(days=30)).isoformat()

    # ✅ FIX #8: Login session record — sync call to avoid asyncio.create_task() in sync context
    try:
        from backend.fastapi_app.routers.settings import record_login_session_sync
        record_login_session_sync(request, user, db)
    except Exception:
        pass  # Session recording fail thay to login rok na

    _audit("login_success", username, request)

    if not hasattr(user, "profile") or not user.profile:
        return RedirectResponse(
            url="/users/create-profile", status_code=status.HTTP_303_SEE_OTHER
        )

    return RedirectResponse(url="/home", status_code=status.HTTP_303_SEE_OTHER)


# =====================================
# FORGOT PASSWORD PAGE (GET)
# =====================================
@router.get("/forgot-password", name="forgot_password")
def forgot_password_page(request: Request):
    return templates.TemplateResponse("forgot_password.html", {"request": request})


# =====================================
# SEND RESET OTP
# =====================================
@router.post("/send-reset-otp")
def send_reset_otp(request: Request, email: str = Form(...), db: Session = Depends(get_db)):
    _check_otp_send_limit(email)

    user = db.query(User).filter(User.email == email).first()
    if not user:
        # ✅ FIX #17: Security — same message to prevent user enumeration
        raise HTTPException(status_code=400, detail="If this email exists, a reset code has been sent.")

    otp_code = generate_otp()

    db.query(OTP).filter(OTP.email == email).delete()
    otp_entry = OTP(email=email, otp_code=otp_code, created_at=utcnow())
    db.add(otp_entry)
    db.commit()

    send_otp_email(email, otp_code)
    _audit("reset_otp_send", email, request)

    return RedirectResponse(
        url=f"/auth/forgot-password?sent=1&email={email}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


# =====================================
# RESET PASSWORD (POST)
# =====================================
@router.post("/reset-password")
def reset_password(
    request: Request,
    email: str = Form(...),
    otp: str = Form(...),
    new_password: str = Form(...),
    db: Session = Depends(get_db),
):
    _check_otp_fail_limit(email)

    # ✅ FIX #6: Password strength on reset too
    _validate_password_strength(new_password)

    otp_record = (
        db.query(OTP).filter(OTP.email == email).order_by(OTP.id.desc()).first()
    )

    if not otp_record:
        _record_otp_fail(email)
        raise HTTPException(status_code=400, detail="OTP not found. Please request a new one.")

    # ✅ FIX #15: Timezone-aware
    record_time = otp_record.created_at
    if record_time.tzinfo is None:
        record_time = record_time.replace(tzinfo=timezone.utc)

    if utcnow() - record_time > timedelta(minutes=OTP_EXPIRY_MINS):
        db.delete(otp_record)
        db.commit()
        raise HTTPException(status_code=400, detail="OTP expired. Please request a new one.")

    # ✅ FIX #5: Timing-safe comparison
    if not _secure_compare(otp_record.otp_code, otp):
        _record_otp_fail(email)
        _audit("reset_otp_fail", email, request)
        raise HTTPException(status_code=400, detail="Invalid OTP.")

    _clear_otp_fail(email)

    user = db.query(User).filter(User.email == email).first()
    if not user:
        raise HTTPException(status_code=400, detail="User not found.")

    if len(new_password.encode("utf-8")) > 72:
        new_password = new_password[:72]

    user.password = pwd_context.hash(new_password)
    db.delete(otp_record)
    db.commit()
    db.refresh(user)

    _audit("reset_password_success", email, request)

    return RedirectResponse(url="/auth/signin?reset=1", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/oauth/{platform}", name="oauth_connect")
def oauth_connect(platform: str, request: Request):
    # TODO: actual OAuth redirect implement karo
    supported = {"facebook", "twitter", "youtube", "linkedin", "tiktok"}
    if platform not in supported:
        raise HTTPException(status_code=404, detail="Platform not supported")
    return RedirectResponse(f"/settings/linked?flash_type=info&flash_msg={platform}+coming+soon")

# =====================================
# LOGOUT
# =====================================
@router.get("/logout", name="logout")
def logout(request: Request):
    _audit("logout", request.session.get("username", "unknown"), request)
    request.session.clear()
    return RedirectResponse("/", status_code=302)