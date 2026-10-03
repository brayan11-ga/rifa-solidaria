import secrets
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.limits import MAX_ORDER_NUMBERS
from app.models.audit_log import AuditLog
from app.models.order import Order, OrderItem
from app.models.raffle import Raffle, RaffleNumber
from app.schemas.schemas import AdminOrderBuyerUpdate, AdminReservationCreate
from app.services.orders import create_order, expire_stale_reservations, hash_order_access_token


_EDITABLE_BUYER_STATUSES = {"RESERVATION", "PENDING_PAYMENT", "PENDING_REVIEW", "APPROVED"}
_EDITABLE_NUMBER_STATUSES = {"RESERVATION", "PENDING_PAYMENT"}


def create_admin_reservation(
    db: Session,
    reservation: AdminReservationCreate,
    admin_id: int,
) -> tuple[Order, str]:
    return create_order(
        db,
        reservation,
        sale_type="MANUAL",
        created_by_admin_id=admin_id,
        audit_action="ADMIN_RESERVATION",
    )


def _authorize_order_management(order: Order, admin_id: int, admin_role: str) -> None:
    if admin_role == "SUPER_ADMIN":
        return
    if (
        admin_role == "ADMIN"
        and order.status == "RESERVATION"
        and order.sale_type == "MANUAL"
        and order.created_by_admin_id == admin_id
        and order.receipt is None
    ):
        return
    raise HTTPException(status_code=403, detail="No tienes permiso para modificar esta orden.")


def issue_admin_reservation_recovery_link(
    db: Session,
    order_id: int,
    admin_id: int,
    admin_role: str,
) -> tuple[Order, str]:
    expire_stale_reservations(db, settings.RAFFLE_ID)
    token = secrets.token_urlsafe(32)
    with db.begin():
        order = (
            db.query(Order)
            .filter(Order.id == order_id, Order.raffle_id == settings.RAFFLE_ID)
            .with_for_update()
            .first()
        )
        if order is None:
            raise HTTPException(status_code=404, detail="No se encontró la orden.")
        _authorize_order_management(order, admin_id, admin_role)
        if order.status != "RESERVATION" or order.sale_type != "MANUAL" or order.receipt is not None:
            raise HTTPException(status_code=409, detail="Solo se puede generar un enlace para un apartado administrativo activo.")
        now = datetime.now(timezone.utc)
        expires_at = order.expires_at
        if expires_at is None or (expires_at.replace(tzinfo=timezone.utc) if expires_at.tzinfo is None else expires_at) <= now:
            raise HTTPException(status_code=410, detail="El apartado ya venció.")

        order.public_token_hash = hash_order_access_token(token)
        db.add(
            AuditLog(
                admin_id=admin_id,
                action="ADMIN_RESERVATION_LINK_ROTATED",
                entity_type="ORDER",
                entity_id=order.id,
                metadata_json={"previous_link_invalidated": True},
            )
        )
    db.refresh(order)
    return order, token


def update_order_buyer(
    db: Session,
    order_id: int,
    body: AdminOrderBuyerUpdate,
    admin_id: int,
    admin_role: str,
) -> Order:
    expire_stale_reservations(db, settings.RAFFLE_ID)
    with db.begin():
        order = (
            db.query(Order)
            .filter(Order.id == order_id, Order.raffle_id == settings.RAFFLE_ID)
            .with_for_update()
            .first()
        )
        if order is None:
            raise HTTPException(status_code=404, detail="No se encontró la orden.")
        _authorize_order_management(order, admin_id, admin_role)
        if order.status not in _EDITABLE_BUYER_STATUSES:
            raise HTTPException(status_code=409, detail="No se pueden corregir los datos de una orden cerrada.")

        updates = {
            "buyer_name": body.buyer_name,
            "buyer_phone": body.buyer_phone,
            "buyer_email": str(body.buyer_email) if body.buyer_email else None,
        }
        changed_fields = [field for field, value in updates.items() if getattr(order, field) != value]
        if not changed_fields:
            raise HTTPException(status_code=422, detail="No hay cambios para guardar.")

        for field, value in updates.items():
            setattr(order, field, value)
        db.add(
            AuditLog(
                admin_id=admin_id,
                action="ADMIN_ORDER_BUYER_UPDATED",
                entity_type="ORDER",
                entity_id=order.id,
                metadata_json={"changed_fields": changed_fields, "reason": body.reason},
            )
        )
    db.refresh(order)
    return order


