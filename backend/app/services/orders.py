import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import PurePosixPath

from fastapi import HTTPException, status
from sqlalchemy import and_, or_, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.audit_log import AuditLog
from app.models.order import Order, OrderItem, PaymentReceipt
from app.models.raffle import Raffle, RaffleNumber
from app.schemas.schemas import OrderCreate
from app.services.receipt_storage import delete_receipt_object, store_receipt
from app.services.draw_deadlines import draw_deadline_utc, stale_draw_order_ids


ALLOWED_RECEIPTS = {
    "image/jpeg": (".jpg", {".jpg", ".jpeg"}, lambda data: data.startswith(b"\xff\xd8\xff")),
    "image/png": (".png", {".png"}, lambda data: data.startswith(b"\x89PNG\r\n\x1a\n")),
    "image/webp": (".webp", {".webp"}, lambda data: len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"),
    "application/pdf": (".pdf", {".pdf"}, lambda data: data.startswith(b"%PDF-")),
}


def raffle_draw_deadline_utc() -> datetime:
    """Return exclusive midnight after the configured draw date in Colombia, as UTC."""
    return draw_deadline_utc(settings.RAFFLE_DRAW_DATE)


def hash_order_access_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _safe_original_filename(filename: str | None) -> str:
    name = PurePosixPath((filename or "comprobante").replace("\\", "/")).name
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip(" .")
    return (name or "comprobante")[:200]


def expire_stale_reservations(db: Session, raffle_id: int | None = None) -> list[int]:
    """Expire overdue public orders and release only the numbers they still own."""
    now = datetime.now(timezone.utc)
    # Authentication dependencies may already have opened a read-only transaction.
    # Finish it before this independently committed maintenance operation.
    if db.in_transaction():
        db.commit()
    with db.begin():
        # A changed setting does not migrate stored draw deadlines. Require the
        # controlled extension before any maintenance can release those holds.
        if stale_draw_order_ids(
            db, raffle_id, raffle_draw_deadline_utc(),
            settings.RESERVATION_EXPIRE_MINUTES, settings.PAYMENT_REVIEW_HOURS,
        ):
            raise HTTPException(status_code=409, detail={
                "code": "RAFFLE_DEADLINES_OUT_OF_SYNC",
                "message": "Los vencimientos de reservas requieren una actualización controlada.",
            })
        recovery_cutoff = now - timedelta(minutes=settings.ORDER_RECOVERY_GRACE_MINUTES)
        db.query(Order).filter(
            Order.public_token_hash.is_not(None),
            or_(
                and_(
                    Order.status == "EXPIRED",
                    Order.payment_review_expires_at.is_(None),
                    Order.expires_at.is_not(None),
                    Order.expires_at <= recovery_cutoff,
                ),
                and_(
                    Order.status.in_(("EXPIRED", "APPROVED", "REJECTED")),
                    Order.payment_review_expires_at.is_not(None),
                    Order.payment_review_expires_at <= recovery_cutoff,
                ),
            ),
        ).update({Order.public_token_hash: None}, synchronize_session=False)

        pending_payment = db.query(Order).filter(
            Order.status == "PENDING_PAYMENT",
            Order.expires_at.is_not(None),
            Order.expires_at <= now,
        )
        pending_reservations = db.query(Order).filter(
            Order.status == "RESERVATION",
            Order.expires_at.is_not(None),
            Order.expires_at <= now,
        )
        pending_review = db.query(Order).filter(
            Order.status == "PENDING_REVIEW",
            Order.payment_review_expires_at.is_not(None),
            Order.payment_review_expires_at <= now,
        )
        if raffle_id is not None:
            pending_payment = pending_payment.filter(Order.raffle_id == raffle_id)
            pending_reservations = pending_reservations.filter(Order.raffle_id == raffle_id)
            pending_review = pending_review.filter(Order.raffle_id == raffle_id)

        expired_orders = []
        candidates = [
            (order, Order.status == "PENDING_PAYMENT", Order.expires_at, "reservation_timeout")
            for order in pending_payment.order_by(Order.id).with_for_update().all()
        ]
        candidates.extend(
            (order, Order.status == "RESERVATION", Order.expires_at, "unpaid_reservation_deadline")
            for order in pending_reservations.order_by(Order.id).with_for_update().all()
        )
        candidates.extend(
            (order, Order.status == "PENDING_REVIEW", Order.payment_review_expires_at, "review_timeout")
            for order in pending_review.order_by(Order.id).with_for_update().all()
        )
        for order, expected_status, deadline, reason in candidates:
            changed = db.execute(
                update(Order)
                .where(Order.id == order.id, expected_status, deadline <= now)
                .values(status="EXPIRED")
                .execution_options(synchronize_session=False)
            )
            if changed.rowcount == 1:
                order.status = "EXPIRED"
                expired_orders.append((order, reason))
        if not expired_orders:
            return []

        order_ids = [order.id for order, _reason in expired_orders]
        numbers = (
            db.query(RaffleNumber)
            .filter(RaffleNumber.current_order_id.in_(order_ids), RaffleNumber.status == "RESERVED")
            .order_by(RaffleNumber.id)
            .with_for_update()
            .all()
        )
        for number in numbers:
            number.status = "AVAILABLE"
            number.reserved_until = None
            number.current_order_id = None

        for order, reason in expired_orders:
            db.add(
                AuditLog(
                    action="EXPIRE_ORDER",
                    entity_type="ORDER",
                    entity_id=order.id,
                    metadata_json={"reason": reason},
                )
            )
        return order_ids


def create_order(
    db: Session,
    order_in: OrderCreate,
    *,
    sale_type: str = "PUBLIC",
    created_by_admin_id: int | None = None,
    audit_action: str | None = None,
) -> tuple[Order, str]:
    expire_stale_reservations(db, settings.RAFFLE_ID)
    plain_token = secrets.token_urlsafe(32)

    try:
        with db.begin():
            raffle = db.query(Raffle).filter(Raffle.id == settings.RAFFLE_ID).first()
            if raffle is None:
                raise HTTPException(status_code=404, detail="Raffle not found")

            now = datetime.now(timezone.utc)
            draw_deadline = raffle_draw_deadline_utc()
            if now >= draw_deadline:
                raise HTTPException(status_code=409, detail="La venta de números terminó antes del sorteo.")

            requested_numbers = order_in.numbers
            if len(requested_numbers) != len(set(requested_numbers)):
                raise HTTPException(status_code=422, detail="Numbers must not contain duplicates")
            numbers = (
                db.query(RaffleNumber)
                .filter(
                    RaffleNumber.raffle_id == raffle.id,
                    RaffleNumber.number.in_(requested_numbers),
                )
                .order_by(RaffleNumber.id)
                .with_for_update()
                .all()
            )
            if len(numbers) != len(requested_numbers):
                raise HTTPException(status_code=422, detail="Some numbers do not exist")
            if any(number.status != "AVAILABLE" or number.current_order_id is not None for number in numbers):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="One or more selected numbers are no longer available",
                )

            if order_in.purchase_mode == "RESERVE":
                order_status = "RESERVATION"
                expires_at = draw_deadline
            else:
                order_status = "PENDING_PAYMENT"
                expires_at = min(
                    now + timedelta(minutes=settings.RESERVATION_EXPIRE_MINUTES),
                    draw_deadline,
                )
            order = Order(
                raffle_id=raffle.id,
                buyer_name=order_in.buyer_name,
                buyer_phone=order_in.buyer_phone,
                buyer_email=str(order_in.buyer_email) if order_in.buyer_email else None,
                status=order_status,
                total_amount=len(numbers) * raffle.price_per_number,
                expires_at=expires_at,
                public_token_hash=hash_order_access_token(plain_token),
                privacy_consent_at=now,
                privacy_policy_version="v1",
                sale_type=sale_type,
                created_by_admin_id=created_by_admin_id,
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
                    .values(status="RESERVED", reserved_until=expires_at, current_order_id=order.id)
                )
                if claimed.rowcount != 1:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="One or more selected numbers are no longer available",
                    )
                db.add(
                    OrderItem(
                        order_id=order.id,
                        raffle_number_id=number.id,
                        unit_price=raffle.price_per_number,
                    )
                )
            if audit_action is not None:
                db.add(
                    AuditLog(
                        admin_id=created_by_admin_id,
                        action=audit_action,
                        entity_type="ORDER",
                        entity_id=order.id,
                        metadata_json={
                            "numbers": [number.number for number in numbers],
                            "buyer_name": order.buyer_name,
                            "buyer_phone": order.buyer_phone,
                            "total_amount": order.total_amount,
                            "expires_at": expires_at.isoformat(),
                            "source": "ADMIN_PANEL",
                        },
                    )
                )
        db.refresh(order)
        return order, plain_token
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="One or more selected numbers are no longer available",
        ) from exc


