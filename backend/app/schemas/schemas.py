import re
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.limits import MAX_ORDER_NUMBERS


NumberStatus = Literal["AVAILABLE", "RESERVED", "SOLD"]
OrderStatus = Literal[
    "PENDING_PAYMENT",
    "RESERVATION",
    "PENDING_REVIEW",
    "APPROVED",
    "REJECTED",
    "EXPIRED",
    "CANCELLED",
]


class AdminUserResponse(BaseModel):
    id: int
    email: str
    display_name: str
    role: Literal["SUPER_ADMIN", "ADMIN"]
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class NumberResponse(BaseModel):
    id: int
    number: str
    status: NumberStatus

    model_config = ConfigDict(from_attributes=True)


class RaffleResponse(BaseModel):
    id: int
    name: str
    description: str | None
    price_per_number: int

    model_config = ConfigDict(from_attributes=True)


class OrderCreate(BaseModel):
    buyer_name: str = Field(min_length=2, max_length=120)
    buyer_phone: str = Field(min_length=7, max_length=32)
    buyer_email: EmailStr | None = Field(default=None, max_length=254)
    numbers: list[str] = Field(min_length=1, max_length=MAX_ORDER_NUMBERS)
    privacy_consent: Literal[True]
    purchase_mode: Literal["PAY_NOW", "RESERVE"] = "PAY_NOW"

    @field_validator("buyer_name")
    @classmethod
    def validate_buyer_name(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 2 or any(ord(char) < 32 for char in value):
            raise ValueError("Enter a valid buyer name")
        return value

    @field_validator("buyer_phone")
    @classmethod
    def validate_buyer_phone(cls, value: str) -> str:
        value = value.strip()
        digits = re.sub(r"[\s()+-]", "", value)
        if not digits.isdigit() or not 7 <= len(digits) <= 15:
            raise ValueError("Enter a valid phone number")
        return value

    @field_validator("numbers")
    @classmethod
    def validate_numbers(cls, values: list[str]) -> list[str]:
        if len(values) != len(set(values)):
            raise ValueError("Numbers must not contain duplicates")
        for value in values:
            if not re.fullmatch(r"\d{3}", value) or not 100 <= int(value) <= 999:
                raise ValueError("Every number must be between 100 and 999")
        return values


class AdminReservationCreate(OrderCreate):
    purchase_mode: Literal["RESERVE"] = "RESERVE"
    model_config = ConfigDict(extra="forbid")


class AdminOrderBuyerUpdate(BaseModel):
    buyer_name: str = Field(min_length=2, max_length=120)
    buyer_phone: str = Field(min_length=7, max_length=32)
    buyer_email: EmailStr | None = Field(default=None, max_length=254)
    reason: str = Field(min_length=5, max_length=500)

    model_config = ConfigDict(extra="forbid")

    @field_validator("buyer_name")
    @classmethod
    def validate_buyer_name(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 2 or any(ord(char) < 32 for char in value):
            raise ValueError("Enter a valid buyer name")
        return value

    @field_validator("buyer_phone")
    @classmethod
    def validate_buyer_phone(cls, value: str) -> str:
        value = value.strip()
        digits = re.sub(r"[\s()+-]", "", value)
        if not digits.isdigit() or not 7 <= len(digits) <= 15:
            raise ValueError("Enter a valid phone number")
        return value

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 5:
            raise ValueError("Describe why this correction is needed")
        return value


class AdminOrderNumbersUpdate(BaseModel):
    numbers: list[str] = Field(min_length=1, max_length=900)
    reason: str = Field(min_length=5, max_length=500)

    model_config = ConfigDict(extra="forbid")

    @field_validator("numbers")
    @classmethod
    def validate_numbers(cls, values: list[str]) -> list[str]:
        if len(values) != len(set(values)):
            raise ValueError("Numbers must not contain duplicates")
        for value in values:
            if not re.fullmatch(r"\d{3}", value) or not 100 <= int(value) <= 999:
                raise ValueError("Every number must be between 100 and 999")
        return values

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 5:
            raise ValueError("Describe why these numbers are being changed")
        return value


class AdminOrderCancel(BaseModel):
    reason: str = Field(min_length=5, max_length=500)
    confirmation: str | None = Field(default=None, max_length=20)

    model_config = ConfigDict(extra="forbid")

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 5:
            raise ValueError("Describe why this order is being cancelled")
        return value


class PurchaseItemResponse(BaseModel):
    number: str
    unit_price: int


class ReceiptResponse(BaseModel):
    id: int
    filename: str
    url: str
    mime_type: str | None = None


class PurchaseResponse(BaseModel):
    id: int
    public_code: str
    status: OrderStatus
    buyer_name: str | None = None
    buyer_phone: str | None = None
    buyer_email: str | None = None
    total_amount: int
    created_at: datetime
    expires_at: datetime | None
    payment_review_expires_at: datetime | None
    server_time: datetime
    items: list[PurchaseItemResponse]
    receipt: ReceiptResponse | None = None

    @field_validator("created_at", "expires_at", "payment_review_expires_at", "server_time")
    @classmethod
    def normalize_utc_timestamps(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class PublicTicketLookupRequest(BaseModel):
    code: str = Field(min_length=19, max_length=19)

    @field_validator("code", mode="before")
    @classmethod
    def normalize_ticket_code(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("Enter a valid ticket code")
        value = value.strip().upper()
        if not re.fullmatch(r"RS-[A-HJ-NP-Z2-9]{16}", value):
            raise ValueError("Enter a valid ticket code")
        return value


class PublicReservationClaimRequest(BaseModel):
    code: str = Field(min_length=19, max_length=19)
    recovery_token: str = Field(min_length=40, max_length=128)

    model_config = ConfigDict(extra="forbid")

    @field_validator("code", mode="before")
    @classmethod
    def normalize_code(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("Enter a valid ticket code")
        value = value.strip().upper()
        if not re.fullmatch(r"RS-[A-HJ-NP-Z2-9]{16}", value):
            raise ValueError("Enter a valid ticket code")
        return value


class PublicTicketResponse(BaseModel):
    code: str
    status: OrderStatus
    total_amount: int
    created_at: datetime
    expires_at: datetime | None = None
    items: list[PurchaseItemResponse]

    @field_validator("created_at", "expires_at")
    @classmethod
    def normalize_created_at(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class OrderResponse(BaseModel):
    id: int
    public_code: str
    buyer_name: str
    status: OrderStatus
    total_amount: int
    created_at: datetime
    expires_at: datetime | None = None
    payment_review_expires_at: datetime | None = None
    sale_type: Literal["PUBLIC", "MANUAL"] = "PUBLIC"
    payment_method: Literal["DAVIPLATA", "CASH"] = "DAVIPLATA"
    created_by_admin_id: int | None = None

    model_config = ConfigDict(from_attributes=True)


class AdminOrderSearchResult(OrderResponse):
    numbers: list[str]


class OrderDetailResponse(OrderResponse):
    server_time: datetime
    buyer_phone: str
    buyer_email: str | None = None
    items: list[PurchaseItemResponse]
    receipt: ReceiptResponse | None = None


class AdminReservationCreateResponse(BaseModel):
    order: OrderDetailResponse
    recovery_token: str


class AdminReservationRecoveryLinkResponse(BaseModel):
    public_code: str
    recovery_token: str
    expires_at: datetime


class RecentActivityResponse(BaseModel):
    id: int
    action: str
    entity_type: str | None
    entity_id: int | None
    admin_name: str | None
    created_at: datetime


class AdminDashboardStats(BaseModel):
    total_numbers: int
    available_numbers: int
    pending_numbers: int
    sold_numbers: int
    active_reservations: int
    pending_orders: int
    total_revenue: int
    approved_sales: int
    recent_activity: list[RecentActivityResponse]


class AdminAuditLogResponse(RecentActivityResponse):
    metadata_json: dict | None = None


class ManualSaleCreate(BaseModel):
    buyer_name: str = Field(min_length=2, max_length=120)
    buyer_phone: str = Field(min_length=7, max_length=32)
    buyer_email: EmailStr | None = Field(default=None, max_length=254)
    numbers: list[str] = Field(min_length=1, max_length=900)
    payment_method: Literal["CASH", "DAVIPLATA"]

    @field_validator("buyer_name")
    @classmethod
    def validate_buyer_name(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 2 or any(ord(char) < 32 for char in value):
            raise ValueError("Enter a valid buyer name")
        return value

    @field_validator("buyer_phone")
    @classmethod
    def validate_buyer_phone(cls, value: str) -> str:
        value = value.strip()
        digits = re.sub(r"[\s()+-]", "", value)
        if not digits.isdigit() or not 7 <= len(digits) <= 15:
            raise ValueError("Enter a valid phone number")
        return value

    @field_validator("numbers")
    @classmethod
    def validate_numbers(cls, values: list[str]) -> list[str]:
        if len(values) != len(set(values)):
            raise ValueError("Numbers must not contain duplicates")
        for value in values:
            if not re.fullmatch(r"\d{3}", value) or not 100 <= int(value) <= 999:
                raise ValueError("Every number must be between 100 and 999")
        return values


class AdminUserCreate(BaseModel):
    display_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=12, max_length=72)

    @field_validator("display_name")
    @classmethod
    def normalize_display_name(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 2 or any(ord(char) < 32 for char in value):
            raise ValueError("Enter a valid administrator name")
        return value

    @field_validator("password")
    @classmethod
    def validate_password_bytes(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 72:
            raise ValueError("Password must be at most 72 UTF-8 bytes")
        return value


class AdminUserStatusUpdate(BaseModel):
    is_active: bool
