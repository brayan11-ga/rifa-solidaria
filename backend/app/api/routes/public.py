from datetime import datetime, timezone
import ipaddress
import hmac

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.rate_limiter import InMemoryRateLimiter
from app.db.session import get_db
from app.models.order import Order
from app.models.raffle import Raffle, RaffleNumber
from app.schemas.schemas import (
    NumberResponse,
    OrderCreate,
    PublicReservationClaimRequest,
    PublicTicketLookupRequest,
    PublicTicketResponse,
    PurchaseResponse,
    RaffleResponse,
    ReceiptResponse,
)
from app.services.orders import (
    create_order,
    expire_stale_reservations,
    hash_order_access_token,
    submit_receipt,
)





ORDER_COOKIE_PATH = "/api/orders"


def _secure_cookie() -> bool:
    return settings.ENVIRONMENT.casefold() == "production"


def _set_order_cookie(response: Response, token: str, *, max_age_seconds: int | None = None) -> None:
    default_max_age = (settings.RESERVATION_EXPIRE_MINUTES + settings.ORDER_RECOVERY_GRACE_MINUTES) * 60
    response.set_cookie(
        key=settings.ORDER_ACCESS_COOKIE,
        value=token,
        max_age=default_max_age if max_age_seconds is None else max(0, max_age_seconds),
        httponly=True,
        secure=_secure_cookie(),
        samesite="lax",
        path=ORDER_COOKIE_PATH,
    )


def _clear_order_cookie(response: Response) -> None:
    response.delete_cookie(
        key=settings.ORDER_ACCESS_COOKIE,
        path=ORDER_COOKIE_PATH,
        httponly=True,
        secure=_secure_cookie(),
        samesite="lax",
    )


def _validate_order_origin(request: Request) -> None:
    origin = request.headers.get("origin", "").rstrip("/")
    if not origin or origin not in settings.cors_origins:
        raise HTTPException(status_code=403, detail="Request origin is not allowed")
def _validate_order_origin(request: Request) -> None:
    origin = request.headers.get("origin", "").rstrip("/")
    if not origin or origin not in settings.cors_origins:
        raise HTTPException(status_code=403, detail="Request origin is not allowed")


def _validate_proxy_secret(request: Request) -> None:
    if settings.ENVIRONMENT.casefold() != "production":
        return

    expected_secret = settings.RIFA_PROXY_SECRET
    received_secret = request.headers.get("X-Rifa-Proxy-Secret", "")

    if not expected_secret or not hmac.compare_digest(received_secret, expected_secret):
        raise HTTPException(status_code=403, detail="Invalid proxy authentication")
router = APIRouter(
    dependencies=[Depends(_validate_proxy_secret)],
)

order_creation_rate_limiter = InMemoryRateLimiter(
    settings.RATE_LIMIT_ORDERS,
    settings.RATE_LIMIT_WINDOW_SECONDS,
)


def _request_rate_limit_key(request: Request) -> str:
    if settings.ENVIRONMENT.casefold() == "production":
        forwarded_ip = request.headers.get("CF-Connecting-IP", "").strip()
        try:
            return str(ipaddress.ip_address(forwarded_ip))
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail="No se pudo verificar la dirección de origen.",
            ) from exc

    if request.client is None or not request.client.host:
        raise HTTPException(status_code=400, detail="No se pudo verificar la dirección de origen.")
    return request.client.host


def _enforce_order_creation_rate_limit(
    request: Request,
    _proxy_validated: None = Depends(_validate_proxy_secret),
) -> None:
    retry_after = order_creation_rate_limiter.consume(_request_rate_limit_key(request))
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Has realizado varias solicitudes de compra. Espera antes de intentarlo de nuevo.",
            headers={"Retry-After": str(retry_after)},
        )


