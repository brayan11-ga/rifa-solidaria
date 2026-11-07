import hashlib
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ["SECRET_KEY"] = "test-secret-only-for-the-rifa-unit-suite-123456"
os.environ["ENVIRONMENT"] = "development"
os.environ["ADMIN_EMAIL"] = "test-admin@example.test"
os.environ["ADMIN_PASSWORD"] = "unit-test-password-never-used-in-production"
os.environ["RECEIPT_STORAGE_DIR"] = str(Path(tempfile.gettempdir()) / "rifa-solidaria-tests")

from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from starlette.requests import Request
from starlette.responses import Response
from pydantic import ValidationError
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from app.core.config import BACKEND_ROOT, Settings, settings
from app.core.dependencies import get_current_admin_user, require_super_admin
from app.api.routes.admin import router as admin_router
from app.api.routes.public import router as public_router
from app.core.limits import MAX_ORDER_NUMBERS
from app.core.rate_limiter import InMemoryRateLimiter
from app.db.base import Base
from app.db.seed import seed_numbers
from app.models.audit_log import AuditLog
from app.models.admin_user import AdminUser
from app.models.order import Order, OrderItem
from app.models.raffle import Raffle, RaffleNumber
from app.schemas.schemas import ManualSaleCreate, OrderCreate
from app.services.orders import (
    approve_order,
    create_order,
    expire_stale_reservations,
    reject_order,
    raffle_draw_deadline_utc,
    submit_receipt,
)
from app.services.admin_sales import create_manual_sale


class SettingsTests(unittest.TestCase):
    def make_settings(self, **overrides) -> Settings:
        values = {
            "ENVIRONMENT": "development",
            "DATABASE_URL": "sqlite+pysqlite:///:memory:",
            "SECRET_KEY": "isolated-config-test-secret-with-more-than-32-bytes",
        }
        values.update(overrides)
        return Settings(_env_file=None, **values)

    def test_environment_must_be_explicit_and_supported(self) -> None:
        current = os.environ.pop("ENVIRONMENT", None)
        try:
            with self.assertRaises(ValidationError):
                Settings(
                    _env_file=None,
                    DATABASE_URL="sqlite+pysqlite:///:memory:",
                    SECRET_KEY="isolated-config-test-secret-with-more-than-32-bytes",
                )
        finally:
            if current is not None:
                os.environ["ENVIRONMENT"] = current
        with self.assertRaises(ValidationError):
            self.make_settings(ENVIRONMENT="staging")

    def test_development_defaults_to_loopback_origins(self) -> None:
        self.assertEqual(
            self.make_settings().cors_origins,
            ["http://localhost:5173", "http://127.0.0.1:5173"],
        )

    def test_default_draw_date_is_november_12_2026(self) -> None:
        self.assertEqual(self.make_settings().RAFFLE_DRAW_DATE, date(2026, 11, 12))

    def test_order_rate_limit_settings_must_be_positive(self) -> None:
        defaults = self.make_settings()
        self.assertEqual(defaults.RATE_LIMIT_ORDERS, 5)
        self.assertEqual(defaults.RATE_LIMIT_WINDOW_SECONDS, 600)

        for name in ("RATE_LIMIT_ORDERS", "RATE_LIMIT_WINDOW_SECONDS"):
            with self.subTest(setting=name):
                for invalid in (0, -1):
                    with self.assertRaises(ValidationError):
                        self.make_settings(**{name: invalid})

    def test_production_requires_real_https_origins(self) -> None:
        for origins in ("", "http://localhost:5173", "https://localhost:5173", "https://example.com/path"):
            with self.subTest(origins=origins):
                with self.assertRaises(ValidationError):
                    self.make_settings(
                        ENVIRONMENT="production",
                        RIFA_PROXY_SECRET="test-proxy-secret-with-more-than-32-bytes",
                        DATABASE_URL="postgresql+psycopg2://user:password@db.example.com/rifa",
                        SECRET_KEY="production-test-secret-with-more-than-32-bytes",
                        CORS_ORIGINS=origins,
                        RECEIPT_STORAGE_BACKEND="s3",
                        RECEIPT_S3_ENDPOINT_URL="https://storage.example.com",
                        RECEIPT_S3_BUCKET="receipts",
                        RECEIPT_S3_ACCESS_KEY_ID="test-access-key",
                        RECEIPT_S3_SECRET_ACCESS_KEY="test-secret-key",
                    )

        production = self.make_settings(
            ENVIRONMENT="production",
            DATABASE_URL="postgresql+psycopg2://user:password@db.example.com/rifa",
            RIFA_PROXY_SECRET="test-proxy-secret-with-more-than-32-bytes",
            SECRET_KEY="production-test-secret-with-more-than-32-bytes",
            CORS_ORIGINS="https://rifa.example.com",
            RECEIPT_STORAGE_BACKEND="s3",
            RECEIPT_S3_ENDPOINT_URL="https://storage.example.com",
            RECEIPT_S3_BUCKET="receipts",
            RECEIPT_S3_ACCESS_KEY_ID="test-access-key",
            RECEIPT_S3_SECRET_ACCESS_KEY="test-secret-key",
        )
        self.assertEqual(production.cors_origins, ["https://rifa.example.com"])

    def test_production_receipt_storage_requires_https(self) -> None:
        with self.assertRaises(ValidationError):
            self.make_settings(
                ENVIRONMENT="production",
                DATABASE_URL="postgresql+psycopg2://user:password@db.example.com/rifa",
                SECRET_KEY="production-test-secret-with-more-than-32-bytes",
                CORS_ORIGINS="https://rifa.example.com",
                RECEIPT_STORAGE_BACKEND="s3",
                RECEIPT_S3_ENDPOINT_URL="http://storage.example.com",
                RECEIPT_S3_BUCKET="receipts",
                RECEIPT_S3_ACCESS_KEY_ID="test-access-key",
                RECEIPT_S3_SECRET_ACCESS_KEY="test-secret-key",
            )


class OrderFlowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )

        @event.listens_for(self.engine, "connect")
        def enable_foreign_keys(dbapi_connection, _connection_record):
            dbapi_connection.execute("PRAGMA foreign_keys=ON")

        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.db: Session = self.Session()
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_storage_dir = settings.RECEIPT_STORAGE_DIR
        self.original_database_url = settings.DATABASE_URL
        self.original_admin_email = settings.ADMIN_EMAIL
        self.original_admin_password = settings.ADMIN_PASSWORD
        self.original_draw_date = settings.RAFFLE_DRAW_DATE
        settings.RAFFLE_DRAW_DATE = datetime.now(timezone.utc).date() + timedelta(days=60)
        settings.RECEIPT_STORAGE_DIR = Path(self.temp_dir.name) / "receipts"
        settings.ADMIN_EMAIL = "test-admin@example.test"
        settings.ADMIN_PASSWORD = "test-seed-password-not-for-production"
        self.db.add(Raffle(id=settings.RAFFLE_ID, name="Test raffle", description=None, price_per_number=10_000))
        self.db.flush()
        self.db.add(AdminUser(id=1, email=settings.ADMIN_EMAIL, password_hash="test-hash", role="SUPER_ADMIN"))
        self.db.add_all(
            RaffleNumber(raffle_id=settings.RAFFLE_ID, number=str(number), status="AVAILABLE")
            for number in (581, 582, 583, 584, 585)
        )
        self.db.commit()

    def tearDown(self) -> None:
        self.db.close()
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()
        self.temp_dir.cleanup()
        settings.RECEIPT_STORAGE_DIR = self.original_storage_dir
        settings.DATABASE_URL = self.original_database_url
        settings.ADMIN_EMAIL = self.original_admin_email
        settings.ADMIN_PASSWORD = self.original_admin_password
        settings.RAFFLE_DRAW_DATE = self.original_draw_date

    def make_order(self, numbers: list[str], purchase_mode: str = "PAY_NOW") -> tuple[Order, str]:
        order, token = create_order(
            self.db,
            OrderCreate(
                buyer_name="Ana Pérez",
                buyer_phone="+57 300 123 4567",
                numbers=numbers,
                privacy_consent=True,
                purchase_mode=purchase_mode,
            ),
        )
        self.db.rollback()
        return order, token

    def add_expired_reservation(self, number_value: str = "581") -> Order:
        number = self.db.query(RaffleNumber).filter_by(number=number_value).one()
        order = Order(
            raffle_id=settings.RAFFLE_ID,
            buyer_name="Ana Pérez",
            buyer_phone="3001234567",
            status="PENDING_PAYMENT",
            total_amount=10_000,
            expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
            public_token_hash=hashlib.sha256(b"stale-upload-token").hexdigest(),
        )
        self.db.add(order)
        self.db.flush()
        number.status = "RESERVED"
        number.reserved_until = order.expires_at
        number.current_order_id = order.id
        self.db.add(OrderItem(order_id=order.id, raffle_number_id=number.id, unit_price=10_000))
        self.db.commit()
        self.db.refresh(order)
        self.db.rollback()
        return order

    def test_multi_number_order_claims_each_number_once(self) -> None:
        order, _token = self.make_order(["582", "583"])
        self.assertEqual(order.total_amount, 20_000)
        self.assertEqual(order.status, "PENDING_PAYMENT")
        self.assertEqual(order.expires_at.tzinfo, timezone.utc)
        self.assertEqual(order.privacy_consent_at.tzinfo, timezone.utc)
        self.assertEqual(order.privacy_policy_version, "v1")
        numbers = self.db.query(RaffleNumber).filter(RaffleNumber.number.in_(["582", "583"])).all()
        self.assertTrue(all(number.status == "RESERVED" for number in numbers))
        self.assertTrue(all(number.current_order_id == order.id for number in numbers))

    def test_reservation_mode_holds_up_to_five_numbers_until_draw_date_close(self) -> None:
        settings.RAFFLE_DRAW_DATE = datetime.now(timezone.utc).date() + timedelta(days=2)
        order, _token = self.make_order(["581", "582", "583", "584", "585"], "RESERVE")

        self.assertEqual(order.status, "RESERVATION")
        self.assertEqual(order.expires_at, raffle_draw_deadline_utc())
        self.assertEqual(
            order.expires_at.astimezone(timezone(timedelta(hours=-5))).date(),
            settings.RAFFLE_DRAW_DATE + timedelta(days=1),
        )
        numbers = self.db.query(RaffleNumber).filter(RaffleNumber.number.in_(["581", "582", "583", "584", "585"])).all()
        self.assertTrue(all(number.status == "RESERVED" for number in numbers))
        self.assertTrue(all(number.status != "SOLD" for number in numbers))
        with self.assertRaises(HTTPException) as approval_error:
            approve_order(self.db, order.id, admin_id=1)
        self.assertEqual(approval_error.exception.status_code, 409)

        with self.assertRaises(ValidationError):
            OrderCreate(
                buyer_name="Ana Pérez",
                buyer_phone="3001234567",
                numbers=["581", "582", "583", "584", "585", "586"],
                privacy_consent=True,
                purchase_mode="RESERVE",
            )

    def test_november_12_remains_open_until_midnight_in_bogota(self) -> None:
        settings.RAFFLE_DRAW_DATE = date(2026, 11, 12)
        expected_close = datetime(2026, 11, 13, 5, tzinfo=timezone.utc)
        self.assertEqual(raffle_draw_deadline_utc(), expected_close)
        self.assertEqual(
            expected_close.astimezone(timezone(timedelta(hours=-5))),
            datetime(2026, 11, 13, 0, tzinfo=timezone(timedelta(hours=-5))),
        )

    def test_old_draw_date_does_not_expire_reservation_and_new_close_releases_it(self) -> None:
        class FrozenDateTime(datetime):
            current = datetime(2026, 11, 6, 6, tzinfo=timezone.utc)

            @classmethod
            def now(cls, tz=None):
                return cls.current if tz is None else cls.current.astimezone(tz)

        settings.RAFFLE_DRAW_DATE = date(2026, 11, 12)
        with patch("app.services.orders.datetime", FrozenDateTime):
            order, _token = self.make_order(["581"], "RESERVE")
            number = self.db.query(RaffleNumber).filter_by(number="581").one()
            self.assertEqual(order.expires_at, datetime(2026, 11, 13, 5, tzinfo=timezone.utc))
            self.assertEqual(expire_stale_reservations(self.db, settings.RAFFLE_ID), [])
            self.assertEqual(number.status, "RESERVED")

            FrozenDateTime.current = datetime(2026, 11, 13, 4, 59, 59, 999999, tzinfo=timezone.utc)
            self.assertEqual(expire_stale_reservations(self.db, settings.RAFFLE_ID), [])
            self.assertEqual(number.status, "RESERVED")

            FrozenDateTime.current = datetime(2026, 11, 13, 5, tzinfo=timezone.utc)
            self.assertEqual(expire_stale_reservations(self.db, settings.RAFFLE_ID), [order.id])
            self.db.expire_all()
            self.assertEqual(self.db.get(Order, order.id).status, "EXPIRED")
            self.assertEqual(self.db.query(RaffleNumber).filter_by(number="581").one().status, "AVAILABLE")

            with self.assertRaises(HTTPException) as public_error:
                create_order(
                    self.db,
                    OrderCreate(
                        buyer_name="Ana Pérez",
                        buyer_phone="3001234567",
                        numbers=["581"],
                        privacy_consent=True,
                    ),
                )
            self.assertEqual(public_error.exception.status_code, 409)

            with patch("app.services.admin_sales.datetime", FrozenDateTime):
                with self.assertRaises(HTTPException) as manual_error:
                    create_manual_sale(
                        self.db,
                        ManualSaleCreate(
                            buyer_name="Ana Pérez",
                            buyer_phone="3001234567",
                            numbers=["581"],
                            payment_method="CASH",
                        ),
                        admin_id=1,
                    )
                self.assertEqual(manual_error.exception.status_code, 409)

    def test_reservation_receipt_must_be_approved_before_numbers_are_sold(self) -> None:
        settings.RAFFLE_DRAW_DATE = datetime.now(timezone.utc).date() + timedelta(days=2)
        order, token = self.make_order(["581"], "RESERVE")
        public_code = order.public_code
        reviewed = submit_receipt(self.db, order.id, token, "proof.jpg", "image/jpeg", b"\xff\xd8\xffreceipt")
        self.db.rollback()
        number = self.db.query(RaffleNumber).filter_by(number="581").one()
        self.assertEqual(reviewed.status, "PENDING_REVIEW")
        self.assertLessEqual(reviewed.payment_review_expires_at, order.expires_at)
        self.assertEqual(number.status, "RESERVED")

        approved = approve_order(self.db, order.id, admin_id=1)
        self.db.rollback()
        self.assertEqual(approved.status, "APPROVED")
        self.assertEqual(approved.public_code, public_code)
        self.assertEqual(self.db.query(RaffleNumber).filter_by(number="581").one().status, "SOLD")
        with self.assertRaises(HTTPException) as conflict:
            create_order(
                self.db,
                OrderCreate(
                    buyer_name="Luis Gómez",
                    buyer_phone="3007654321",
                    numbers=["581"],
                    privacy_consent=True,
                    purchase_mode="RESERVE",
                ),
            )
        self.assertEqual(conflict.exception.status_code, 409)
        self.db.expire_all()
        self.assertEqual(self.db.get(Order, order.id).status, "APPROVED")

    def test_expired_unpaid_reservation_releases_numbers_and_rejects_receipt(self) -> None:
        settings.RAFFLE_DRAW_DATE = datetime.now(timezone.utc).date() + timedelta(days=2)
        order, token = self.make_order(["581"], "RESERVE")
        order.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        number = self.db.query(RaffleNumber).filter_by(number="581").one()
        number.reserved_until = order.expires_at
        self.db.commit()

        self.assertEqual(expire_stale_reservations(self.db, settings.RAFFLE_ID), [order.id])
        self.db.expire_all()
        self.assertEqual(self.db.get(Order, order.id).status, "EXPIRED")
        self.assertEqual(self.db.query(RaffleNumber).filter_by(number="581").one().status, "AVAILABLE")
        with self.assertRaises(HTTPException) as error:
            submit_receipt(self.db, order.id, token, "late.jpg", "image/jpeg", b"\xff\xd8\xffreceipt")
        self.assertEqual(error.exception.status_code, 410)

    def test_reservation_claim_is_atomic_when_any_number_is_unavailable(self) -> None:
        self.make_order(["581"], "RESERVE")
        order_count = self.db.query(Order).count()
        with self.assertRaises(HTTPException) as error:
            self.make_order(["582", "581"], "RESERVE")
        self.assertEqual(error.exception.status_code, 409)
        self.db.rollback()
        self.assertEqual(self.db.query(Order).count(), order_count)
        self.assertEqual(self.db.query(RaffleNumber).filter_by(number="582").one().status, "AVAILABLE")

    def test_public_orders_close_at_draw_deadline(self) -> None:
        local_today = datetime.now(timezone(timedelta(hours=-5))).date()
        settings.RAFFLE_DRAW_DATE = local_today - timedelta(days=1)
        with self.assertRaises(HTTPException) as error:
            self.make_order(["581"], "RESERVE")
        self.assertEqual(error.exception.status_code, 409)

    def test_duplicate_and_out_of_range_numbers_are_rejected(self) -> None:
        self.assertEqual(MAX_ORDER_NUMBERS, 5)
        for count in (1, MAX_ORDER_NUMBERS):
            request = OrderCreate(
                buyer_name="Ana Pérez",
                buyer_phone="3001234567",
                numbers=[str(580 + index) for index in range(count)],
                privacy_consent=True,
            )
            self.assertEqual(len(request.numbers), count)

        with self.assertRaises(ValidationError):
            OrderCreate(
                buyer_name="Ana",
                buyer_phone="3001234567",
                numbers=["582", "582"],
                privacy_consent=True,
            )

        with self.assertRaises(ValidationError):
            OrderCreate(
                buyer_name="Ana",
                buyer_phone="3001234567",
                numbers=["099"],
                privacy_consent=True,
            )

        with self.assertRaises(ValidationError):
            OrderCreate(
                buyer_name="Ana",
                buyer_phone="3001234567",
                numbers=["1000"],
                privacy_consent=True,
            )

        with self.assertRaises(ValidationError):
            OrderCreate(
                buyer_name="Ana",
                buyer_phone="3001234567",
                numbers=["100", "101", "102", "103", "104", "105"],
                privacy_consent=True,
            )

    def test_second_buyer_cannot_claim_a_reserved_number(self) -> None:
        self.make_order(["582"])
        with self.assertRaises(HTTPException) as error:
            create_order(
                self.db,
                OrderCreate(buyer_name="Luis", buyer_phone="3007654321", numbers=["582"], privacy_consent=True),
            )
        self.assertEqual(error.exception.status_code, 409)

    def test_expiration_marks_order_and_releases_only_its_number(self) -> None:
        order = self.add_expired_reservation()
        expired = expire_stale_reservations(self.db, settings.RAFFLE_ID)
        self.assertEqual(expired, [order.id])
        self.db.expire_all()
        refreshed_order = self.db.get(Order, order.id)
        number = self.db.query(RaffleNumber).filter_by(number="581").one()
        self.assertEqual(refreshed_order.status, "EXPIRED")
        self.assertEqual(number.status, "AVAILABLE")
        self.assertIsNone(number.current_order_id)
        self.assertIsNone(number.reserved_until)

    def test_receipt_starts_configured_review_deadline_and_keeps_numbers_claimed(self) -> None:
        order, token = self.make_order(["582"])
        original_review_hours = settings.PAYMENT_REVIEW_HOURS
        settings.PAYMENT_REVIEW_HOURS = 3
        try:
            before_upload = datetime.now(timezone.utc)
            reviewed = submit_receipt(
                self.db,
                order.id,
                token,
                "proof.jpg",
                "image/jpeg",
                b"\xff\xd8\xffreceipt",
            )
            self.db.rollback()
            self.assertEqual(reviewed.status, "PENDING_REVIEW")
            self.assertEqual(reviewed.payment_review_expires_at.tzinfo, timezone.utc)
            remaining = reviewed.payment_review_expires_at - before_upload
            self.assertGreater(remaining, timedelta(hours=2, minutes=59))
            self.assertLessEqual(remaining, timedelta(hours=3, seconds=1))
            self.assertEqual(reviewed.public_token_hash, hashlib.sha256(token.encode()).hexdigest())
            number = self.db.query(RaffleNumber).filter_by(number="582").one()
            self.assertEqual(number.status, "RESERVED")
            self.assertEqual(number.current_order_id, order.id)
        finally:
            settings.PAYMENT_REVIEW_HOURS = original_review_hours

    def test_review_hold_survives_initial_reservation_deadline_and_blocks_repurchase(self) -> None:
        order, token = self.make_order(["582"])
        reviewed = submit_receipt(
            self.db,
            order.id,
            token,
            "proof.jpg",
            "image/jpeg",
            b"\xff\xd8\xffreceipt",
        )
        self.db.rollback()
        reviewed.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        self.db.commit()

        self.assertEqual(expire_stale_reservations(self.db, settings.RAFFLE_ID), [])
        self.db.expire_all()
        self.assertEqual(self.db.get(Order, order.id).status, "PENDING_REVIEW")
        number = self.db.query(RaffleNumber).filter_by(number="582").one()
        self.assertEqual(number.status, "RESERVED")
        with self.assertRaises(HTTPException) as error:
            create_order(
                self.db,
                OrderCreate(buyer_name="Luis", buyer_phone="3007654321", numbers=["582"], privacy_consent=True),
            )
        self.assertEqual(error.exception.status_code, 409)

    def test_expired_review_releases_numbers_but_keeps_receipt_and_audit(self) -> None:
        order, token = self.make_order(["583"])
        reviewed = submit_receipt(
            self.db,
            order.id,
            token,
            "proof.png",
            "image/png",
            b"\x89PNG\r\n\x1a\nreceipt",
        )
        receipt_path = Path(reviewed.receipt.file_path)
        reviewed.payment_review_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        self.db.commit()

        self.assertEqual(expire_stale_reservations(self.db, settings.RAFFLE_ID), [order.id])
        self.db.expire_all()
        expired = self.db.get(Order, order.id)
        number = self.db.query(RaffleNumber).filter_by(number="583").one()
        self.assertEqual(expired.status, "EXPIRED")
        self.assertEqual(number.status, "AVAILABLE")
        self.assertIsNone(number.current_order_id)
        self.assertIsNotNone(expired.receipt)
        self.assertTrue(receipt_path.is_file())
        event = self.db.query(AuditLog).filter_by(entity_id=order.id, action="EXPIRE_ORDER").one()
        self.assertEqual(event.metadata_json["reason"], "review_timeout")

        with self.assertRaises(HTTPException) as error:
            submit_receipt(self.db, order.id, token, "again.jpg", "image/jpeg", b"\xff\xd8\xffagain")
        self.assertEqual(error.exception.status_code, 410)

    def test_admin_cannot_approve_after_review_deadline(self) -> None:
        order, token = self.make_order(["582"])
        reviewed = submit_receipt(
            self.db,
            order.id,
            token,
            "proof.jpg",
            "image/jpeg",
            b"\xff\xd8\xffreceipt",
        )
        reviewed.payment_review_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        self.db.commit()

        with self.assertRaises(HTTPException) as error:
            approve_order(self.db, order.id, admin_id=1)
        self.assertEqual(error.exception.status_code, 409)
        self.db.expire_all()
        self.assertEqual(self.db.get(Order, order.id).status, "EXPIRED")
        self.assertEqual(self.db.query(RaffleNumber).filter_by(number="582").one().status, "AVAILABLE")

    def test_review_action_rechecks_deadline_after_expiry_scan(self) -> None:
        from unittest.mock import patch

        for number, action in (("581", approve_order), ("582", reject_order)):
            order, token = self.make_order([number])
            reviewed = submit_receipt(
                self.db,
                order.id,
                token,
                "proof.jpg",
                "image/jpeg",
                b"\xff\xd8\xffreceipt",
            )
            reviewed.payment_review_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            self.db.commit()

            # Simulate the deadline passing immediately after the preliminary scan.
            with patch("app.services.orders.expire_stale_reservations", return_value=[]):
                with self.assertRaises(HTTPException) as error:
                    action(self.db, order.id, admin_id=1)
            self.assertEqual(error.exception.status_code, 409)
            self.db.expire_all()
            self.assertEqual(self.db.get(Order, order.id).status, "EXPIRED")
            number_row = self.db.query(RaffleNumber).filter_by(number=number).one()
            self.assertEqual(number_row.status, "AVAILABLE")
            self.assertIsNone(number_row.current_order_id)
            self.assertEqual(
                self.db.query(AuditLog).filter_by(
                    entity_id=order.id,
                    action="EXPIRE_ORDER",
                ).one().metadata_json["reason"],
                "review_timeout",
            )

    def test_expired_recovery_hash_is_removed_after_grace_window(self) -> None:
        order = self.add_expired_reservation()
        expire_stale_reservations(self.db, settings.RAFFLE_ID)
        self.db.expire_all()
        order = self.db.get(Order, order.id)
        order.expires_at = datetime.now(timezone.utc) - timedelta(minutes=settings.ORDER_RECOVERY_GRACE_MINUTES + 1)
        self.db.commit()

        expire_stale_reservations(self.db, settings.RAFFLE_ID)
        self.db.expire_all()
        self.assertIsNone(self.db.get(Order, order.id).public_token_hash)

    def test_expired_order_cannot_upload_a_receipt(self) -> None:
        order = self.add_expired_reservation()
        with self.assertRaises(HTTPException) as error:
            submit_receipt(
                self.db,
                order.id,
                "stale-upload-token",
                "receipt.jpg",
                "image/jpeg",
                b"\xff\xd8\xffreceipt",
            )
        self.assertEqual(error.exception.status_code, 410)
        self.db.expire_all()
        self.assertEqual(self.db.get(Order, order.id).status, "EXPIRED")

    def test_receipt_requires_matching_extension_mime_and_file_signature(self) -> None:
        order, token = self.make_order(["582"])
        with self.assertRaises(HTTPException) as error:
            submit_receipt(self.db, order.id, token, "proof.jpg", "image/jpeg", b"%PDF-fake")
        self.assertEqual(error.exception.status_code, 415)
        self.db.rollback()
        current_order = self.db.get(Order, order.id)
        self.assertEqual(current_order.status, "PENDING_PAYMENT")

        webp_order, webp_token = self.make_order(["583"])
        webp = submit_receipt(
            self.db,
            webp_order.id,
            webp_token,
            "proof.webp",
            "image/webp",
            b"RIFF\x04\x00\x00\x00WEBP",
        )
        self.db.rollback()
        self.assertEqual(webp.status, "PENDING_REVIEW")
        self.assertEqual(webp.receipt.mime_type, "image/webp")
        self.assertTrue(webp.receipt.file_path.endswith(".webp"))

    def test_upload_requires_order_token_and_respects_maximum_size(self) -> None:
        order, token = self.make_order(["582"])
        with self.assertRaises(HTTPException) as error:
            submit_receipt(self.db, order.id, "wrong-token", "proof.jpg", "image/jpeg", b"\xff\xd8\xffok")
        self.assertEqual(error.exception.status_code, 401)
        self.db.rollback()

        original_limit = settings.MAX_RECEIPT_SIZE_BYTES
        settings.MAX_RECEIPT_SIZE_BYTES = 4
        try:
            with self.assertRaises(HTTPException) as size_error:
                submit_receipt(self.db, order.id, token, "proof.jpg", "image/jpeg", b"\xff\xd8\xffoversize")
            self.assertEqual(size_error.exception.status_code, 413)
        finally:
            settings.MAX_RECEIPT_SIZE_BYTES = original_limit

    def test_valid_receipt_review_and_approval_marks_number_sold(self) -> None:
        order, token = self.make_order(["582"])
        reviewed = submit_receipt(
            self.db,
            order.id,
            token,
            r"C:\fakepath\proof.jpg",
            "image/jpeg",
            b"\xff\xd8\xffreceipt",
        )
        self.db.rollback()
        self.assertEqual(reviewed.status, "PENDING_REVIEW")
        self.assertEqual(reviewed.receipt.original_filename, "proof.jpg")
        self.assertTrue(Path(reviewed.receipt.file_path).is_file())
        number = self.db.query(RaffleNumber).filter_by(number="582").one()
        self.assertEqual(number.status, "RESERVED")
        self.assertIsNone(number.reserved_until)

        approved = approve_order(self.db, order.id, admin_id=1)
        self.db.rollback()
        number = self.db.query(RaffleNumber).filter_by(number="582").one()
        self.assertEqual(approved.status, "APPROVED")
        self.assertEqual(number.status, "SOLD")
        self.assertEqual(number.current_order_id, order.id)

    def test_rejecting_a_reviewed_order_releases_its_number(self) -> None:
        order, token = self.make_order(["583"])
        submit_receipt(self.db, order.id, token, "proof.png", "image/png", b"\x89PNG\r\n\x1a\nreceipt")
        self.db.rollback()
        rejected = reject_order(self.db, order.id, admin_id=1)
        self.db.rollback()
        number = self.db.query(RaffleNumber).filter_by(number="583").one()
        self.assertEqual(rejected.status, "REJECTED")
        self.assertEqual(number.status, "AVAILABLE")
        self.assertIsNone(number.current_order_id)
        new_order, _token = self.make_order(["583"])
        self.assertEqual(new_order.status, "PENDING_PAYMENT")
        number = self.db.query(RaffleNumber).filter_by(number="583").one()
        self.assertEqual(number.current_order_id, new_order.id)

    def test_expired_order_cannot_be_approved(self) -> None:
        order = self.add_expired_reservation()
        order.status = "EXPIRED"
        self.db.commit()
        with self.assertRaises(HTTPException) as error:
            approve_order(self.db, order.id, admin_id=1)
        self.assertEqual(error.exception.status_code, 409)

    def test_invalid_admin_token_is_rejected(self) -> None:
        scope = {
            "type": "http", "method": "GET", "headers": [], "scheme": "http",
            "path": "/api/admin/auth/me", "raw_path": b"/api/admin/auth/me",
            "query_string": b"", "server": ("test", 80), "client": ("test", 1), "root_path": "",
        }
        with self.assertRaises(HTTPException) as error:
            get_current_admin_user(Request(scope), Response(), self.db)
        self.assertEqual(error.exception.status_code, 401)

    def test_receipt_download_route_requires_admin_dependency(self) -> None:
        route = next(item for item in admin_router.routes if item.path == "/receipts/{receipt_id}/download")
        protected_dependencies = {dependency.call for dependency in route.dependant.dependencies}
        self.assertIn(require_super_admin, protected_dependencies)

    def test_public_api_does_not_expose_order_lookup_by_sequential_id(self) -> None:
        public_paths = {route.path for route in public_router.routes}
        self.assertNotIn("/orders/{order_id}", public_paths)
        self.assertIn("/orders/recovery", public_paths)

    def test_seed_creates_exactly_900_numbers_and_is_idempotent(self) -> None:
        seed_numbers(self.db)
        self.db.rollback()
        seed_numbers(self.db)
        self.db.rollback()
        count = self.db.query(RaffleNumber).filter_by(raffle_id=settings.RAFFLE_ID).count()
        numbers = {row[0] for row in self.db.query(RaffleNumber.number).filter_by(raffle_id=settings.RAFFLE_ID)}
        admins = self.db.query(AdminUser).count()
        self.assertEqual(count, 900)
        self.assertEqual(numbers, {str(number) for number in range(100, 1000)})
        self.assertEqual(admins, 1)


