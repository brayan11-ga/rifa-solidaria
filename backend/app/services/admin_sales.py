from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.audit_log import AuditLog
from app.models.order import Order, OrderItem
from app.models.raffle import Raffle, RaffleNumber
from app.schemas.schemas import ManualSaleCreate
from app.services.orders import expire_stale_reservations, raffle_draw_deadline_utc


def create_manual_sale(db: Session, sale: ManualSaleCreate, admin_id: int) -> Order:
    expire_stale_reservations(db, settings.RAFFLE_ID)
    try:
        with db.begin():
            if datetime.now(timezone.utc) >= raffle_draw_deadline_utc():
                raise HTTPException(status_code=409, detail="La venta de números terminó antes del sorteo.")
            raffle = db.query(Raffle).filter(Raffle.id == settings.RAFFLE_ID).first()
            if raffle is None:
                raise HTTPException(status_code=404, detail="No se encontró la rifa.")

            numbers = (
                db.query(RaffleNumber)
                .filter(RaffleNumber.raffle_id == raffle.id, RaffleNumber.number.in_(sale.numbers))
                .order_by(RaffleNumber.id)
                .with_for_update()
                .all()
            )
            if len(numbers) != len(sale.numbers):
                raise HTTPException(status_code=422, detail="Uno o más números no existen.")
            if any(number.status != "AVAILABLE" or number.current_order_id is not None for number in numbers):
                raise HTTPException(status_code=409, detail="Uno o más números ya no están disponibles.")

            order = Order(
                raffle_id=raffle.id,
                buyer_name=sale.buyer_name,
                buyer_phone=sale.buyer_phone,
                buyer_email=str(sale.buyer_email) if sale.buyer_email else None,
                status="APPROVED",
                total_amount=len(numbers) * raffle.price_per_number,
                expires_at=None,
                public_token_hash=None,
                sale_type="MANUAL",
                payment_method=sale.payment_method,
                created_by_admin_id=admin_id,
            )
            db.add(order)
            db.flush()

            for number in numbers:
                claimed = db.execute(
                    update(RaffleNumber)
                    .where(
                        RaffleNumber.id == number.id,
                        RaffleNumber.status == "AVAILABLE",
                        RaffleNumber.current_order_id.is_(None),
                    )
                    .values(status="SOLD", reserved_until=None, current_order_id=order.id)
                )
                if claimed.rowcount != 1:
                    raise HTTPException(status_code=409, detail="Uno o más números ya no están disponibles.")
                db.add(OrderItem(order_id=order.id, raffle_number_id=number.id, unit_price=raffle.price_per_number))

            db.add(
                AuditLog(
                    admin_id=admin_id,
                    action="MANUAL_SALE",
                    entity_type="ORDER",
                    entity_id=order.id,
                    metadata_json={
                        "numbers": sorted(sale.numbers),
                        "payment_method": sale.payment_method,
                        "total_amount": order.total_amount,
                    },
                )
            )
        db.refresh(order)
        return order
    except HTTPException:
        raise