def _purchase_response(
    order: Order,
    *,
    include_buyer: bool = False,
) -> PurchaseResponse:
    receipt = order.receipt
    return PurchaseResponse(
        id=order.id,
        public_code=order.public_code,
        status=order.status,
        buyer_name=order.buyer_name if include_buyer else None,
        buyer_phone=order.buyer_phone if include_buyer else None,
        buyer_email=order.buyer_email if include_buyer else None,
        total_amount=order.total_amount,
        created_at=order.created_at,
        expires_at=order.expires_at,
        payment_review_expires_at=order.payment_review_expires_at,
        server_time=datetime.now(timezone.utc),
        items=[
            {"number": item.raffle_number.number, "unit_price": item.unit_price}
            for item in order.items
        ],
        receipt=(
            ReceiptResponse(
                id=receipt.id,
                filename=receipt.original_filename,
                url=f"/admin/receipts/{receipt.id}/download",
            )
            if receipt
            else None
        ),
    )


@router.get("/raffles/{raffle_id}", response_model=RaffleResponse)
def get_raffle(raffle_id: int, db: Session = Depends(get_db)):
    raffle = db.query(Raffle).filter(Raffle.id == raffle_id).first()
    if raffle is None:
        raise HTTPException(status_code=404, detail="Raffle not found")
    return raffle


@router.get("/raffles/{raffle_id}/numbers", response_model=list[NumberResponse])
def get_numbers(raffle_id: int, db: Session = Depends(get_db)):
    expire_stale_reservations(db, raffle_id)
    numbers = (
        db.query(RaffleNumber)
        .filter(RaffleNumber.raffle_id == raffle_id)
        .order_by(RaffleNumber.number)
        .all()
    )
    return numbers


@router.post(
    "/orders",
    dependencies=[Depends(_enforce_order_creation_rate_limit)],
    response_model=PurchaseResponse,
    response_model_exclude_none=True,
    status_code=status.HTTP_201_CREATED,
)
def post_order(order_in: OrderCreate, response: Response, db: Session = Depends(get_db)):
    order, upload_token = create_order(db, order_in)
    recovery_grace_seconds = settings.ORDER_RECOVERY_GRACE_MINUTES * 60
    cookie_lifetime = (
        max(0, int((order.expires_at - datetime.now(timezone.utc)).total_seconds())) + recovery_grace_seconds
        if order.expires_at is not None
        else None
    )
    _set_order_cookie(response, upload_token, max_age_seconds=cookie_lifetime)
    return _purchase_response(order)