class InMemoryRateLimiterTests(unittest.TestCase):
    def test_allows_limit_then_returns_retry_after_until_window_expires(self) -> None:
        now = 100.0
        limiter = InMemoryRateLimiter(5, 600, clock=lambda: now)

        for _ in range(5):
            self.assertIsNone(limiter.consume("203.0.113.1"))
        self.assertEqual(limiter.consume("203.0.113.1"), 600)

        now += 600
        self.assertIsNone(limiter.consume("203.0.113.1"))

    def test_separates_keys_and_handles_concurrent_requests_atomically(self) -> None:
        from concurrent.futures import ThreadPoolExecutor

        limiter = InMemoryRateLimiter(5, 600, clock=lambda: 100.0)
        self.assertIsNone(limiter.consume("203.0.113.1"))
        self.assertIsNone(limiter.consume("203.0.113.2"))

        with ThreadPoolExecutor(max_workers=20) as pool:
            results = list(pool.map(lambda _index: limiter.consume("198.51.100.1"), range(20)))
        self.assertEqual(sum(result is None for result in results), 5)
        self.assertEqual(sum(result is not None for result in results), 15)


class MigrationTests(unittest.TestCase):
    def test_clean_database_migrates_to_head(self) -> None:
        original_database_url = settings.DATABASE_URL
        original_admin_email = settings.ADMIN_EMAIL
        original_admin_password = settings.ADMIN_PASSWORD
        with tempfile.TemporaryDirectory() as temporary_directory:
            settings.ADMIN_EMAIL = "clean-migration@example.test"
            settings.ADMIN_PASSWORD = "clean-migration-test-password"
            database_path = Path(temporary_directory) / "clean.sqlite"
            settings.DATABASE_URL = f"sqlite:///{database_path.as_posix()}"
            config = Config(str(BACKEND_ROOT / "alembic.ini"))
            command.upgrade(config, "head")
            engine = create_engine(settings.DATABASE_URL)
            try:
                inspector = inspect(engine)
                tables = set(inspector.get_table_names())
                self.assertTrue(
                    {"admin_users", "admin_sessions", "raffles", "raffle_numbers", "orders", "order_items", "payment_receipts", "audit_logs"}
                    .issubset(tables)
                )
                columns = {column["name"] for column in inspector.get_columns("raffle_numbers")}
                self.assertIn("current_order_id", columns)
                order_columns = {column["name"] for column in inspector.get_columns("orders")}
                self.assertIn("public_token_hash", order_columns)
                self.assertIn("sale_type", order_columns)
                self.assertIn("created_by_admin_id", order_columns)
                self.assertIn("privacy_consent_at", order_columns)
                self.assertIn("privacy_policy_version", order_columns)
                self.assertIn("payment_review_expires_at", order_columns)
                with sessionmaker(bind=engine)() as db:
                    seed_numbers(db)
                    seed_numbers(db)
                    self.assertEqual(db.query(RaffleNumber).filter_by(raffle_id=settings.RAFFLE_ID).count(), 900)
                    self.assertEqual(db.query(AdminUser).filter_by(role="SUPER_ADMIN").count(), 1)
                command.check(config)
            finally:
                engine.dispose()
        settings.DATABASE_URL = original_database_url
        settings.ADMIN_EMAIL = original_admin_email
        settings.ADMIN_PASSWORD = original_admin_password

    def test_existing_database_upgrades_without_losing_orders(self) -> None:
        original_database_url = settings.DATABASE_URL
        with tempfile.TemporaryDirectory() as temporary_directory:
            database_path = Path(temporary_directory) / "existing.sqlite"
            settings.DATABASE_URL = f"sqlite:///{database_path.as_posix()}"
            config = Config(str(BACKEND_ROOT / "alembic.ini"))
            command.upgrade(config, "3f7a91c4d2e8")
            engine = create_engine(settings.DATABASE_URL)
            try:
                with engine.begin() as connection:
                    connection.exec_driver_sql(
                        "INSERT INTO raffles (id, name, description, price_per_number, created_at, updated_at) "
                        "VALUES (1, 'Rifa existente', NULL, 10000, '2026-10-01T12:00:00+00:00', '2026-10-01T12:00:00+00:00')"
                    )
                    connection.exec_driver_sql(
                        "INSERT INTO orders (id, raffle_id, buyer_name, buyer_phone, buyer_email, status, total_amount, "
                        "created_at, updated_at, expires_at, public_token_hash, sale_type, payment_method, created_by_admin_id) "
                        "VALUES (41, 1, 'Comprador existente', '3001234567', NULL, 'PENDING_REVIEW', 10000, "
                        "'2026-10-01T12:00:00+00:00', '2026-10-01T12:00:00+00:00', NULL, NULL, 'PUBLIC', 'DAVIPLATA', NULL)"
                    )
                command.upgrade(config, "head")
                with engine.connect() as connection:
                    row = connection.exec_driver_sql(
                        "SELECT id, buyer_name, privacy_consent_at, privacy_policy_version, payment_review_expires_at "
                        "FROM orders WHERE id = 41"
                    ).one()
                    self.assertEqual(row.id, 41)
                    self.assertEqual(row.buyer_name, "Comprador existente")
                    self.assertIsNone(row.privacy_consent_at)
                    self.assertIsNone(row.privacy_policy_version)
                    self.assertEqual(
                        datetime.fromisoformat(row.payment_review_expires_at.replace(" ", "T")).replace(tzinfo=timezone.utc),
                        datetime(2026, 10, 2, 12, 0, tzinfo=timezone.utc),
                    )
                command.check(config)
            finally:
                engine.dispose()
        settings.DATABASE_URL = original_database_url

    def test_draw_deadline_migration_updates_only_active_capped_deadlines(self) -> None:
        class BeforeOldClose(datetime):
            @classmethod
            def now(cls, tz=None):
                instant = datetime(2026, 11, 6, 4, 59, tzinfo=timezone.utc)
                return instant if tz is None else instant.astimezone(tz)

        from alembic.util.pyfiles import load_module_py

        def load_with_historical_clock(module_id, path):
            module = load_module_py(module_id, path)
            if getattr(module, "revision", None) == "b81fe9206d14":
                module.datetime = BeforeOldClose
            return module

        original_database_url = settings.DATABASE_URL
        original_reservation_minutes = settings.RESERVATION_EXPIRE_MINUTES
        original_review_hours = settings.PAYMENT_REVIEW_HOURS
        old_close = "2026-11-06 05:00:00.000000"
        new_close = "2026-11-13 05:00:00.000000"
        with tempfile.TemporaryDirectory() as temporary_directory:
            database_path = Path(temporary_directory) / "draw-deadline.sqlite"
            settings.DATABASE_URL = f"sqlite:///{database_path.as_posix()}"
            settings.RESERVATION_EXPIRE_MINUTES = 15
            settings.PAYMENT_REVIEW_HOURS = 24
            config = Config(str(BACKEND_ROOT / "alembic.ini"))
            command.upgrade(config, "d7e18f4c2b90")
            engine = create_engine(settings.DATABASE_URL)
            try:
                with engine.begin() as connection:
                    connection.exec_driver_sql(
                        "INSERT INTO raffles (id, name, description, price_per_number, created_at, updated_at) "
                        "VALUES (1, 'Rifa', NULL, 10000, '2026-10-01 12:00:00.000000', '2026-10-01 12:00:00.000000')"
                    )
                    orders = [
                        (1, "RESERVATION", "2026-10-01 12:00:00.000000", old_close, None),
                        (2, "PENDING_PAYMENT", "2026-11-06 04:55:00.000000", old_close, None),
                        (3, "PENDING_REVIEW", "2026-10-01 12:00:00.000000", old_close, old_close),
                        (4, "PENDING_REVIEW", "2026-10-01 12:00:00.000000", old_close, old_close),
                        (5, "PENDING_REVIEW", "2026-10-01 12:00:00.000000", old_close, "2026-11-06 04:00:00.000000"),
                        (6, "EXPIRED", "2026-10-01 12:00:00.000000", old_close, None),
                        (7, "APPROVED", "2026-10-01 12:00:00.000000", old_close, None),
                        (8, "REJECTED", "2026-10-01 12:00:00.000000", old_close, old_close),
                        (9, "CANCELLED", "2026-10-01 12:00:00.000000", old_close, None),
                        (10, "RESERVATION", "2026-10-01 12:00:00.000000", "2026-11-05 23:00:00.000000", None),
                    ]
                    for order_id, status, created_at, expires_at, review_expires_at in orders:
                        connection.exec_driver_sql(
                            "INSERT INTO orders (id, public_code, raffle_id, buyer_name, buyer_phone, buyer_email, "
                            "status, total_amount, created_at, updated_at, expires_at, payment_review_expires_at, "
                            "public_token_hash, privacy_consent_at, privacy_policy_version, sale_type, payment_method, "
                            "created_by_admin_id) VALUES (?, ?, 1, 'Comprador', '3001234567', NULL, ?, 10000, ?, ?, ?, ?, "
                            "NULL, NULL, NULL, 'PUBLIC', 'DAVIPLATA', NULL)",
                            (
                                order_id,
                                f"RS-{order_id:016d}",
                                status,
                                created_at,
                                "2026-10-01 12:00:00.000000",
                                expires_at,
                                review_expires_at,
                            ),
                        )
                    receipts = [
                        (3, "2026-11-05 10:00:00.000000"),
                        (4, "2026-11-05 05:00:00.000000"),
                        (5, "2026-11-05 04:00:00.000000"),
                        (8, "2026-11-05 10:00:00.000000"),
                    ]
                    for receipt_id, uploaded_at in receipts:
                        connection.exec_driver_sql(
                            "INSERT INTO payment_receipts (id, order_id, file_path, original_filename, mime_type, "
                            "file_size, status, uploaded_at, reviewed_at, reviewed_by) "
                            "VALUES (?, ?, ?, 'proof.jpg', 'image/jpeg', 100, 'PENDING', ?, NULL, NULL)",
                            (receipt_id, receipt_id, f"receipt-{receipt_id}.jpg", uploaded_at),
                        )
                    for order_id, number_value, status, reserved_until, current_order_id in (
                        (1, "581", "RESERVED", old_close, 1),
                        (2, "582", "RESERVED", old_close, 2),
                        (3, "583", "RESERVED", None, 3),
                        (4, "584", "RESERVED", None, 4),
                    ):
                        connection.exec_driver_sql(
                            "INSERT INTO raffle_numbers (id, raffle_id, number, status, reserved_until, "
                            "current_order_id, created_at, updated_at) VALUES (?, 1, ?, ?, ?, ?, ?, ?)",
                            (
                                order_id,
                                number_value,
                                status,
                                reserved_until,
                                current_order_id,
                                "2026-10-01 12:00:00.000000",
                                "2026-10-01 12:00:00.000000",
                            ),
                        )

                # This historical migration intentionally does nothing after the
                # old close. Keep its pre-close fixture independent of today's date.
                with patch("alembic.util.pyfiles.load_module_py", side_effect=load_with_historical_clock):
                    command.upgrade(config, "head")
                with engine.connect() as connection:
                    rows = {
                        row.id: row
                        for row in connection.exec_driver_sql(
                            "SELECT id, status, buyer_name, total_amount, created_at, updated_at, expires_at, "
                            "payment_review_expires_at FROM orders ORDER BY id"
                        )
                    }
                    self.assertEqual(rows[1].expires_at, new_close)
                    self.assertEqual(rows[2].expires_at, "2026-11-06 05:10:00.000000")
                    self.assertEqual(rows[3].payment_review_expires_at, "2026-11-06 10:00:00.000000")
                    self.assertEqual(rows[3].expires_at, old_close)
                    self.assertEqual(rows[4].payment_review_expires_at, old_close)
                    self.assertEqual(rows[5].payment_review_expires_at, "2026-11-06 04:00:00.000000")
                    for order_id in (6, 7, 8, 9, 10):
                        self.assertEqual(rows[order_id].expires_at, old_close if order_id != 10 else "2026-11-05 23:00:00.000000")
                    self.assertEqual(rows[1].status, "RESERVATION")
                    self.assertEqual(rows[6].status, "EXPIRED")
                    self.assertEqual(rows[7].status, "APPROVED")
                    self.assertEqual(rows[8].status, "REJECTED")
                    self.assertEqual(rows[9].status, "CANCELLED")
                    self.assertEqual(rows[2].buyer_name, "Comprador")
                    self.assertEqual(rows[2].total_amount, 10000)
                    self.assertEqual(rows[2].created_at, "2026-11-06 04:55:00.000000")
                    self.assertEqual(rows[2].updated_at, "2026-10-01 12:00:00.000000")
                    number_deadlines = {
                        row.id: row.reserved_until
                        for row in connection.exec_driver_sql(
                            "SELECT id, reserved_until FROM raffle_numbers ORDER BY id"
                        )
                    }
                    self.assertEqual(number_deadlines[1], new_close)
                    self.assertEqual(number_deadlines[2], "2026-11-06 05:10:00.000000")
                    self.assertIsNone(number_deadlines[3])
                    receipt = connection.exec_driver_sql(
                        "SELECT file_path, original_filename, mime_type, file_size, status, uploaded_at, "
                        "reviewed_at, reviewed_by FROM payment_receipts WHERE order_id = 3"
                    ).one()
                    self.assertEqual(
                        tuple(receipt),
                        (
                            "receipt-3.jpg",
                            "proof.jpg",
                            "image/jpeg",
                            100,
                            "PENDING",
                            "2026-11-05 10:00:00.000000",
                            None,
                            None,
                        ),
                    )
                    self.assertEqual(
                        connection.exec_driver_sql(
                            "SELECT count(*) FROM raffle_draw_deadline_adjustments"
                        ).scalar_one(),
                        3,
                    )
                    self.assertIn("raffle_draw_deadline_adjustments", inspect(engine).get_table_names())

                with engine.begin() as connection:
                    connection.exec_driver_sql("UPDATE orders SET status = 'EXPIRED' WHERE id = 1")
                    connection.exec_driver_sql(
                        "UPDATE raffle_numbers SET status = 'AVAILABLE', reserved_until = NULL, "
                        "current_order_id = NULL WHERE id = 1"
                    )
                command.downgrade(config, "d7e18f4c2b90")
                with engine.connect() as connection:
                    order_one = connection.exec_driver_sql(
                        "SELECT status, expires_at FROM orders WHERE id = 1"
                    ).one()
                    order_two = connection.exec_driver_sql(
                        "SELECT status, expires_at FROM orders WHERE id = 2"
                    ).one()
                    self.assertEqual((order_one.status, order_one.expires_at), ("EXPIRED", new_close))
                    self.assertEqual((order_two.status, order_two.expires_at), ("PENDING_PAYMENT", old_close))
                    number_deadlines = {
                        row.id: (row.status, row.reserved_until, row.current_order_id)
                        for row in connection.exec_driver_sql(
                            "SELECT id, status, reserved_until, current_order_id FROM raffle_numbers ORDER BY id"
                        )
                    }
                    self.assertEqual(number_deadlines[1], ("AVAILABLE", None, None))
                    self.assertEqual(number_deadlines[2], ("RESERVED", old_close, 2))
                    self.assertNotIn("raffle_draw_deadline_adjustments", inspect(engine).get_table_names())
            finally:
                engine.dispose()
        settings.DATABASE_URL = original_database_url
        settings.RESERVATION_EXPIRE_MINUTES = original_reservation_minutes
        settings.PAYMENT_REVIEW_HOURS = original_review_hours


if __name__ == "__main__":
    unittest.main()
