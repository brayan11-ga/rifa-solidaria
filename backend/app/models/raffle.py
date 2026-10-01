from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy import CheckConstraint, String, Integer, DateTime, UniqueConstraint, ForeignKey
from datetime import datetime, timezone
from app.db.base import Base

class Raffle(Base):
    __tablename__ = "raffles"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str | None] = mapped_column(String, nullable=True)
    price_per_number: Mapped[int] = mapped_column(Integer, nullable=False)
    
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    numbers: Mapped[list["RaffleNumber"]] = relationship("RaffleNumber", back_populates="raffle", cascade="all, delete-orphan")

class RaffleNumber(Base):
    __tablename__ = "raffle_numbers"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    raffle_id: Mapped[int] = mapped_column(ForeignKey("raffles.id"), nullable=False)
    number: Mapped[str] = mapped_column(String(10), nullable=False)
    status: Mapped[str] = mapped_column(String, default="AVAILABLE", nullable=False)
    reserved_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    current_order_id: Mapped[int | None] = mapped_column(
        ForeignKey("orders.id", ondelete="SET NULL"), nullable=True, index=True
    )

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    raffle: Mapped["Raffle"] = relationship("Raffle", back_populates="numbers")
    active_order: Mapped["Order | None"] = relationship(
        "Order", foreign_keys=[current_order_id], back_populates="claimed_numbers"
    )

    __table_args__ = (
        UniqueConstraint('raffle_id', 'number', name='uix_raffle_number'),
        CheckConstraint("status IN ('AVAILABLE', 'RESERVED', 'SOLD')", name="ck_raffle_number_status"),
    )
