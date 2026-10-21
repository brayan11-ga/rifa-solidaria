from datetime import datetime

from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import UTCDateTime


class RaffleDrawDeadlineAdjustment(Base):
    __tablename__ = "raffle_draw_deadline_adjustments"

    order_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    status_at_adjustment: Mapped[str] = mapped_column(String(32), nullable=False)
    deadline_column: Mapped[str] = mapped_column(String(32), nullable=False)
    previous_deadline: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    new_deadline: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    adjusted_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