def update_order_numbers(
    db: Session,
    order_id: int,
    requested_numbers: list[str],
    reason: str,
    admin_id: int,
    admin_role: str,
) -> Order:
    expire_stale_reservations(db, settings.RAFFLE_ID)
    try:
        with db.begin():
            order = (
                db.query(Order)
                .filter(Order.id == order_id, Order.raffle_id == settings.RAFFLE_ID)
                .with_for_update()
                .first()
            )
            if order is None:
                raise HTTPException(status_code=404, detail="No se encontró la orden.")
            _authorize_order_management(order, admin_id, admin_role)

            if order.status in _EDITABLE_NUMBER_STATUSES and order.receipt is None:
                expected_number_status = "RESERVED"
                max_numbers = MAX_ORDER_NUMBERS
            elif order.status == "APPROVED" and order.sale_type == "MANUAL" and order.receipt is None:
                expected_number_status = "SOLD"
                max_numbers = 900
            else:
                raise HTTPException(
                    status_code=409,
                    detail="Los números solo se pueden cambiar en una reserva activa o en una venta manual aprobada sin comprobante.",
                )

            if len(requested_numbers) > max_numbers:
                raise HTTPException(
                    status_code=422,
                    detail=f"Esta orden admite como máximo {max_numbers} números.",
                )
            if len(requested_numbers) != len(set(requested_numbers)):
                raise HTTPException(status_code=422, detail="No se permiten números repetidos.")

            items = db.query(OrderItem).filter(OrderItem.order_id == order.id).all()
            old_number_ids = {item.raffle_number_id for item in items}
            all_order_numbers = (
                db.query(RaffleNumber)
                .filter(RaffleNumber.current_order_id == order.id, RaffleNumber.raffle_id == order.raffle_id)
                .order_by(RaffleNumber.id)
                .with_for_update()
                .all()
            )
            if not items or {number.id for number in all_order_numbers} != old_number_ids:
                raise HTTPException(status_code=409, detail="La relación actual entre orden y números no es consistente.")
            if any(
                number.status != expected_number_status
                for number in all_order_numbers
            ):
                raise HTTPException(status_code=409, detail="El estado actual de los números no permite editarlos.")

            requested_rows = (
                db.query(RaffleNumber)
                .filter(
                    RaffleNumber.raffle_id == order.raffle_id,
                    RaffleNumber.number.in_(requested_numbers),
                )
                .order_by(RaffleNumber.id)
                .with_for_update()
                .all()
            )
            if len(requested_rows) != len(requested_numbers):
                raise HTTPException(status_code=422, detail="Uno o más números no existen.")
            old_by_value = {number.number: number for number in all_order_numbers}
            for number in requested_rows:
                if number.number in old_by_value:
                    continue
                if number.status != "AVAILABLE" or number.current_order_id is not None:
                    raise HTTPException(status_code=409, detail="Uno o más números ya no están disponibles.")

            old_values = sorted(old_by_value)
            new_values = sorted(requested_numbers)
            if old_values == new_values:
                raise HTTPException(status_code=422, detail="Los números seleccionados no cambiaron.")

            new_set = set(requested_numbers)
            for number in all_order_numbers:
                if number.number in new_set:
                    continue
                released = db.execute(
                    update(RaffleNumber)
                    .where(
                        RaffleNumber.id == number.id,
                        RaffleNumber.current_order_id == order.id,
                        RaffleNumber.status == expected_number_status,
                    )
                    .values(status="AVAILABLE", reserved_until=None, current_order_id=None)
                )
                if released.rowcount != 1:
                    raise HTTPException(status_code=409, detail="No se pudo liberar uno de los números anteriores.")

            target_status = "RESERVED" if expected_number_status == "RESERVED" else "SOLD"
            for number in requested_rows:
                if number.number in old_by_value:
                    continue
                claimed = db.execute(
                    update(RaffleNumber)
                    .where(
                        RaffleNumber.id == number.id,
                        RaffleNumber.status == "AVAILABLE",
                        RaffleNumber.current_order_id.is_(None),
                    )
                    .values(
                        status=target_status,
                        reserved_until=order.expires_at if target_status == "RESERVED" else None,
                        current_order_id=order.id,
                    )
                )
                if claimed.rowcount != 1:
                    raise HTTPException(status_code=409, detail="Uno o más números ya no están disponibles.")

            requested_ids = {number.id for number in requested_rows}
            for item in items:
                if item.raffle_number_id not in requested_ids:
                    db.delete(item)
            existing_item_ids = old_number_ids & requested_ids
            raffle = db.query(Raffle).filter(Raffle.id == order.raffle_id).first()
            if raffle is None:
                raise HTTPException(status_code=404, detail="No se encontró la rifa.")
            for number in requested_rows:
                if number.id not in existing_item_ids:
                    db.add(OrderItem(order_id=order.id, raffle_number_id=number.id, unit_price=raffle.price_per_number))
            order.total_amount = len(requested_rows) * raffle.price_per_number
            db.add(
                AuditLog(
                    admin_id=admin_id,
                    action="ADMIN_ORDER_NUMBERS_UPDATED",
                    entity_type="ORDER",
                    entity_id=order.id,
                    metadata_json={
                        "old_numbers": old_values,
                        "new_numbers": new_values,
                        "reason": reason,
                    },
                )
            )
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="No se pudieron cambiar los números; la orden no fue modificada.") from exc
    db.refresh(order)
    db.expire(order, ["items"])
    return order


