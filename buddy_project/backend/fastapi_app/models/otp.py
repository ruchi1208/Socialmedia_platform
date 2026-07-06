from sqlalchemy import Column, Integer, String, DateTime
from backend.fastapi_app.core.database import Base
from sqlalchemy.dialects.postgresql import UUID
import uuid
import datetime

class OTP(Base):
    __tablename__ = "otp"   # ⚠ make sure this is exactly "otp"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, nullable=False)
    otp_code = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