def submit_receipt(
    db: Session,
    order_id: int,
    upload_token: str,
    filename: str | None,
    content_type: str | None,
    content: bytes,
) -> Order:
    expire_stale_reservations(db, settings.RAFFLE_ID)

    authenticated_order = (
        db.query(Order)
        .filter(Order.id == order_id, Order.raffle_id == settings.RAFFLE_ID)
        .first()
    )
    if authenticated_order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    if not upload_token or not authenticated_order.public_token_hash or not hmac.compare_digest(
        hash_order_access_token(upload_token), authenticated_order.public_token_hash
    ):
        raise HTTPException(status_code=401, detail="Invalid order access credential")
    if authenticated_order.status == "EXPIRED":
        authenticated_order.public_token_hash = None
        db.commit()
        raise HTTPException(status_code=410, detail="RESERVATION_EXPIRED")
    db.commit()

    if len(content) > settings.MAX_RECEIPT_SIZE_BYTES:
        size_mb = settings.MAX_RECEIPT_SIZE_BYTES / (1024 * 1024)
        raise HTTPException(status_code=413, detail=f"El comprobante supera el límite de {size_mb:g} MB")
    declared_type = (content_type or "").lower().strip()
    allowed_type = ALLOWED_RECEIPTS.get(declared_type)
    safe_name = _safe_original_filename(filename)
    supplied_extension = PurePosixPath(safe_name).suffix.casefold()
    if (
        allowed_type is None
        or supplied_extension not in allowed_type[1]
        or not allowed_type[2](content)
    ):
        raise HTTPException(status_code=415, detail="Sube un comprobante válido en formato JPEG, PNG, WEBP o PDF")

    extension = allowed_type[0]
    file_location: str | None = None

    try:
        with db.begin():
            order = (
                db.query(Order)
                .filter(Order.id == order_id, Order.raffle_id == settings.RAFFLE_ID)
                .with_for_update()
                .first()
            )
            if order is None:
                raise HTTPException(status_code=404, detail="Order not found")
            if not upload_token or not order.public_token_hash or not hmac.compare_digest(
                hash_order_access_token(upload_token), order.public_token_hash
            ):
                raise HTTPException(status_code=401, detail="Invalid order upload token")
            if order.status == "EXPIRED":
                order.public_token_hash = None
                db.flush()
                expired_order = True
            elif order.status not in {"PENDING_PAYMENT", "RESERVATION"}:
                raise HTTPException(status_code=409, detail="This order can no longer receive a receipt")
            else:
                expired_order = False
            now = datetime.now(timezone.utc)
            expires_at = order.expires_at
            if not expired_order and (expires_at is None or expires_at <= now):
                if expires_at is None:
                    raise HTTPException(status_code=409, detail="This order has no reservation expiry")
                order.status = "EXPIRED"
                order.public_token_hash = None
                expired_numbers = (
                    db.query(RaffleNumber)
                    .filter(RaffleNumber.current_order_id == order.id, RaffleNumber.status == "RESERVED")
                    .order_by(RaffleNumber.id)
                    .with_for_update()
                    .all()
                )
                for number in expired_numbers:
                    number.status = "AVAILABLE"
                    number.reserved_until = None
                    number.current_order_id = None
                db.add(
                    AuditLog(
                        action="EXPIRE_ORDER",
                        entity_type="ORDER",
                        entity_id=order.id,
                        metadata_json={"reason": "reservation_timeout"},
                    )
                )
                expired_order = True
            if not expired_order and order.receipt is not None:
                raise HTTPException(status_code=409, detail="A receipt has already been submitted")

            numbers = [] if expired_order else (
                db.query(RaffleNumber)
                .filter(RaffleNumber.current_order_id == order.id)
                .order_by(RaffleNumber.id)
                .with_for_update()
                .all()
            )
            order_items = [] if expired_order else db.query(OrderItem).filter(OrderItem.order_id == order.id).all()
            if not expired_order and (not order_items or len(numbers) != len(order_items) or any(
                number.status != "RESERVED" for number in numbers
            )):
                raise HTTPException(status_code=409, detail="The order no longer owns all its numbers")

            if not expired_order:
                order.payment_review_expires_at = min(
                    datetime.now(timezone.utc) + timedelta(hours=settings.PAYMENT_REVIEW_HOURS),
                    raffle_draw_deadline_utc(),
                )
                try:
                    file_location = store_receipt(content, extension)
                except Exception as exc:
                    raise HTTPException(status_code=503, detail="El almacenamiento de comprobantes no está disponible.") from exc
                receipt = PaymentReceipt(
                    order_id=order.id,
                    file_path=file_location,
                    original_filename=safe_name,
                    mime_type=declared_type,
                    file_size=len(content),
                )
                db.add(receipt)
                order.status = "PENDING_REVIEW"
                for number in numbers:
                    number.reserved_until = None

        if expired_order:
            raise HTTPException(status_code=410, detail="RESERVATION_EXPIRED")
        db.refresh(order)
        return order
    except IntegrityError as exc:
        db.rollback()
        if file_location:
            try:
                delete_receipt_object(file_location)
            except Exception:
                pass
        raise HTTPException(status_code=409, detail="A receipt has already been submitted") from exc
    except Exception:
        if file_location:
            try:
                delete_receipt_object(file_location)
            except Exception:
                pass
        raise