def cancel_order(
    db: Session,
    order_id: int,
    reason: str,
    confirmation: str | None,
    admin_id: int,
    admin_role: str,
) -> Order:
    expire_stale_reservations(db, settings.RAFFLE_ID)
    with db.begin():
        order = (
            db.query(Order)
            .filter(Order.id == order_id, Order.raffle_id == settings.RAFFLE_ID)
            .with_for_update()
            .first()
        )
        if order is None:
            raise HTTPException(status_code=404, detail="No se encontró la orden.")
        _authorize_order_management(order, admin_id, admin_role)

        if order.status in _EDITABLE_NUMBER_STATUSES and order.receipt is None:
            expected_number_status = "RESERVED"
        elif order.status == "APPROVED" and order.sale_type == "MANUAL" and order.receipt is None:
            if confirmation != "CANCELAR":
                raise HTTPException(status_code=422, detail="Escribe CANCELAR para anular una venta manual aprobada.")
            expected_number_status = "SOLD"
        else:
            raise HTTPException(
                status_code=409,
                detail="Solo se pueden cancelar reservas activas o ventas manuales aprobadas. Las órdenes con comprobante deben revisarse mediante el flujo de pago.",
            )

        numbers = (
            db.query(RaffleNumber)
            .filter(RaffleNumber.current_order_id == order.id, RaffleNumber.raffle_id == order.raffle_id)
            .order_by(RaffleNumber.id)
            .with_for_update()
            .all()
        )
        item_ids = {item.raffle_number_id for item in db.query(OrderItem).filter(OrderItem.order_id == order.id).all()}
        if not numbers or {number.id for number in numbers} != item_ids or any(
            number.status != expected_number_status for number in numbers
        ):
            raise HTTPException(status_code=409, detail="La orden ya no controla todos sus números.")

        previous_status = order.status
        released_numbers = []
        for number in numbers:
            released = db.execute(
                update(RaffleNumber)
                .where(
                    RaffleNumber.id == number.id,
                    RaffleNumber.current_order_id == order.id,
                    RaffleNumber.status == expected_number_status,
                )
                .values(status="AVAILABLE", reserved_until=None, current_order_id=None)
            )
            if released.rowcount != 1:
                raise HTTPException(status_code=409, detail="No se pudo liberar uno de los números de la orden.")
            released_numbers.append(number.number)

        changed = db.execute(
            update(Order)
            .where(Order.id == order.id, Order.status == previous_status)
            .values(status="CANCELLED", public_token_hash=None)
        )
        if changed.rowcount != 1:
            raise HTTPException(status_code=409, detail="La orden cambió mientras se procesaba la cancelación.")
        order.status = "CANCELLED"
        order.public_token_hash = None
        db.add(
            AuditLog(
                admin_id=admin_id,
                action="ADMIN_ORDER_CANCELLED",
                entity_type="ORDER",
                entity_id=order.id,
                metadata_json={
                    "previous_status": previous_status,
                    "sale_type": order.sale_type,
                    "numbers_released": sorted(released_numbers),
                    "reason": reason,
                },
            )
        )
    db.refresh(order)
    return order
