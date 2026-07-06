from datetime import datetime, timedelta
from jose import JWTError, jwt
from passlib.context import CryptContext
from fastapi import Depends, HTTPException, status, Request
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from backend.fastapi_app.core.database import get_db
from backend.fastapi_app.models.user import User
import uuid

SECRET_KEY = "supersecretkey"
ALGORITHM  = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60

pwd_context   = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/login", auto_error=False)


def hash_password(password: str):
    return pwd_context.hash(password)


def verify_password(plain_password, hashed_password):
    return pwd_context.verify(plain_password, hashed_password)


def create_access_token(data: dict, expires_delta: timedelta = None):
    to_encode = data.copy()
    expire = datetime.utcnow() + (
        expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def get_current_user(
    request: Request,
    token:   str     = Depends(oauth2_scheme),
    db:      Session = Depends(get_db),
):
    # ════════════════════════════════════════════════════
    # PATH 1: Session-based auth
    # ════════════════════════════════════════════════════
    user_id = request.session.get("user_id")

    if user_id:
        # Step 1: UUID convert
        try:
            user_uuid = uuid.UUID(str(user_id))
        except (ValueError, AttributeError):
            request.session.clear()
            raise HTTPException(status_code=401, detail="Invalid session. Please login again.")

        # Step 2: ID thi DB query
        user = db.query(User).filter(User.id == user_uuid).first()
        if user:
            return user  # ✅ Normal happy path

        # ── FALLBACK: ID DB ma nathi (DB reset/migration) ──

        # Step 3: username thi try
        username = request.session.get("username")
        if username:
            user = db.query(User).filter(User.username == username).first()
            if user:
                request.session["user_id"] = str(user.id)  # session fix
                return user

        # Step 4: email thi try
        email = request.session.get("email")
        if email:
            user = db.query(User).filter(User.email == email).first()
            if user:
                request.session["user_id"] = str(user.id)  # session fix
                return user

        # Step 5: Koi na mlyо — force re-login
        request.session.clear()
        raise HTTPException(
            status_code=401,
            detail="Session expired. Please login again.",
        )

    # ════════════════════════════════════════════════════
    # PATH 2: JWT Token auth (Bearer / Cookie)
    # ════════════════════════════════════════════════════
    cookie_token = request.cookies.get("access_token")
    final_token  = token or cookie_token

    if not final_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )

    if final_token.startswith("Bearer "):
        final_token = final_token[7:]

    try:
        payload = jwt.decode(final_token, SECRET_KEY, algorithms=[ALGORITHM])
        uid: str = payload.get("sub")
        if uid is None:
            raise HTTPException(status_code=401, detail="Invalid token")
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")

    try:
        user_uuid = uuid.UUID(str(uid))
    except (ValueError, AttributeError):
        raise HTTPException(status_code=401, detail="Invalid token user ID")

    user = db.query(User).filter(User.id == user_uuid).first()
    if not user:
        raise HTTPException(status_code=401, detail="User not found")

    return user