def _expire_overdue_review_order(db: Session, order: Order, now: datetime) -> bool:
    """Expire a review order while holding its row lock, closing the deadline race."""
    deadline = order.payment_review_expires_at
    if deadline is None or deadline > now:
        return False

    transitioned = db.execute(
        update(Order)
        .where(
            Order.id == order.id,
            Order.status == "PENDING_REVIEW",
            Order.payment_review_expires_at.is_not(None),
            Order.payment_review_expires_at <= now,
        )
        .values(status="EXPIRED")
    )
    if transitioned.rowcount != 1:
        raise HTTPException(status_code=409, detail="Order has already been reviewed")

    order.status = "EXPIRED"
    numbers = (
        db.query(RaffleNumber)
        .filter(RaffleNumber.current_order_id == order.id, RaffleNumber.status == "RESERVED")
        .order_by(RaffleNumber.id)
        .with_for_update()
        .all()
    )
    for number in numbers:
        number.status = "AVAILABLE"
        number.reserved_until = None
        number.current_order_id = None

    db.add(
        AuditLog(
            action="EXPIRE_ORDER",
            entity_type="ORDER",
            entity_id=order.id,
            metadata_json={"reason": "review_timeout"},
        )
    )
    return True


def approve_order(db: Session, order_id: int, admin_id: int) -> Order:
    expire_stale_reservations(db, settings.RAFFLE_ID)
    if db.in_transaction():
        db.commit()
    review_expired = False
    with db.begin():
        order = (
            db.query(Order)
            .filter(Order.id == order_id, Order.raffle_id == settings.RAFFLE_ID)
            .with_for_update()
            .first()
        )
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found")
        if order.status != "PENDING_REVIEW" or order.receipt is None:
            raise HTTPException(status_code=409, detail="Order is not awaiting payment review")

        now = datetime.now(timezone.utc)
        if order.payment_review_expires_at is None:
            raise HTTPException(status_code=409, detail="This order has no payment review deadline")
        review_expired = _expire_overdue_review_order(db, order, now)
        if not review_expired:
            transitioned = db.execute(
                update(Order)
                .where(
                    Order.id == order.id,
                    Order.status == "PENDING_REVIEW",
                    Order.payment_review_expires_at > now,
                )
                .values(status="APPROVED")
            )
            if transitioned.rowcount != 1:
                raise HTTPException(status_code=409, detail="Order has already been reviewed")
            order.status = "APPROVED"

            items = db.query(OrderItem).filter(OrderItem.order_id == order.id).all()
            number_ids = [item.raffle_number_id for item in items]
            numbers = (
                db.query(RaffleNumber)
                .filter(RaffleNumber.id.in_(number_ids))
                .order_by(RaffleNumber.id)
                .with_for_update()
                .all()
            )
            if not items or len(numbers) != len(items) or any(
                number.current_order_id != order.id or number.status != "RESERVED" for number in numbers
            ):
                raise HTTPException(status_code=409, detail="The order no longer owns all its numbers")

            for number in numbers:
                number.status = "SOLD"
                number.reserved_until = None

            order.receipt.status = "REVIEWED"
            order.receipt.reviewed_at = now
            order.receipt.reviewed_by = admin_id
            db.add(AuditLog(admin_id=admin_id, action="APPROVE_ORDER", entity_type="ORDER", entity_id=order.id))
    if review_expired:
        raise HTTPException(status_code=409, detail="The payment review period has expired")
    db.refresh(order)
    return order


