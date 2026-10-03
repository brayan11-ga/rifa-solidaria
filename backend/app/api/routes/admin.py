from datetime import datetime, timezone
from pathlib import Path
import re
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse
from fastapi.responses import Response
from sqlalchemy import case, cast, func, or_, String
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.dependencies import get_current_admin_user, require_super_admin
from app.core.security import get_password_hash
from app.db.session import get_db
from app.models.admin_session import AdminSession
from app.models.admin_user import AdminUser
from app.models.audit_log import AuditLog
from app.models.order import Order, OrderItem, PaymentReceipt
from app.models.raffle import RaffleNumber
from app.schemas.schemas import (
    AdminAuditLogResponse,
    AdminDashboardStats,
    AdminOrderBuyerUpdate,
    AdminOrderCancel,
    AdminOrderNumbersUpdate,
    AdminOrderSearchResult,
    AdminReservationCreate,
    AdminReservationCreateResponse,
    AdminReservationRecoveryLinkResponse,
    AdminUserCreate,
    AdminUserResponse,
    AdminUserStatusUpdate,
    ManualSaleCreate,
    OrderDetailResponse,
    OrderResponse,
    OrderStatus,
    PurchaseItemResponse,
    ReceiptResponse,
    RecentActivityResponse,
)
from app.services.admin_sales import create_manual_sale
from app.services.admin_orders import (
    cancel_order,
    create_admin_reservation,
    issue_admin_reservation_recovery_link,
    update_order_buyer,
    update_order_numbers,
)
from app.services.orders import approve_order, expire_stale_reservations, reject_order
from app.services.receipt_storage import read_receipt_object


router = APIRouter()


def _order_detail(order: Order) -> OrderDetailResponse:
    receipt = order.receipt
    return OrderDetailResponse(
        id=order.id,
        public_code=order.public_code,
        server_time=datetime.now(timezone.utc),
        buyer_name=order.buyer_name,
        buyer_phone=order.buyer_phone,
        buyer_email=order.buyer_email,
        status=order.status,
        total_amount=order.total_amount,
        created_at=order.created_at,
        expires_at=order.expires_at,
        payment_review_expires_at=order.payment_review_expires_at,
        sale_type=order.sale_type,
        payment_method=order.payment_method,
        created_by_admin_id=order.created_by_admin_id,
        items=[
            PurchaseItemResponse(number=item.raffle_number.number, unit_price=item.unit_price)
            for item in order.items
        ],
        receipt=(
            ReceiptResponse(
                id=receipt.id,
                filename=receipt.original_filename,
                url=f"/admin/receipts/{receipt.id}/download",
                mime_type=receipt.mime_type,
            )
            if receipt
            else None
        ),
    )


def _activity_response(log: AuditLog, admin_name: str | None) -> RecentActivityResponse:
    return RecentActivityResponse(
        id=log.id,
        action=log.action,
        entity_type=log.entity_type,
        entity_id=log.entity_id,
        admin_name=admin_name,
        created_at=log.created_at,
    )


