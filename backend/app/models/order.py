from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy import CheckConstraint, Index, String, Integer, ForeignKey, UniqueConstraint
from datetime import datetime, timezone
from secrets import choice
from app.db.base import Base
from app.db.types import UTCDateTime
from app.models.raffle import Raffle, RaffleNumber


_PUBLIC_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generate_public_ticket_code() -> str:
    return "RS-" + "".join(choice(_PUBLIC_CODE_ALPHABET) for _ in range(16))

class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    public_code: Mapped[str] = mapped_column(String(19), nullable=False, default=generate_public_ticket_code)
    raffle_id: Mapped[int] = mapped_column(ForeignKey("raffles.id"), nullable=False)
    buyer_name: Mapped[str] = mapped_column(String, nullable=False)
    buyer_phone: Mapped[str] = mapped_column(String, nullable=False)
    buyer_email: Mapped[str | None] = mapped_column(String, nullable=True)
    
    status: Mapped[str] = mapped_column(String, default="PENDING_PAYMENT", nullable=False)
    total_amount: Mapped[int] = mapped_column(Integer, nullable=False)
    
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    payment_review_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    public_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    privacy_consent_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    privacy_policy_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    sale_type: Mapped[str] = mapped_column(String(16), nullable=False, default="PUBLIC")
    payment_method: Mapped[str] = mapped_column(String(16), nullable=False, default="DAVIPLATA")
    created_by_admin_id: Mapped[int | None] = mapped_column(ForeignKey("admin_users.id"), nullable=True)

    items: Mapped[list["OrderItem"]] = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")
    receipt: Mapped["PaymentReceipt"] = relationship("PaymentReceipt", back_populates="order", uselist=False, cascade="all, delete-orphan")
    claimed_numbers: Mapped[list[RaffleNumber]] = relationship(
        "RaffleNumber", foreign_keys="RaffleNumber.current_order_id", back_populates="active_order"
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING_PAYMENT', 'RESERVATION', 'PENDING_REVIEW', 'APPROVED', 'REJECTED', 'EXPIRED', 'CANCELLED')",
            name="ck_order_status",
        ),
        CheckConstraint("sale_type IN ('PUBLIC', 'MANUAL')", name="ck_order_sale_type"),
        CheckConstraint("payment_method IN ('DAVIPLATA', 'CASH')", name="ck_order_payment_method"),
        Index("ix_orders_raffle_status_expiry", "raffle_id", "status", "expires_at"),
        Index("ix_orders_raffle_status_review_expiry", "raffle_id", "status", "payment_review_expires_at"),
        Index("ix_orders_public_code", "public_code", unique=True),
    )


class OrderItem(Base):
    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), nullable=False)
    raffle_number_id: Mapped[int] = mapped_column(ForeignKey("raffle_numbers.id"), nullable=False)
    unit_price: Mapped[int] = mapped_column(Integer, nullable=False)

    order: Mapped["Order"] = relationship("Order", back_populates="items")
    raffle_number: Mapped["RaffleNumber"] = relationship("RaffleNumber")

    __table_args__ = (
        UniqueConstraint("order_id", "raffle_number_id", name="uix_order_item_number"),
    )


class PaymentReceipt(Base):
    __tablename__ = "payment_receipts"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), unique=True, nullable=False)
    file_path: Mapped[str] = mapped_column(String, nullable=False)
    original_filename: Mapped[str] = mapped_column(String, nullable=False)
    mime_type: Mapped[str] = mapped_column(String, nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    
    status: Mapped[str] = mapped_column(String, default="PENDING") # PENDING, REVIEWED
    
    uploaded_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=lambda: datetime.now(timezone.utc))
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("admin_users.id"), nullable=True)

    order: Mapped["Order"] = relationship("Order", back_populates="receipt")
