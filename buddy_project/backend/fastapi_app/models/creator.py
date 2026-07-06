import uuid
from sqlalchemy import (
    Column, String, Boolean, Integer, Numeric,
    Text, DateTime, Date, Enum as SAEnum
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy import ForeignKey
from datetime import datetime

from backend.fastapi_app.core.database import Base
from .enums import EarningType, EarningStatus


# ──────────────────────────────────────────────
# TABLE: products
# ──────────────────────────────────────────────
class Product(Base):
    __tablename__ = "products"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )
    seller_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    name        = Column(String(200),  nullable=False)
    description = Column(Text,         nullable=True)
    price       = Column(Numeric(10, 2), nullable=False)
    currency    = Column(String(3),    nullable=False, default="INR")
    product_url = Column(Text,         nullable=True)
    image_url   = Column(Text,         nullable=True)
    is_active   = Column(Boolean,      nullable=False, default=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # relationships
    seller      = relationship("User",           back_populates="products")
    reel_tags   = relationship("ReelProductTag", back_populates="product",  cascade="all, delete-orphan")


# ──────────────────────────────────────────────
# TABLE: reel_product_tags  (Junction)
# ──────────────────────────────────────────────
class ReelProductTag(Base):
    __tablename__ = "reel_product_tags"

    reel_id = Column(
        UUID(as_uuid=True),
        ForeignKey("reels.id", ondelete="CASCADE"),
        primary_key=True
    )
    product_id = Column(
        UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="CASCADE"),
        primary_key=True,
        index=True
    )

    position_x  = Column(Numeric(5, 2), nullable=True)
    position_y  = Column(Numeric(5, 2), nullable=True)
    created_at  = Column(DateTime, default=datetime.utcnow)

    # relationships
    reel    = relationship("Reel",    back_populates="product_tags")
    product = relationship("Product", back_populates="reel_tags")


# ──────────────────────────────────────────────
# TABLE: affiliate_links
# ──────────────────────────────────────────────
class AffiliateLink(Base):
    __tablename__ = "affiliate_links"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )
    reel_id = Column(
        UUID(as_uuid=True),
        ForeignKey("reels.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    url         = Column(Text,        nullable=False)
    short_code  = Column(String(20),  nullable=True,  unique=True)
    label       = Column(String(100), nullable=True)
    click_count = Column(Integer,     nullable=False, default=0)

    created_at = Column(DateTime, default=datetime.utcnow)

    # relationships
    reel = relationship("Reel", back_populates="affiliate_links")
    user = relationship("User")


# ──────────────────────────────────────────────
# TABLE: branded_content
# ──────────────────────────────────────────────
class BrandedContent(Base):
    __tablename__ = "branded_content"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )
    reel_id = Column(
        UUID(as_uuid=True),
        ForeignKey("reels.id", ondelete="CASCADE"),
        nullable=False,
        unique=True   # one branded content per reel
    )
    brand_partner_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    disclosure_text = Column(Text,    nullable=True,  default="Paid partnership")
    is_approved     = Column(Boolean, nullable=False, default=False)
    approved_at     = Column(DateTime, nullable=True)
    created_at      = Column(DateTime, default=datetime.utcnow)

    # relationships
    reel          = relationship("Reel", back_populates="branded_content")
    brand_partner = relationship("User", foreign_keys=[brand_partner_id])


# ──────────────────────────────────────────────
# TABLE: creator_earnings
# ──────────────────────────────────────────────
class CreatorEarning(Base):
    __tablename__ = "creator_earnings"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    reel_id = Column(
        UUID(as_uuid=True),
        ForeignKey("reels.id", ondelete="SET NULL"),
        nullable=True
    )

    amount       = Column(Numeric(10, 2),          nullable=False)
    currency     = Column(String(3),               nullable=False, default="USD")
    earning_type = Column(SAEnum(EarningType),     nullable=False, default=EarningType.reels_play_bonus)
    status       = Column(SAEnum(EarningStatus),   nullable=False, default=EarningStatus.pending)
    period_start = Column(Date,    nullable=True)
    period_end   = Column(Date,    nullable=True)
    paid_at      = Column(DateTime, nullable=True)
    created_at   = Column(DateTime, default=datetime.utcnow)

    # relationships
    user = relationship("User", back_populates="earnings")
    reel = relationship("Reel", back_populates="earnings")