from fastapi import APIRouter, Depends, File, Header, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.models.order import Order
from app.models.raffle import Raffle, RaffleNumber
from app.schemas.schemas import (
    NumberResponse,
    OrderCreate,
    PurchaseResponse,
    RaffleResponse,
    ReceiptResponse,
)
from app.services.orders import create_order, expire_stale_reservations, submit_receipt


router = APIRouter()


def _purchase_response(order: Order, upload_token: str | None = None) -> PurchaseResponse:
    receipt = order.receipt
    return PurchaseResponse(
        id=order.id,
        buyer_name=order.buyer_name,
        status=order.status,
        total_amount=order.total_amount,
        created_at=order.created_at,
        expires_at=order.expires_at,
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
        upload_token=upload_token,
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


@router.post("/orders", response_model=PurchaseResponse, status_code=status.HTTP_201_CREATED)
def post_order(order_in: OrderCreate, db: Session = Depends(get_db)):
    order, upload_token = create_order(db, order_in)
    return _purchase_response(order, upload_token)


@router.post("/orders/{order_id}/receipt", response_model=PurchaseResponse)
async def upload_order_receipt(
    order_id: int,
    file: UploadFile = File(...),
    upload_token: str = Header(alias="X-Order-Token"),
    db: Session = Depends(get_db),
):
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
        return _purchase_response(order)
    finally:
        await file.close()
