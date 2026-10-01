import hashlib
import hmac
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import PurePosixPath

from fastapi import HTTPException, status
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.audit_log import AuditLog
from app.models.order import Order, OrderItem, PaymentReceipt
from app.models.raffle import Raffle, RaffleNumber
from app.schemas.schemas import OrderCreate
from app.services.receipt_storage import delete_receipt_object, store_receipt


ALLOWED_RECEIPTS = {
    "image/jpeg": (".jpg", {".jpg", ".jpeg"}, lambda data: data.startswith(b"\xff\xd8\xff")),
    "image/png": (".png", {".png"}, lambda data: data.startswith(b"\x89PNG\r\n\x1a\n")),
    "application/pdf": (".pdf", {".pdf"}, lambda data: data.startswith(b"%PDF-")),
}


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _safe_original_filename(filename: str | None) -> str:
    name = PurePosixPath((filename or "comprobante").replace("\\", "/")).name
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip(" .")
    return (name or "comprobante")[:200]


def expire_stale_reservations(db: Session, raffle_id: int | None = None) -> list[int]:
    """Expire unpaid orders and release only the numbers they still own."""
    now = datetime.now(timezone.utc)
    # Authentication dependencies may already have opened a read-only transaction.
    # Finish it before this independently committed maintenance operation.
    if db.in_transaction():
        db.commit()
    with db.begin():
        query = db.query(Order).filter(
            Order.status == "PENDING_PAYMENT",
            Order.expires_at.is_not(None),
            Order.expires_at <= now,
        )
        if raffle_id is not None:
            query = query.filter(Order.raffle_id == raffle_id)
        candidates = query.order_by(Order.id).with_for_update().all()
        if not candidates:
            return []

        expired_orders = []
        for order in candidates:
            changed = db.execute(
                update(Order)
                .where(
                    Order.id == order.id,
                    Order.status == "PENDING_PAYMENT",
                    Order.expires_at <= now,
                )
                .values(status="EXPIRED")
                .execution_options(synchronize_session=False)
            )
            if changed.rowcount == 1:
                order.status = "EXPIRED"
                expired_orders.append(order)
        if not expired_orders:
            return []

        order_ids = [order.id for order in expired_orders]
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

        for order in expired_orders:
            db.add(
                AuditLog(
                    action="EXPIRE_ORDER",
                    entity_type="ORDER",
                    entity_id=order.id,
                    metadata_json={"reason": "reservation_timeout"},
                )
            )
        return order_ids


def create_order(db: Session, order_in: OrderCreate) -> tuple[Order, str]:
    expire_stale_reservations(db, settings.RAFFLE_ID)
    plain_token = uuid.uuid4().hex + uuid.uuid4().hex

    try:
        with db.begin():
            raffle = db.query(Raffle).filter(Raffle.id == settings.RAFFLE_ID).first()
            if raffle is None:
                raise HTTPException(status_code=404, detail="Raffle not found")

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

            now = datetime.now(timezone.utc)
            expires_at = now + timedelta(minutes=settings.RESERVATION_EXPIRE_MINUTES)
            order = Order(
                raffle_id=raffle.id,
                buyer_name=order_in.buyer_name,
                buyer_phone=order_in.buyer_phone,
                buyer_email=str(order_in.buyer_email) if order_in.buyer_email else None,
                status="PENDING_PAYMENT",
                total_amount=len(numbers) * raffle.price_per_number,
                expires_at=expires_at,
                public_token_hash=_token_hash(plain_token),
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

    if len(content) > settings.MAX_RECEIPT_SIZE_BYTES:
        size_mb = settings.MAX_RECEIPT_SIZE_BYTES / (1024 * 1024)
        raise HTTPException(status_code=413, detail=f"The receipt exceeds the {size_mb:g} MB limit")
    declared_type = (content_type or "").lower().strip()
    allowed_type = ALLOWED_RECEIPTS.get(declared_type)
    safe_name = _safe_original_filename(filename)
    supplied_extension = PurePosixPath(safe_name).suffix.casefold()
    if (
        allowed_type is None
        or supplied_extension not in allowed_type[1]
        or not allowed_type[2](content)
    ):
        raise HTTPException(status_code=415, detail="Upload a valid JPEG, PNG, or PDF receipt")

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
                _token_hash(upload_token), order.public_token_hash
            ):
                raise HTTPException(status_code=401, detail="Invalid order upload token")
            if order.status != "PENDING_PAYMENT":
                raise HTTPException(status_code=409, detail="This order can no longer receive a receipt")
            now = datetime.now(timezone.utc)
            expires_at = order.expires_at
            if expires_at is not None and expires_at.tzinfo is None:
                # SQLite drops timezone metadata; stored application timestamps are UTC.
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            if expires_at is None or expires_at <= now:
                raise HTTPException(status_code=409, detail="The reservation has expired")
            if order.receipt is not None:
                raise HTTPException(status_code=409, detail="A receipt has already been submitted")

            numbers = (
                db.query(RaffleNumber)
                .filter(RaffleNumber.current_order_id == order.id)
                .order_by(RaffleNumber.id)
                .with_for_update()
                .all()
            )
            order_items = db.query(OrderItem).filter(OrderItem.order_id == order.id).all()
            if not order_items or len(numbers) != len(order_items) or any(
                number.status != "RESERVED" for number in numbers
            ):
                raise HTTPException(status_code=409, detail="The order no longer owns all its numbers")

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
            order.public_token_hash = None
            for number in numbers:
                number.reserved_until = None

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


def approve_order(db: Session, order_id: int, admin_id: int) -> Order:
    if db.in_transaction():
        db.commit()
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

        transitioned = db.execute(
            update(Order)
            .where(Order.id == order.id, Order.status == "PENDING_REVIEW")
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
        order.receipt.reviewed_at = datetime.now(timezone.utc)
        order.receipt.reviewed_by = admin_id
        db.add(AuditLog(admin_id=admin_id, action="APPROVE_ORDER", entity_type="ORDER", entity_id=order.id))
    db.refresh(order)
    return order


def reject_order(db: Session, order_id: int, admin_id: int) -> Order:
    if db.in_transaction():
        db.commit()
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

        transitioned = db.execute(
            update(Order)
            .where(Order.id == order.id, Order.status == "PENDING_REVIEW")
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
        order.receipt.reviewed_at = datetime.now(timezone.utc)
        order.receipt.reviewed_by = admin_id
        db.add(AuditLog(admin_id=admin_id, action="REJECT_ORDER", entity_type="ORDER", entity_id=order.id))
    db.refresh(order)
    return order