@router.get("/orders/recovery", response_model=PurchaseResponse, response_model_exclude_none=True)
def recover_public_order(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    token = request.cookies.get(settings.ORDER_ACCESS_COOKIE, "")
    if not token:
        missing = JSONResponse(status_code=404, content={"detail": "No recoverable order"})
        _clear_order_cookie(missing)
        return missing

    expire_stale_reservations(db, settings.RAFFLE_ID)
    order = (
        db.query(Order)
        .filter(
            Order.raffle_id == settings.RAFFLE_ID,
            Order.public_token_hash == hash_order_access_token(token),
        )
        .first()
    )
    if order is None:
        missing = JSONResponse(status_code=404, content={"detail": "No recoverable order"})
        _clear_order_cookie(missing)
        return missing

    db.refresh(order)
    if order.status == "EXPIRED" and order.receipt is None:
        order.public_token_hash = None
        db.commit()
        expired = JSONResponse(
            status_code=410,
            content={"detail": {"code": "RESERVATION_EXPIRED"}},
        )
        _clear_order_cookie(expired)
        return expired
    if order.status in {"PENDING_PAYMENT", "RESERVATION"} and order.expires_at is not None:
        return _purchase_response(order)
    if order.status in {"PENDING_REVIEW", "APPROVED", "REJECTED", "EXPIRED"} and order.receipt is not None:
        return _purchase_response(order, include_buyer=True)
    if order.status != "PENDING_PAYMENT" or order.expires_at is None:
        order.public_token_hash = None
        db.commit()
        unavailable = JSONResponse(status_code=404, content={"detail": "No recoverable order"})
        _clear_order_cookie(unavailable)
        return unavailable
    return _purchase_response(order)


@router.post("/orders/recovery/claim", response_model=PurchaseResponse, response_model_exclude_none=True)
def claim_admin_created_reservation(
    claim: PublicReservationClaimRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Exchange the shared reservation credential for the HttpOnly order cookie."""
    _validate_order_origin(request)
    expire_stale_reservations(db, settings.RAFFLE_ID)
    order = (
        db.query(Order)
        .filter(Order.raffle_id == settings.RAFFLE_ID, Order.public_code == claim.code)
        .first()
    )
    if (
        order is None
        or not order.public_token_hash
        or not hmac.compare_digest(hash_order_access_token(claim.recovery_token), order.public_token_hash)
    ):
        raise HTTPException(status_code=404, detail="No se pudo recuperar esta reserva.")

    now = datetime.now(timezone.utc)
    if order.status not in {"RESERVATION", "PENDING_PAYMENT"} or order.expires_at is None or order.expires_at <= now:
        raise HTTPException(status_code=410, detail="La reserva ya no puede continuarse.")

    grace_seconds = settings.ORDER_RECOVERY_GRACE_MINUTES * 60
    max_age = max(0, int((order.expires_at - now).total_seconds())) + grace_seconds
    _set_order_cookie(response, claim.recovery_token, max_age_seconds=max_age)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return _purchase_response(order)


@router.post("/orders/lookup", response_model=PublicTicketResponse)
def lookup_public_ticket(
    lookup: PublicTicketLookupRequest,
    db: Session = Depends(get_db),
):
    expire_stale_reservations(db, settings.RAFFLE_ID)
    order = (
        db.query(Order)
        .filter(Order.public_code == lookup.code, Order.raffle_id == settings.RAFFLE_ID)
        .first()
    )
    if order is None:
        raise HTTPException(status_code=404, detail="No se encontró una boleta con esos datos.")

    return PublicTicketResponse(
        code=order.public_code,
        status=order.status,
        total_amount=order.total_amount,
        created_at=order.created_at,
        expires_at=order.expires_at,
        items=[
            {"number": item.raffle_number.number, "unit_price": item.unit_price}
            for item in order.items
        ],
    )


@router.delete("/orders/recovery", status_code=status.HTTP_204_NO_CONTENT)
def clear_public_order_recovery(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Forget a terminal order's browser credential without deleting its history."""
    _validate_order_origin(request)
    token = request.cookies.get(settings.ORDER_ACCESS_COOKIE, "")
    if token:
        expire_stale_reservations(db, settings.RAFFLE_ID)
        order = (
            db.query(Order)
            .filter(
                Order.raffle_id == settings.RAFFLE_ID,
                Order.public_token_hash == hash_order_access_token(token),
            )
            .first()
        )
        if order is not None:
            if order.status not in {"APPROVED", "REJECTED", "EXPIRED", "CANCELLED"}:
                raise HTTPException(status_code=409, detail="La orden todavía está activa.")
            order.public_token_hash = None
            db.commit()

    _clear_order_cookie(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.post("/orders/{order_id}/receipt", response_model=PurchaseResponse, response_model_exclude_none=True)
async def upload_order_receipt(
    order_id: int,
    request: Request,
    response: Response,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    _validate_order_origin(request)
    upload_token = request.cookies.get(settings.ORDER_ACCESS_COOKIE, "")
    try:
        content = await file.read(settings.MAX_RECEIPT_SIZE_BYTES + 1)
        order = submit_receipt(
            db=db,
            order_id=order_id,
            upload_token=upload_token,
            filename=file.filename,
            content_type=file.content_type,
            content=content,
        )
        _set_order_cookie(
            response,
            upload_token,
            max_age_seconds=(
                max(0, int((order.payment_review_expires_at - datetime.now(timezone.utc)).total_seconds()))
                + settings.ORDER_RECOVERY_GRACE_MINUTES * 60
                if order.payment_review_expires_at is not None
                else settings.ORDER_RECOVERY_GRACE_MINUTES * 60
            ),
        )
        return _purchase_response(order, include_buyer=True)
    except HTTPException as exc:
        if exc.status_code == 410:
            expired = JSONResponse(
                status_code=410,
                content={"detail": {"code": "RESERVATION_EXPIRED"}},
            )
            _clear_order_cookie(expired)
            return expired
        raise
    finally:
        await file.close()