def reject_order(db: Session, order_id: int, admin_id: int) -> Order:
    expire_stale_reservations(db, settings.RAFFLE_ID)
    if db.in_transaction():
        db.commit()
    review_expired = False
    with db.begin():
        order = (
            db.query(Order)
            .filter(Order.id == order_id, Order.raffle_id == settings.RAFFLE_ID)
            .with_for_update()
            .first()
        )
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found")
        if order.status != "PENDING_REVIEW" or order.receipt is None:
            raise HTTPException(status_code=409, detail="Order is not awaiting payment review")

        now = datetime.now(timezone.utc)
        if order.payment_review_expires_at is None:
            raise HTTPException(status_code=409, detail="This order has no payment review deadline")
        review_expired = _expire_overdue_review_order(db, order, now)
        if not review_expired:
            transitioned = db.execute(
                update(Order)
                .where(
                    Order.id == order.id,
                    Order.status == "PENDING_REVIEW",
                    Order.payment_review_expires_at > now,
                )
                .values(status="REJECTED")
            )
            if transitioned.rowcount != 1:
                raise HTTPException(status_code=409, detail="Order has already been reviewed")
            order.status = "REJECTED"

            items = db.query(OrderItem).filter(OrderItem.order_id == order.id).all()
            number_ids = [item.raffle_number_id for item in items]
            numbers = (
                db.query(RaffleNumber)
                .filter(RaffleNumber.id.in_(number_ids))
                .order_by(RaffleNumber.id)
                .with_for_update()
                .all()
            )
            if not items or len(numbers) != len(items) or any(
                number.current_order_id != order.id or number.status != "RESERVED" for number in numbers
            ):
                raise HTTPException(status_code=409, detail="The order no longer owns all its numbers")

            for number in numbers:
                number.status = "AVAILABLE"
                number.reserved_until = None
                number.current_order_id = None

            order.receipt.status = "REVIEWED"
            order.receipt.reviewed_at = now
            order.receipt.reviewed_by = admin_id
            db.add(AuditLog(admin_id=admin_id, action="REJECT_ORDER", entity_type="ORDER", entity_id=order.id))
    if review_expired:
        raise HTTPException(status_code=409, detail="The payment review period has expired")
    db.refresh(order)
    return order