@router.get("/dashboard", response_model=AdminDashboardStats)
def get_dashboard_stats(
    db: Session = Depends(get_db),
    current_user: AdminUser = Depends(get_current_admin_user),
):
    expire_stale_reservations(db, settings.RAFFLE_ID)
    raffle_numbers = RaffleNumber.raffle_id == settings.RAFFLE_ID
    total_numbers = db.query(func.count(RaffleNumber.id)).filter(raffle_numbers).scalar() or 0
    available_numbers = (
        db.query(func.count(RaffleNumber.id))
        .filter(raffle_numbers, RaffleNumber.status == "AVAILABLE")
        .scalar()
        or 0
    )
    sold_numbers = (
        db.query(func.count(RaffleNumber.id))
        .filter(raffle_numbers, RaffleNumber.status == "SOLD")
        .scalar()
        or 0
    )
    pending_numbers = 0
    active_reservations = 0
    pending_orders = 0
    if current_user.role == "SUPER_ADMIN":
        pending_numbers = (
            db.query(func.count(RaffleNumber.id))
            .join(Order, RaffleNumber.current_order_id == Order.id)
            .filter(raffle_numbers, RaffleNumber.status == "RESERVED", Order.status == "PENDING_REVIEW")
            .scalar()
            or 0
        )
        active_reservations = (
            db.query(func.count(RaffleNumber.id))
            .join(Order, RaffleNumber.current_order_id == Order.id)
            .filter(
                raffle_numbers,
                RaffleNumber.status == "RESERVED",
                Order.status.in_(("PENDING_PAYMENT", "RESERVATION")),
                Order.expires_at > datetime.now(timezone.utc),
            )
            .scalar()
            or 0
        )
        pending_orders = (
            db.query(func.count(Order.id))
            .filter(Order.raffle_id == settings.RAFFLE_ID, Order.status == "PENDING_REVIEW")
            .scalar()
            or 0
        )

    approved_query = db.query(Order).filter(Order.raffle_id == settings.RAFFLE_ID, Order.status == "APPROVED")
    if current_user.role == "ADMIN":
        approved_query = approved_query.filter(Order.sale_type == "MANUAL", Order.created_by_admin_id == current_user.id)
    total_revenue = approved_query.with_entities(func.coalesce(func.sum(Order.total_amount), 0)).scalar() or 0
    approved_sales = approved_query.with_entities(func.count(Order.id)).scalar() or 0

    activity_query = (
        db.query(AuditLog, AdminUser.display_name)
        .outerjoin(AdminUser, AuditLog.admin_id == AdminUser.id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
    )
    if current_user.role == "ADMIN":
        activity_query = activity_query.filter(AuditLog.admin_id == current_user.id)
    recent_activity = [_activity_response(log, name) for log, name in activity_query.limit(8).all()]

    return AdminDashboardStats(
        total_numbers=total_numbers,
        available_numbers=available_numbers,
        pending_numbers=pending_numbers,
        sold_numbers=sold_numbers,
        active_reservations=active_reservations,
        pending_orders=pending_orders,
        total_revenue=total_revenue,
        approved_sales=approved_sales,
        recent_activity=recent_activity,
    )


@router.get("/orders", response_model=list[AdminOrderSearchResult])
def list_orders(
    order_status: OrderStatus | None = None,
    search: str | None = None,
    db: Session = Depends(get_db),
    current_user: AdminUser = Depends(require_super_admin),
):
    del current_user
    expire_stale_reservations(db, settings.RAFFLE_ID)
    query = db.query(Order).filter(Order.raffle_id == settings.RAFFLE_ID).order_by(Order.created_at.desc())
    if order_status is not None:
        query = query.filter(Order.status == order_status)
    if search and search.strip():
        term = search.strip()
        code_match = re.fullmatch(r"RS-([A-HJ-NP-Z2-9]{16})", term, re.IGNORECASE)
        if code_match:
            query = query.filter(Order.public_code == term.upper())
        elif re.fullmatch(r"RS-\d+", term, re.IGNORECASE):
            # Keep internal order-ID lookup useful for staff without treating it as a public ticket code.
            query = query.filter(Order.id == int(term[3:]))
        else:
            escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            conditions = [
                func.lower(Order.buyer_name).like(f"%{escaped.casefold()}%", escape="\\"),
                func.lower(Order.buyer_phone).like(f"%{escaped.casefold()}%", escape="\\"),
                func.lower(Order.public_code).like(f"%{escaped.casefold()}%", escape="\\"),
                cast(Order.id, String).like(f"%{escaped}%"),
            ]
            if re.fullmatch(r"\d{3}", term):
                conditions.append(
                    Order.items.any(OrderItem.raffle_number.has(RaffleNumber.number == term))
                )
                query = query.order_by(None).order_by(
                    case((Order.status == "APPROVED", 0), else_=1),
                    Order.created_at.desc(),
                )
            query = query.filter(or_(*conditions))
    orders = query.limit(200).all()
    return [
        AdminOrderSearchResult(
            **OrderResponse.model_validate(order).model_dump(),
            numbers=[item.raffle_number.number for item in order.items],
        )
        for order in orders
    ]


@router.get("/orders/{order_id}", response_model=OrderDetailResponse)
def get_order(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: AdminUser = Depends(require_super_admin),
):
    del current_user
    expire_stale_reservations(db, settings.RAFFLE_ID)
    order = db.query(Order).filter(Order.id == order_id, Order.raffle_id == settings.RAFFLE_ID).first()
    if order is None:
        raise HTTPException(status_code=404, detail="No se encontró la orden.")
    return _order_detail(order)


@router.post("/orders/{order_id}/approve")
def post_approve_order(
    order_id: int,
    current_user: AdminUser = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    approve_order(db, order_id, current_user.id)
    return {"message": "Pago aprobado."}


@router.post(
    "/orders/reservations",
    response_model=AdminReservationCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_admin_reservation(
    body: AdminReservationCreate,
    response: Response,
    current_user: AdminUser = Depends(get_current_admin_user),
    db: Session = Depends(get_db),
):
    order, recovery_token = create_admin_reservation(db, body, current_user.id)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"
    return AdminReservationCreateResponse(order=_order_detail(order), recovery_token=recovery_token)


@router.post("/orders/{order_id}/recovery-link", response_model=AdminReservationRecoveryLinkResponse)
def post_admin_reservation_recovery_link(
    order_id: int,
    response: Response,
    current_user: AdminUser = Depends(get_current_admin_user),
    db: Session = Depends(get_db),
):
    order, recovery_token = issue_admin_reservation_recovery_link(
        db,
        order_id,
        current_user.id,
        current_user.role,
    )
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"
    return AdminReservationRecoveryLinkResponse(
        public_code=order.public_code,
        recovery_token=recovery_token,
        expires_at=order.expires_at,
    )


@router.patch("/orders/{order_id}/buyer", response_model=OrderDetailResponse)
def patch_order_buyer(
    order_id: int,
    body: AdminOrderBuyerUpdate,
    current_user: AdminUser = Depends(get_current_admin_user),
    db: Session = Depends(get_db),
):
    order = update_order_buyer(db, order_id, body, current_user.id, current_user.role)
    return _order_detail(order)


@router.put("/orders/{order_id}/numbers", response_model=OrderDetailResponse)
def put_order_numbers(
    order_id: int,
    body: AdminOrderNumbersUpdate,
    current_user: AdminUser = Depends(get_current_admin_user),
    db: Session = Depends(get_db),
):
    order = update_order_numbers(db, order_id, body.numbers, body.reason, current_user.id, current_user.role)
    return _order_detail(order)


@router.post("/orders/{order_id}/cancel", response_model=OrderDetailResponse)
def post_cancel_order(
    order_id: int,
    body: AdminOrderCancel,
    current_user: AdminUser = Depends(get_current_admin_user),
    db: Session = Depends(get_db),
):
    order = cancel_order(db, order_id, body.reason, body.confirmation, current_user.id, current_user.role)
    return _order_detail(order)


@router.post("/orders/{order_id}/reject")
def post_reject_order(
    order_id: int,
    current_user: AdminUser = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    reject_order(db, order_id, current_user.id)
    return {"message": "Pago rechazado y números liberados."}


@router.post("/sales/manual", response_model=OrderDetailResponse, status_code=status.HTTP_201_CREATED)
def post_manual_sale(
    sale: ManualSaleCreate,
    current_user: AdminUser = Depends(get_current_admin_user),
    db: Session = Depends(get_db),
):
    order = create_manual_sale(db, sale, current_user.id)
    return _order_detail(order)


@router.get("/sales", response_model=list[OrderDetailResponse])
def list_manual_sales(
    limit: int = 100,
    offset: int = 0,
    current_user: AdminUser = Depends(get_current_admin_user),
    db: Session = Depends(get_db),
):
    expire_stale_reservations(db, settings.RAFFLE_ID)
    if not 1 <= limit <= 200 or offset < 0:
        raise HTTPException(status_code=422, detail="El rango de resultados no es válido.")
    query = db.query(Order).filter(
        Order.raffle_id == settings.RAFFLE_ID,
        Order.sale_type == "MANUAL",
    )
    if current_user.role == "ADMIN":
        query = query.filter(Order.created_by_admin_id == current_user.id)
    return [
        _order_detail(order)
        for order in query.order_by(Order.created_at.desc(), Order.id.desc()).offset(offset).limit(limit).all()
    ]


@router.get("/admins", response_model=list[AdminUserResponse])
def list_admins(
    db: Session = Depends(get_db),
    current_user: AdminUser = Depends(require_super_admin),
):
    del current_user
    return db.query(AdminUser).order_by(AdminUser.created_at.desc(), AdminUser.id.desc()).all()


@router.post("/admins", response_model=AdminUserResponse, status_code=status.HTTP_201_CREATED)
def create_admin(
    body: AdminUserCreate,
    current_user: AdminUser = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    email = str(body.email).strip().lower()
    try:
        with db.begin():
            if db.query(AdminUser.id).filter(func.lower(AdminUser.email) == email).first():
                raise HTTPException(status_code=409, detail="Ya existe una cuenta con ese correo.")
            user = AdminUser(
                email=email,
                display_name=body.display_name,
                password_hash=get_password_hash(body.password),
                role="ADMIN",
                is_active=True,
            )
            db.add(user)
            db.flush()
            db.add(
                AuditLog(
                    admin_id=current_user.id,
                    action="CREATE_ADMIN",
                    entity_type="ADMIN_USER",
                    entity_id=user.id,
                    metadata_json={"role": "ADMIN"},
                )
            )
        db.refresh(user)
        return user
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Ya existe una cuenta con ese correo.") from exc


@router.patch("/admins/{admin_id}/status", response_model=AdminUserResponse)
def update_admin_status(
    admin_id: int,
    body: AdminUserStatusUpdate,
    current_user: AdminUser = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    if admin_id == current_user.id:
        raise HTTPException(status_code=409, detail="No puedes desactivar tu propia cuenta.")
    with db.begin():
        target = db.query(AdminUser).filter(AdminUser.id == admin_id).with_for_update().first()
        if target is None:
            raise HTTPException(status_code=404, detail="No se encontró el administrador.")
        if target.role != "ADMIN":
            raise HTTPException(status_code=403, detail="Solo se pueden activar o desactivar cuentas ADMIN.")
        if target.is_active != body.is_active:
            target.is_active = body.is_active
            action = "ACTIVATE_ADMIN" if body.is_active else "DEACTIVATE_ADMIN"
            db.add(
                AuditLog(
                    admin_id=current_user.id,
                    action=action,
                    entity_type="ADMIN_USER",
                    entity_id=target.id,
                )
            )
            if not body.is_active:
                db.query(AdminSession).filter(
                    AdminSession.admin_id == target.id,
                    AdminSession.revoked_at.is_(None),
                ).update({AdminSession.revoked_at: datetime.now(timezone.utc)}, synchronize_session=False)
    db.refresh(target)
    return target


@router.get("/audit-logs", response_model=list[AdminAuditLogResponse])
def list_audit_logs(
    limit: int = 100,
    offset: int = 0,
    entity_type: str | None = Query(default=None, max_length=40),
    entity_id: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
    current_user: AdminUser = Depends(get_current_admin_user),
):
    if not 1 <= limit <= 200 or offset < 0:
        raise HTTPException(status_code=422, detail="El rango de resultados no es válido.")
    if current_user.role == "ADMIN":
        if entity_type != "ORDER" or entity_id is None:
            raise HTTPException(status_code=403, detail="Solo SUPER_ADMIN puede consultar la auditoría global.")
        owned_order = (
            db.query(Order.id)
            .filter(Order.id == entity_id, Order.created_by_admin_id == current_user.id)
            .first()
        )
        if owned_order is None:
            raise HTTPException(status_code=403, detail="No tienes permiso para consultar esta auditoría.")
    elif current_user.role != "SUPER_ADMIN":
        raise HTTPException(status_code=403, detail="No tienes permiso para consultar la auditoría.")
    query = db.query(AuditLog, AdminUser.display_name).outerjoin(AdminUser, AuditLog.admin_id == AdminUser.id)
    if entity_type is not None:
        query = query.filter(AuditLog.entity_type == entity_type)
    if entity_id is not None:
        query = query.filter(AuditLog.entity_id == entity_id)
    rows = query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).offset(offset).limit(limit).all()
    return [
        AdminAuditLogResponse(
            **_activity_response(log, name).model_dump(),
            metadata_json=log.metadata_json,
        )
        for log, name in rows
    ]


@router.get("/receipts/{receipt_id}/download")
def download_receipt(
    receipt_id: int,
    db: Session = Depends(get_db),
    current_user: AdminUser = Depends(require_super_admin),
):
    del current_user
    receipt = (
        db.query(PaymentReceipt)
        .join(Order, PaymentReceipt.order_id == Order.id)
        .filter(PaymentReceipt.id == receipt_id, Order.raffle_id == settings.RAFFLE_ID)
        .first()
    )
    if receipt is None:
        raise HTTPException(status_code=404, detail="No se encontró el comprobante.")

    if receipt.file_path.startswith("s3://"):
        try:
            content = read_receipt_object(receipt.file_path)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="No se encontró el comprobante.") from exc
        except Exception as exc:
            raise HTTPException(status_code=503, detail="El almacenamiento de comprobantes no está disponible.") from exc
        return Response(
            content=content,
            media_type=receipt.mime_type,
            headers={
                "Content-Disposition": f"attachment; filename*=UTF-8''{quote(receipt.original_filename)}",
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )

    storage_root = settings.RECEIPT_STORAGE_DIR.resolve()
    file_path = Path(receipt.file_path).resolve()
    if storage_root not in file_path.parents or not file_path.is_file():
        raise HTTPException(status_code=404, detail="No se encontró el archivo en el servidor.")
    return FileResponse(
        path=file_path,
        media_type=receipt.mime_type,
        filename=receipt.original_filename,
        content_disposition_type="attachment",
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/receipts/{receipt_id}/preview")
def preview_receipt(
    receipt_id: int,
    db: Session = Depends(get_db),
    current_user: AdminUser = Depends(require_super_admin),
):
    del current_user
    receipt = (
        db.query(PaymentReceipt)
        .join(Order, PaymentReceipt.order_id == Order.id)
        .filter(PaymentReceipt.id == receipt_id, Order.raffle_id == settings.RAFFLE_ID)
        .first()
    )
    if receipt is None:
        raise HTTPException(status_code=404, detail="No se encontró el comprobante.")

    previewable_types = {"image/jpeg", "image/png", "image/webp", "application/pdf"}
    if receipt.mime_type not in previewable_types:
        raise HTTPException(status_code=415, detail="Este formato no admite vista previa.")

    headers = {
        "Content-Disposition": f"inline; filename*=UTF-8''{quote(receipt.original_filename)}",
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    }
    if receipt.file_path.startswith("s3://"):
        try:
            content = read_receipt_object(receipt.file_path)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="No se encontró el comprobante.") from exc
        except Exception as exc:
            raise HTTPException(status_code=503, detail="El almacenamiento de comprobantes no está disponible.") from exc
        return Response(content=content, media_type=receipt.mime_type, headers=headers)

    storage_root = settings.RECEIPT_STORAGE_DIR.resolve()
    file_path = Path(receipt.file_path).resolve()
    if storage_root not in file_path.parents or not file_path.is_file():
        raise HTTPException(status_code=404, detail="No se encontró el archivo en el servidor.")
    return FileResponse(
        path=file_path,
        media_type=receipt.mime_type,
        filename=receipt.original_filename,
        content_disposition_type="inline",
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )
