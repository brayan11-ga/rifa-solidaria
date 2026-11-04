from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie
import os
from pathlib import Path
from threading import Barrier
import hashlib
import re

os.environ.setdefault("ENVIRONMENT", "development")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.rate_limiter import InMemoryRateLimiter
from app.core.security import create_session_secret, get_password_hash, hash_session_secret
from app.api.routes import public as public_routes
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.admin_session import AdminSession
from app.models.admin_user import AdminUser
from app.models.audit_log import AuditLog
from app.models.order import Order
from app.models.raffle import Raffle, RaffleNumber


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    database_path = tmp_path / "api.sqlite"
    engine = create_engine(f"sqlite:///{database_path}", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(dbapi_connection, _record):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    # Match the app's real SessionLocal behavior so SQLite's naive UTC
    # timestamps are exercised after each request commits.
    test_sessions = sessionmaker(bind=engine, expire_on_commit=True)
    with test_sessions.begin() as db:
        db.add(Raffle(id=1, name="Rifa de prueba", description=None, price_per_number=10_000))
        db.add_all(RaffleNumber(raffle_id=1, number=str(number), status="AVAILABLE") for number in range(100, 1000))
        db.add(
            AdminUser(
                email="super@example.test",
                display_name="Super Admin",
                password_hash=get_password_hash("secure-super-test-password"),
                role="SUPER_ADMIN",
                is_active=True,
            )
        )
    monkeypatch.setattr(settings, "RECEIPT_STORAGE_DIR", tmp_path / "private-receipts")
    monkeypatch.setattr(settings, "RAFFLE_DRAW_DATE", datetime.now(timezone.utc).date() + timedelta(days=60))
    monkeypatch.setattr(
        public_routes,
        "order_creation_rate_limiter",
        InMemoryRateLimiter(settings.RATE_LIMIT_ORDERS, settings.RATE_LIMIT_WINDOW_SECONDS),
    )

    def override_get_db():
        with test_sessions() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    app.state.test_sessions = test_sessions
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    del app.state.test_sessions
    engine.dispose()


def login(client: TestClient, email: str, password: str) -> None:
    response = client.post("/api/admin/auth/login", data={"username": email, "password": password})
    assert response.status_code == 200
    assert "access_token" not in response.json()


def csrf_headers(client: TestClient) -> dict[str, str]:
    token = client.cookies.get(settings.ADMIN_CSRF_COOKIE)
    assert token
    return {"X-CSRF-Token": token}


def test_public_number_endpoint_lists_nine_hundred_numbers(client: TestClient) -> None:
    raffle_response = client.get("/api/raffles/1")
    assert raffle_response.status_code == 200
    assert raffle_response.json()["id"] == 1

    response = client.get("/api/raffles/1/numbers")
    assert response.status_code == 200
    assert len(response.json()) == 900
    assert response.json()[0]["number"] == "100"
    assert response.json()[-1]["number"] == "999"


def test_public_number_snapshot_needs_no_order_cookie_preserves_blocked_states_and_exposes_no_order_data(client: TestClient) -> None:
    reserved = client.post(
        "/api/orders",
        json={"buyer_name": "Ana Pérez", "buyer_phone": "3001234567", "numbers": ["190"], "privacy_consent": True},
    )
    review = client.post(
        "/api/orders",
        json={"buyer_name": "Luis Gómez", "buyer_phone": "3117654321", "buyer_email": "luis@example.com", "numbers": ["191"], "privacy_consent": True},
    )
    assert reserved.status_code == review.status_code == 201
    uploaded = client.post(
        f"/api/orders/{review.json()['id']}/receipt",
        files={"file": ("private-proof.jpg", b"\xff\xd8\xffprivate-proof", "image/jpeg")},
        headers={"Origin": "http://localhost:5173"},
    )
    assert uploaded.status_code == 200
    sold = client.post(
        "/api/orders",
        json={"buyer_name": "María Díaz", "buyer_phone": "3007654321", "numbers": ["192"], "privacy_consent": True},
    )
    assert sold.status_code == 201
    sold_receipt = client.post(
        f"/api/orders/{sold.json()['id']}/receipt",
        files={"file": ("sold-proof.jpg", b"\xff\xd8\xffsold-proof", "image/jpeg")},
        headers={"Origin": "http://localhost:5173"},
    )
    assert sold_receipt.status_code == 200
    login(client, "super@example.test", "secure-super-test-password")
    approved = client.post(f"/api/admin/orders/{sold.json()['id']}/approve", headers=csrf_headers(client))
    assert approved.status_code == 200

    with client.app.state.test_sessions() as db:
        before_count = db.query(Order).count()
        before_statuses = {
            reserved.json()["id"]: db.get(Order, reserved.json()["id"]).status,
            review.json()["id"]: db.get(Order, review.json()["id"]).status,
            sold.json()["id"]: db.get(Order, sold.json()["id"]).status,
        }

    public_browser = TestClient(app)
    assert settings.ORDER_ACCESS_COOKIE not in public_browser.cookies
    response = public_browser.get("/api/raffles/1/numbers")
    assert response.status_code == 200
    public_numbers = response.json()
    assert all(set(number) == {"id", "number", "status"} for number in public_numbers)
    statuses = {number["number"]: number["status"] for number in public_numbers}
    assert statuses["190"] == "RESERVED"
    assert statuses["191"] == "RESERVED"
    assert statuses["192"] == "SOLD"
    assert "Ana Pérez" not in response.text
    assert "3001234567" not in response.text
    assert "luis@example.com" not in response.text
    assert "private-proof" not in response.text

    with client.app.state.test_sessions() as db:
        assert db.query(Order).count() == before_count
        assert {order_id: db.get(Order, order_id).status for order_id in before_statuses} == before_statuses


def test_order_recovery_without_cookie_is_a_controlled_not_found(client: TestClient) -> None:
    response = client.get("/api/orders/recovery")
    assert response.status_code == 404
    assert response.json() == {"detail": "No recoverable order"}


def test_public_order_accepts_one_and_five_numbers_and_rejects_six_atomically(client: TestClient) -> None:
    def payload(numbers: list[str]) -> dict[str, object]:
        return {
            "buyer_name": "Ana Pérez",
            "buyer_phone": "3001234567",
            "numbers": numbers,
            "privacy_consent": True,
        }

    one = client.post("/api/orders", json=payload(["200"]))
    five = client.post("/api/orders", json=payload(["201", "202", "203", "204", "205"]))
    rejected = client.post("/api/orders", json=payload(["206", "207", "208", "209", "210", "211"]))

    assert one.status_code == 201
    assert five.status_code == 201
    assert rejected.status_code == 422
    with client.app.state.test_sessions() as db:
        assert db.query(Order).count() == 2
        assert len(db.get(Order, five.json()["id"]).items) == 5
    available = {item["number"]: item["status"] for item in client.get("/api/raffles/1/numbers").json()}
    assert all(available[number] == "AVAILABLE" for number in ("206", "207", "208", "209", "210", "211"))


def test_order_creation_rate_limit_is_per_client_and_only_applies_to_post(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(public_routes, "order_creation_rate_limiter", InMemoryRateLimiter(5, 600))
    for number in range(220, 225):
        response = client.post(
            "/api/orders",
            json={"buyer_name": "Ana Pérez", "buyer_phone": "3001234567", "numbers": [str(number)], "privacy_consent": True},
        )
        assert response.status_code == 201

    limited = client.post(
        "/api/orders",
        json={"buyer_name": "Ana Pérez", "buyer_phone": "3001234567", "numbers": ["225"], "privacy_consent": True},
    )
    assert limited.status_code == 429
    assert int(limited.headers["retry-after"]) > 0
    assert client.get("/api/raffles/1/numbers").status_code == 200
    with client.app.state.test_sessions() as db:
        assert db.query(Order).count() == 5
        assert db.query(RaffleNumber).filter_by(raffle_id=1, number="225").one().status == "AVAILABLE"


def test_production_rate_limit_uses_cloudflare_ip_only_after_proxy_validation(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    proxy_secret = "test-proxy-secret-with-more-than-32-bytes"
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "RIFA_PROXY_SECRET", proxy_secret)
    monkeypatch.setattr(public_routes, "order_creation_rate_limiter", InMemoryRateLimiter(1, 600))
    payload = lambda number: {
        "buyer_name": "Ana Pérez",
        "buyer_phone": "3001234567",
        "numbers": [str(number)],
        "privacy_consent": True,
    }

    rejected_proxy = client.post(
        "/api/orders",
        json=payload(230),
        headers={"CF-Connecting-IP": "198.51.100.44", "X-Rifa-Proxy-Secret": "incorrect"},
    )
    assert rejected_proxy.status_code == 403

    trusted_ip_headers = {
        "CF-Connecting-IP": "198.51.100.44",
        "X-Forwarded-For": "198.51.100.99",
        "X-Rifa-Proxy-Secret": proxy_secret,
    }
    first = client.post("/api/orders", json=payload(231), headers=trusted_ip_headers)
    second_same_ip = client.post("/api/orders", json=payload(232), headers=trusted_ip_headers)
    other_ip = client.post(
        "/api/orders",
        json=payload(233),
        headers={"CF-Connecting-IP": "198.51.100.45", "X-Rifa-Proxy-Secret": proxy_secret},
    )
    assert first.status_code == 201
    assert second_same_ip.status_code == 429
    assert other_ip.status_code == 201
    with client.app.state.test_sessions() as db:
        assert db.query(Order).count() == 2
        assert db.query(RaffleNumber).filter_by(raffle_id=1, number="232").one().status == "AVAILABLE"


def test_production_rejects_missing_or_invalid_cloudflare_ip_without_creating_order(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    proxy_secret = "test-proxy-secret-with-more-than-32-bytes"
    monkeypatch.setattr(settings, "RIFA_PROXY_SECRET", proxy_secret)
    payload = {
        "buyer_name": "Ana Pérez",
        "buyer_phone": "3001234567",
        "numbers": ["235"],
        "privacy_consent": True,
    }

    missing_ip = client.post("/api/orders", json=payload, headers={"X-Rifa-Proxy-Secret": proxy_secret})
    invalid_ip = client.post(
        "/api/orders",
        json=payload,
        headers={"X-Rifa-Proxy-Secret": proxy_secret, "CF-Connecting-IP": "not-an-ip"},
    )
    assert missing_ip.status_code == 400
    assert invalid_ip.status_code == 400
    with client.app.state.test_sessions() as db:
        assert db.query(Order).count() == 0
        assert db.query(RaffleNumber).filter_by(raffle_id=1, number="235").one().status == "AVAILABLE"


def test_production_order_without_proxy_secret_is_rejected_before_reserving(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "RIFA_PROXY_SECRET", "test-proxy-secret-with-more-than-32-bytes")
    response = client.post(
        "/api/orders",
        json={"buyer_name": "Ana Pérez", "buyer_phone": "3001234567", "numbers": ["234"], "privacy_consent": True},
        headers={"CF-Connecting-IP": "198.51.100.46"},
    )
    assert response.status_code == 403
    with client.app.state.test_sessions() as db:
        assert db.query(Order).count() == 0
        assert db.query(RaffleNumber).filter_by(raffle_id=1, number="234").one().status == "AVAILABLE"


def test_clear_recovery_does_not_release_or_forget_an_active_reservation(client: TestClient) -> None:
    created = client.post(
        "/api/orders",
        json={"buyer_name": "Ana Pérez", "buyer_phone": "3001234567", "numbers": ["170"], "privacy_consent": True},
    )
    order_id = created.json()["id"]

    untrusted_origin = client.delete("/api/orders/recovery", headers={"Origin": "https://attacker.example"})
    assert untrusted_origin.status_code == 403
    response = client.delete("/api/orders/recovery", headers={"Origin": "http://localhost:5173"})

    assert response.status_code == 409
    assert client.get("/api/orders/recovery").json()["id"] == order_id
    state = next(item for item in client.get("/api/raffles/1/numbers").json() if item["number"] == "170")
    assert state["status"] == "RESERVED"


def test_concurrent_public_orders_cannot_reserve_the_same_number(client: TestClient) -> None:
    gate = Barrier(2)

    def reserve(name: str) -> int:
        gate.wait()
        return client.post(
            "/api/orders",
            json={"buyer_name": name, "buyer_phone": "3001234567", "numbers": ["170"], "privacy_consent": True},
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(reserve, "Ana Pérez"), pool.submit(reserve, "Luis Gómez")]
        statuses = sorted(future.result() for future in futures)
    assert statuses == [201, 409]
    number = next(item for item in client.get("/api/raffles/1/numbers").json() if item["number"] == "170")
    assert number["status"] == "RESERVED"


def test_order_recovery_survives_a_new_browser_session_without_exposing_token_or_pii(client: TestClient) -> None:
    created = client.post(
        "/api/orders",
        json={"buyer_name": "Ana Pérez", "buyer_phone": "3001234567", "numbers": ["171", "172"], "privacy_consent": True},
    )
    assert created.status_code == 201
    created_data = created.json()
    assert "upload_token" not in created_data
    assert "buyer_name" not in created_data
    assert "buyer_phone" not in created_data
    cookie = next(item for item in client.cookies.jar if item.name == settings.ORDER_ACCESS_COOKIE)
    assert cookie.has_nonstandard_attr("HttpOnly")
    assert cookie.path == "/api/orders"
    assert cookie.expires is not None

    reopened_browser = TestClient(app)
    reopened_browser.cookies.update(client.cookies)
    recovered = reopened_browser.get("/api/orders/recovery")
    assert recovered.status_code == 200
    data = recovered.json()
    assert data["id"] == created_data["id"]
    assert [item["number"] for item in data["items"]] == ["171", "172"]
    assert data["total_amount"] == 20_000
    assert data["status"] == "PENDING_PAYMENT"
    assert "upload_token" not in data
    assert "buyer_email" not in data
    assert datetime.fromisoformat(data["expires_at"].replace("Z", "+00:00")).utcoffset() == timedelta(0)
    assert datetime.fromisoformat(data["server_time"].replace("Z", "+00:00")).utcoffset() == timedelta(0)
    remaining = (
        datetime.fromisoformat(data["expires_at"].replace("Z", "+00:00"))
        - datetime.fromisoformat(data["server_time"].replace("Z", "+00:00"))
    ).total_seconds()
    assert 0 < remaining <= settings.RESERVATION_EXPIRE_MINUTES * 60


def test_explicit_reservation_is_private_unpaid_and_visible_to_admin(client: TestClient) -> None:
    created = client.post(
        "/api/orders",
        json={
            "buyer_name": "Ana Pérez",
            "buyer_phone": "3001234567",
            "buyer_email": "ana@example.com",
            "numbers": ["173", "174"],
            "privacy_consent": True,
            "purchase_mode": "RESERVE",
        },
    )
    assert created.status_code == 201, created.text
    order = created.json()
    assert order["status"] == "RESERVATION"
    deadline = datetime.fromisoformat(order["expires_at"].replace("Z", "+00:00"))
    local_deadline = deadline.astimezone(timezone(timedelta(hours=-5)))
    assert local_deadline.date().isoformat() == (settings.RAFFLE_DRAW_DATE + timedelta(days=1)).isoformat()
    assert (local_deadline.hour, local_deadline.minute, local_deadline.second) == (0, 0, 0)
    assert "buyer_name" not in order and "buyer_phone" not in order and "buyer_email" not in order
    assert "upload_token" not in order
    states = {number["number"]: number["status"] for number in client.get("/api/raffles/1/numbers").json()}
    assert states["173"] == states["174"] == "RESERVED"

    ticket_client = TestClient(app)
    ticket = ticket_client.post("/api/orders/lookup", json={"code": order["public_code"]})
    assert ticket.status_code == 200
    assert ticket.json()["status"] == "RESERVATION"
    assert ticket.json()["expires_at"] == order["expires_at"]
    assert "buyer_name" not in ticket.json() and "buyer_phone" not in ticket.json()
    assert "receipt" not in ticket.json() and "audit" not in ticket.json()

    login(client, "super@example.test", "secure-super-test-password")
    admin_list = client.get("/api/admin/orders?order_status=RESERVATION")
    assert admin_list.status_code == 200
    assert any(item["public_code"] == order["public_code"] for item in admin_list.json())
    assert next(item for item in admin_list.json() if item["public_code"] == order["public_code"])["expires_at"]


def test_public_ticket_lookup_uses_random_code_without_private_key_or_personal_data(client: TestClient) -> None:
    created = client.post(
        "/api/orders",
        json={"buyer_name": "Ana Pérez", "buyer_phone": "3001234567", "buyer_email": "ana@example.com", "numbers": ["174"], "privacy_consent": True},
    )
    assert created.status_code == 201
    order = created.json()
    code = order["public_code"]
    assert len(code) == 19
    assert re.fullmatch(r"RS-[A-HJ-NP-Z2-9]{16}", code)
    assert "ticket_lookup_key" not in order

    public_browser = TestClient(app)
    lookup = public_browser.post(
        "/api/orders/lookup",
        json={"code": code},
    )
    assert lookup.status_code == 200
    assert lookup.json()["code"] == code
    assert lookup.json()["status"] == "PENDING_PAYMENT"
    assert [item["number"] for item in lookup.json()["items"]] == ["174"]
    assert set(lookup.json()) == {"code", "status", "total_amount", "created_at", "expires_at", "items"}
    assert "buyer_name" not in lookup.json()
    assert "buyer_phone" not in lookup.json()
    assert "buyer_email" not in lookup.json()
    assert "receipt" not in lookup.json()
    assert "audit" not in lookup.json()

    nonexistent = public_browser.post("/api/orders/lookup", json={"code": "RS-AAAAAAAAAAAAAAAA"})
    assert nonexistent.status_code == 404
    old_sequential_code = public_browser.post("/api/orders/lookup", json={"code": f"RS-{order['id']:06d}"})
    assert old_sequential_code.status_code == 422
    purchased_number_is_not_a_lookup_code = public_browser.post("/api/orders/lookup", json={"code": "174"})
    assert purchased_number_is_not_a_lookup_code.status_code == 422


def test_ticket_lookup_remains_independent_when_new_order_replaces_recovery_cookie(client: TestClient) -> None:
    first = client.post(
        "/api/orders",
        json={"buyer_name": "Ana Pérez", "buyer_phone": "3001234567", "numbers": ["175"], "privacy_consent": True},
    ).json()
    first_upload = client.post(
        f"/api/orders/{first['id']}/receipt",
        files={"file": ("proof.jpg", b"\xff\xd8\xfffirst", "image/jpeg")},
        headers={"Origin": "http://localhost:5173"},
    )
    assert first_upload.status_code == 200
    first_code = first["public_code"]
    assert first_upload.json()["status"] == "PENDING_REVIEW"
    assert "ticket_lookup_key" not in first_upload.json()

    second = client.post(
        "/api/orders",
        json={"buyer_name": "Ana Pérez", "buyer_phone": "3001234567", "numbers": ["176"], "privacy_consent": True},
    )
    assert second.status_code == 201
    assert second.json()["id"] > first["id"]
    assert second.json()["public_code"] != first_code
    assert client.get("/api/orders/recovery").json()["id"] == second.json()["id"]

    historical = TestClient(app).post(
        "/api/orders/lookup",
        json={"code": first_code},
    )
    assert historical.status_code == 200
    assert historical.json()["status"] == "PENDING_REVIEW"
    assert historical.json()["code"] == first_code
    with client.app.state.test_sessions() as db:
        assert db.get(Order, first["id"]).status == "PENDING_REVIEW"
        assert db.get(Order, second.json()["id"]).status == "PENDING_PAYMENT"


def test_public_ticket_status_lookup_reflects_approval_rejection_and_review_expiry(client: TestClient) -> None:
    def create_review_order(number: str) -> dict:
        created = client.post(
            "/api/orders",
            json={"buyer_name": "Ana Pérez", "buyer_phone": "3001234567", "numbers": [number], "privacy_consent": True},
        )
        assert created.status_code == 201
        order = created.json()
        uploaded = client.post(
            f"/api/orders/{order['id']}/receipt",
            files={"file": ("proof.jpg", b"\xff\xd8\xffimage", "image/jpeg")},
            headers={"Origin": "http://localhost:5173"},
        )
        assert uploaded.status_code == 200
        assert "ticket_lookup_key" not in uploaded.json()
        return order

    approved_order = create_review_order("180")
    rejected_order = create_review_order("181")
    expired_order = create_review_order("182")

    login(client, "super@example.test", "secure-super-test-password")
    assert client.post(f"/api/admin/orders/{approved_order['id']}/approve", headers=csrf_headers(client)).status_code == 200
    assert client.post(f"/api/admin/orders/{rejected_order['id']}/reject", headers=csrf_headers(client)).status_code == 200
    with client.app.state.test_sessions() as db:
        order = db.get(Order, expired_order["id"])
        order.payment_review_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()

    public_browser = TestClient(app)
    def read_status(order: dict) -> str:
        response = public_browser.post(
            "/api/orders/lookup",
            json={"code": order["public_code"]},
        )
        assert response.status_code == 200
        return response.json()["status"]

    assert read_status(approved_order) == "APPROVED"
    assert read_status(rejected_order) == "REJECTED"
    assert read_status(expired_order) == "EXPIRED"
    number_statuses = {item["number"]: item["status"] for item in client.get("/api/raffles/1/numbers").json()}
    assert number_statuses["180"] == "SOLD"
    assert number_statuses["181"] == number_statuses["182"] == "AVAILABLE"


def test_public_ticket_lookup_shows_initially_expired_order_and_released_number(client: TestClient) -> None:
    created = client.post(
        "/api/orders",
        json={"buyer_name": "Ana Pérez", "buyer_phone": "3001234567", "numbers": ["183"], "privacy_consent": True},
    )
    assert created.status_code == 201
    order = created.json()
    with client.app.state.test_sessions() as db:
        stored_order = db.get(Order, order["id"])
        stored_order.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()

    ticket = TestClient(app).post("/api/orders/lookup", json={"code": order["public_code"]})
    assert ticket.status_code == 200
    assert ticket.json()["status"] == "EXPIRED"
    assert set(ticket.json()) == {"code", "status", "total_amount", "created_at", "expires_at", "items"}
    number = next(item for item in client.get("/api/raffles/1/numbers").json() if item["number"] == "183")
    assert number["status"] == "AVAILABLE"


def test_receipt_recovery_retains_ticket_and_refreshes_status_after_admin_decision(client: TestClient) -> None:
    created = client.post(
        "/api/orders",
        json={
            "buyer_name": "Ana Pérez",
            "buyer_phone": "3001234567",
            "buyer_email": "ana@example.com",
            "numbers": ["181", "182"],
            "privacy_consent": True,
        },
    )
    assert created.status_code == 201
    assert "buyer_name" not in created.json()
    order_id = created.json()["id"]
    raw_cookie = client.cookies.get(settings.ORDER_ACCESS_COOKIE)
    with client.app.state.test_sessions() as db:
        order = db.get(Order, order_id)
        assert order.public_token_hash == hashlib.sha256(raw_cookie.encode()).hexdigest()

    upload = client.post(
        f"/api/orders/{order_id}/receipt",
        files={"file": ("proof.jpg", b"\xff\xd8\xffproof", "image/jpeg")},
        headers={"Origin": "http://localhost:5173"},
    )
    assert upload.status_code == 200
    ticket = upload.json()
    assert ticket["status"] == "PENDING_REVIEW"
    assert ticket["buyer_name"] == "Ana Pérez"
    assert ticket["buyer_phone"] == "3001234567"
    assert ticket["buyer_email"] == "ana@example.com"
    assert ticket["payment_review_expires_at"]
    expected_cookie_age = (settings.PAYMENT_REVIEW_HOURS * 60 + settings.ORDER_RECOVERY_GRACE_MINUTES) * 60
    cookie_age = int(re.search(r"Max-Age=(\d+)", upload.headers["set-cookie"]).group(1))
    assert expected_cookie_age - 1 <= cookie_age <= expected_cookie_age

    reopened_browser = TestClient(app)
    reopened_browser.cookies.update(client.cookies)
    recovered = reopened_browser.get("/api/orders/recovery")
    assert recovered.status_code == 200
    assert recovered.json()["status"] == "PENDING_REVIEW"
    assert recovered.json()["buyer_name"] == "Ana Pérez"
    assert [item["number"] for item in recovered.json()["items"]] == ["181", "182"]

    login(client, "super@example.test", "secure-super-test-password")
    approved = client.post(f"/api/admin/orders/{order_id}/approve", headers=csrf_headers(client))
    assert approved.status_code == 200
    confirmed_ticket = client.get("/api/orders/recovery")
    assert confirmed_ticket.status_code == 200
    assert confirmed_ticket.json()["status"] == "APPROVED"
    assert confirmed_ticket.json()["buyer_name"] == "Ana Pérez"
    states = {item["number"]: item["status"] for item in client.get("/api/raffles/1/numbers").json()}
    assert states["181"] == "SOLD"
    assert states["182"] == "SOLD"


def test_expired_payment_review_is_recovered_as_expired_ticket_and_receipt_stays_private(client: TestClient) -> None:
    created = client.post(
        "/api/orders",
        json={"buyer_name": "Ana Pérez", "buyer_phone": "3001234567", "numbers": ["183"], "privacy_consent": True},
    )
    order_id = created.json()["id"]
    upload = client.post(
        f"/api/orders/{order_id}/receipt",
        files={"file": ("proof.jpg", b"\xff\xd8\xffproof", "image/jpeg")},
        headers={"Origin": "http://localhost:5173"},
    )
    assert upload.status_code == 200
    receipt_id = upload.json()["receipt"]["id"]
    with client.app.state.test_sessions() as db:
        order = db.get(Order, order_id)
        order.payment_review_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()

    recovered = client.get("/api/orders/recovery")
    assert recovered.status_code == 200
    assert recovered.json()["status"] == "EXPIRED"
    assert recovered.json()["buyer_name"] == "Ana Pérez"
    assert recovered.json()["receipt"]["id"] == receipt_id
    state = next(item for item in client.get("/api/raffles/1/numbers").json() if item["number"] == "183")
    assert state["status"] == "AVAILABLE"
    assert client.get(f"/api/admin/receipts/{receipt_id}/download").status_code == 401
    cleared = client.delete("/api/orders/recovery", headers={"Origin": "http://localhost:5173"})
    assert cleared.status_code == 204
    next_order = client.post(
        "/api/orders",
        json={"buyer_name": "Ana Pérez", "buyer_phone": "3001234567", "numbers": ["183"], "privacy_consent": True},
    )
    assert next_order.status_code == 201
    assert next_order.json()["id"] > order_id
    with client.app.state.test_sessions() as db:
        expired_order = db.get(Order, order_id)
        assert expired_order.status == "EXPIRED"
        assert expired_order.receipt is not None


def test_approved_order_can_start_a_new_purchase_without_changing_history(client: TestClient) -> None:
    created = client.post(
        "/api/orders",
        json={"buyer_name": "Ana Pérez", "buyer_phone": "3001234567", "numbers": ["184"], "privacy_consent": True},
    )
    order_id = created.json()["id"]
    uploaded = client.post(
        f"/api/orders/{order_id}/receipt",
        files={"file": ("proof.pdf", b"%PDF-1.4\nproof", "application/pdf")},
        headers={"Origin": "http://localhost:5173"},
    )
    assert uploaded.status_code == 200
    login(client, "super@example.test", "secure-super-test-password")
    approved = client.post(f"/api/admin/orders/{order_id}/approve", headers=csrf_headers(client))
    assert approved.status_code == 200
    assert client.get(f"/api/admin/orders/{order_id}").json()["status"] == "APPROVED"

    receipt_id = uploaded.json()["receipt"]["id"]
    assert TestClient(app).get(f"/api/admin/receipts/{receipt_id}/preview").status_code == 401
    pdf_preview = client.get(f"/api/admin/receipts/{receipt_id}/preview")
    assert pdf_preview.status_code == 200
    assert pdf_preview.headers["content-type"] == "application/pdf"
    assert pdf_preview.headers["content-disposition"].startswith("inline;")
    assert pdf_preview.content == b"%PDF-1.4\nproof"

    closed = client.delete("/api/orders/recovery", headers={"Origin": "http://localhost:5173"})
    assert closed.status_code == 204
    replacement = client.post(
        "/api/orders",
        json={"buyer_name": "Luis Gómez", "buyer_phone": "3007654321", "numbers": ["185"], "privacy_consent": True},
    )
    assert replacement.status_code == 201
    assert replacement.json()["id"] > order_id
    assert client.get("/api/orders/recovery").json()["id"] == replacement.json()["id"]
    with client.app.state.test_sessions() as db:
        previous_order = db.get(Order, order_id)
        assert previous_order.status == "APPROVED"
        assert previous_order.receipt is not None
        assert db.query(RaffleNumber).filter_by(number="184", status="SOLD").count() == 1


def test_webp_receipt_is_previewable_only_through_the_admin_route(client: TestClient) -> None:
    created = client.post(
        "/api/orders",
        json={"buyer_name": "Ana Pérez", "buyer_phone": "3001234567", "numbers": ["186"], "privacy_consent": True},
    )
    order_id = created.json()["id"]
    webp_bytes = b"RIFF\x04\x00\x00\x00WEBP"
    upload = client.post(
        f"/api/orders/{order_id}/receipt",
        files={"file": ("proof.webp", webp_bytes, "image/webp")},
        headers={"Origin": "http://localhost:5173"},
    )
    assert upload.status_code == 200
    receipt_id = upload.json()["receipt"]["id"]
    assert TestClient(app).get(f"/api/admin/receipts/{receipt_id}/preview").status_code == 401

    login(client, "super@example.test", "secure-super-test-password")
    preview = client.get(f"/api/admin/receipts/{receipt_id}/preview")
    assert preview.status_code == 200
    assert preview.headers["content-type"] == "image/webp"
    assert preview.headers["content-disposition"].startswith("inline;")
    assert preview.content == webp_bytes


def test_invalid_or_another_orders_cookie_cannot_recover_or_upload(client: TestClient) -> None:
    first = TestClient(app)
    second = TestClient(app)
    first_order = first.post(
        "/api/orders",
        json={"buyer_name": "Ana Pérez", "buyer_phone": "3001234567", "numbers": ["173"], "privacy_consent": True},
    ).json()
    second_order = second.post(
        "/api/orders",
        json={"buyer_name": "Luis Gómez", "buyer_phone": "3007654321", "numbers": ["174"], "privacy_consent": True},
    ).json()

    wrong_order_upload = first.post(
        f"/api/orders/{second_order['id']}/receipt",
        files={"file": ("proof.jpg", b"\xff\xd8\xffproof", "image/jpeg")},
        headers={"Origin": "http://localhost:5173"},
    )
    assert wrong_order_upload.status_code == 401
    assert first.get("/api/orders/recovery").json()["id"] == first_order["id"]
    assert second.get("/api/orders/recovery").json()["id"] == second_order["id"]

    invalid = TestClient(app)
    invalid.cookies.set(settings.ORDER_ACCESS_COOKIE, "not-a-valid-order-secret")
    assert invalid.get("/api/orders/recovery").status_code == 404


def test_expired_recovery_releases_numbers_and_clears_cookie(client: TestClient) -> None:
    created = client.post(
        "/api/orders",
        json={"buyer_name": "Ana Pérez", "buyer_phone": "3001234567", "numbers": ["175"], "privacy_consent": True},
    )
    order_id = created.json()["id"]
    with client.app.state.test_sessions() as db:
        order = db.get(Order, order_id)
        order.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()

    response = client.get("/api/orders/recovery")
    assert response.status_code == 410
    assert response.json()["detail"]["code"] == "RESERVATION_EXPIRED"
    state = next(item for item in client.get("/api/raffles/1/numbers").json() if item["number"] == "175")
    assert state["status"] == "AVAILABLE"
    with client.app.state.test_sessions() as db:
        order = db.get(Order, order_id)
        assert order.status == "EXPIRED"
        assert order.public_token_hash is None


def test_receipt_upload_after_expiry_is_rejected_and_releases_reservation(client: TestClient) -> None:
    created = client.post(
        "/api/orders",
        json={"buyer_name": "Ana Pérez", "buyer_phone": "3001234567", "numbers": ["176"], "privacy_consent": True},
    )
    order_id = created.json()["id"]
    with client.app.state.test_sessions() as db:
        order = db.get(Order, order_id)
        order.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()

    upload = client.post(
        f"/api/orders/{order_id}/receipt",
        files={"file": ("proof.jpg", b"\xff\xd8\xffproof", "image/jpeg")},
        headers={"Origin": "http://localhost:5173"},
    )
    assert upload.status_code == 410
    state = next(item for item in client.get("/api/raffles/1/numbers").json() if item["number"] == "176")
    assert state["status"] == "AVAILABLE"


def test_public_order_requires_explicit_privacy_authorization(client: TestClient) -> None:
    response = client.post(
        "/api/orders",
        json={"buyer_name": "Ana Pérez", "buyer_phone": "3001234567", "numbers": ["177"], "privacy_consent": False},
        headers={
            "X-Rifa-Proxy-Secret": "test-proxy-secret-with-more-than-32-bytes",
        },
    )
    assert response.status_code == 422


def test_order_cookie_is_secure_in_production(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")

    monkeypatch.setattr(
        settings,
        "RIFA_PROXY_SECRET",
        "test-proxy-secret-with-more-than-32-bytes",
    )

    response = client.post(
        "/api/orders",
        json={
            "buyer_name": "Ana Pérez",
            "buyer_phone": "3001234567",
            "numbers": ["178"],
            "privacy_consent": True,
        },
        headers={
            "X-Rifa-Proxy-Secret": "test-proxy-secret-with-more-than-32-bytes",
            "CF-Connecting-IP": "198.51.100.47",
        },
    )

    assert response.status_code == 201

    cookie = next(
        item
        for item in client.cookies.jar
        if item.name == settings.ORDER_ACCESS_COOKIE
    )

    assert cookie.secure is True


def test_receipt_cookie_rejects_untrusted_origin(client: TestClient) -> None:
    created = client.post(
        "/api/orders",
        json={"buyer_name": "Ana Pérez", "buyer_phone": "3001234567", "numbers": ["179"], "privacy_consent": True},
    )
    response = client.post(
        f"/api/orders/{created.json()['id']}/receipt",
        files={"file": ("proof.jpg", b"\xff\xd8\xffproof", "image/jpeg")},
        headers={"Origin": "https://attacker.example"},
    )
    assert response.status_code == 403
    state = next(item for item in client.get("/api/raffles/1/numbers").json() if item["number"] == "179")
    assert state["status"] == "RESERVED"


def test_persistent_cookie_session_and_csrf_protection(client: TestClient) -> None:
    login(client, "super@example.test", "secure-super-test-password")
    session_cookie = next(cookie for cookie in client.cookies.jar if cookie.name == settings.ADMIN_SESSION_COOKIE)
    csrf_cookie = next(cookie for cookie in client.cookies.jar if cookie.name == settings.ADMIN_CSRF_COOKIE)
    assert session_cookie.has_nonstandard_attr("HttpOnly")
    assert session_cookie.expires is not None
    assert csrf_cookie.has_nonstandard_attr("HttpOnly") is False

    restored = TestClient(app)
    restored.cookies.update(client.cookies)
    assert restored.get("/api/admin/auth/me").status_code == 200
    assert restored.post("/api/admin/sales/manual", json={}).status_code == 403
    logout = restored.post("/api/admin/auth/logout", headers=csrf_headers(restored))
    assert logout.status_code == 204
    deleted_headers = logout.headers.get_list("set-cookie")
    assert len(deleted_headers) == 2
    deleted_cookies = SimpleCookie()
    for header in deleted_headers:
        deleted_cookies.load(header)
    assert set(deleted_cookies) == {settings.ADMIN_SESSION_COOKIE, settings.ADMIN_CSRF_COOKIE}
    assert all(cookie["max-age"] == "0" for cookie in deleted_cookies.values())
    assert settings.ADMIN_SESSION_COOKIE not in restored.cookies
    assert settings.ADMIN_CSRF_COOKIE not in restored.cookies
    assert restored.get("/api/admin/auth/me").status_code == 401
    assert client.post("/api/admin/sales/manual", json={}, headers=csrf_headers(client)).status_code == 401


@pytest.mark.parametrize("environment", ["development", "production"])
@pytest.mark.parametrize("method", ["GET", "POST"])
def test_admin_requests_renew_session_and_csrf_cookies(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, environment: str, method: str
) -> None:
    monkeypatch.setattr(settings, "ENVIRONMENT", environment)
    client.base_url = "https://testserver"
    login(client, "super@example.test", "secure-super-test-password")
    previous_expiry = int((datetime.now(timezone.utc) + timedelta(hours=1)).timestamp())
    for cookie in client.cookies.jar:
        if cookie.name in {settings.ADMIN_SESSION_COOKIE, settings.ADMIN_CSRF_COOKIE}:
            cookie.expires = previous_expiry
    session_secret = client.cookies.get(settings.ADMIN_SESSION_COOKIE)
    csrf_secret = client.cookies.get(settings.ADMIN_CSRF_COOKIE)
    with client.app.state.test_sessions.begin() as db:
        session = db.query(AdminSession).one()
        session.expires_at = datetime.fromtimestamp(previous_expiry, timezone.utc)
        previous_csrf_hash = session.csrf_token_hash

    if method == "GET":
        response = client.get("/api/admin/auth/me")
        assert response.status_code == 200
    else:
        response = client.post(
            "/api/admin/sales/manual",
            json={"buyer_name": "Venta de prueba", "buyer_phone": "3001234567", "numbers": ["105"], "payment_method": "CASH"},
            headers=csrf_headers(client),
        )
        assert response.status_code == 201

    renewed_cookies = SimpleCookie()
    for header in response.headers.get_list("set-cookie"):
        renewed_cookies.load(header)
    assert set(renewed_cookies) == {settings.ADMIN_SESSION_COOKIE, settings.ADMIN_CSRF_COOKIE}
    for name in (settings.ADMIN_SESSION_COOKIE, settings.ADMIN_CSRF_COOKIE):
        cookie = renewed_cookies[name]
        assert cookie["path"] == "/"
        assert cookie["samesite"] == "lax"
        assert bool(cookie["secure"]) is (environment == "production")
        assert bool(cookie["httponly"]) is (name == settings.ADMIN_SESSION_COOKIE)
        assert cookie["domain"] == ""
        assert cookie["expires"]
        assert settings.ADMIN_SESSION_DAYS * 86400 - 2 <= int(cookie["max-age"]) <= settings.ADMIN_SESSION_DAYS * 86400
    session_cookie = next(cookie for cookie in client.cookies.jar if cookie.name == settings.ADMIN_SESSION_COOKIE)
    csrf_cookie = next(cookie for cookie in client.cookies.jar if cookie.name == settings.ADMIN_CSRF_COOKIE)
    assert session_cookie.value == session_secret
    assert csrf_cookie.value == csrf_secret
    assert session_cookie.expires > previous_expiry + timedelta(days=settings.ADMIN_SESSION_DAYS - 2).total_seconds()
    assert abs(session_cookie.expires - csrf_cookie.expires) <= 1
    with client.app.state.test_sessions() as db:
        session = db.query(AdminSession).one()
        assert session.csrf_token_hash == previous_csrf_hash == hash_session_secret(csrf_cookie.value)
        assert abs(session.expires_at.replace(tzinfo=timezone.utc).timestamp() - csrf_cookie.expires) <= 2


def test_expired_csrf_cookie_requires_login_while_session_remains_valid(client: TestClient) -> None:
    login(client, "super@example.test", "secure-super-test-password")
    stale_headers = csrf_headers(client)
    csrf_cookie = next(cookie for cookie in client.cookies.jar if cookie.name == settings.ADMIN_CSRF_COOKIE)
    csrf_cookie.expires = int((datetime.now(timezone.utc) - timedelta(seconds=1)).timestamp())
    client.cookies.jar.clear_expired_cookies()
    assert settings.ADMIN_SESSION_COOKIE in client.cookies
    assert settings.ADMIN_CSRF_COOKIE not in client.cookies

    restored = client.get("/api/admin/auth/me")
    assert restored.status_code == 200
    assert settings.ADMIN_CSRF_COOKIE not in client.cookies
    renewed_cookies = SimpleCookie()
    for header in restored.headers.get_list("set-cookie"):
        renewed_cookies.load(header)
    assert set(renewed_cookies) == {settings.ADMIN_SESSION_COOKIE}
    body = {"buyer_name": "Venta de prueba", "buyer_phone": "3001234567", "numbers": ["105"], "payment_method": "CASH"}
    for headers in ({}, stale_headers):
        rejected = client.post("/api/admin/sales/manual", json=body, headers=headers)
        assert rejected.status_code == 403
        assert rejected.json() == {"detail": "La verificación de seguridad falló. Recarga la página."}
        assert settings.ADMIN_CSRF_COOKIE not in client.cookies
    assert client.post("/api/admin/auth/logout", headers=stale_headers).status_code == 403

    login(client, "super@example.test", "secure-super-test-password")
    assert client.post("/api/admin/sales/manual", json=body, headers=csrf_headers(client)).status_code == 201


@pytest.mark.parametrize("csrf_failure", ["missing_header", "missing_cookie", "mismatched_header", "unbound_pair"])
def test_manual_sale_rejects_invalid_csrf(client: TestClient, csrf_failure: str) -> None:
    login(client, "super@example.test", "secure-super-test-password")
    headers = csrf_headers(client)
    if csrf_failure == "missing_header":
        headers = {}
    elif csrf_failure == "missing_cookie":
        client.cookies.delete(settings.ADMIN_CSRF_COOKIE)
    elif csrf_failure == "mismatched_header":
        headers["X-CSRF-Token"] = create_session_secret()
    else:
        csrf_cookie = next(cookie for cookie in client.cookies.jar if cookie.name == settings.ADMIN_CSRF_COOKIE)
        csrf_cookie.value = create_session_secret()
        headers["X-CSRF-Token"] = csrf_cookie.value

    response = client.post(
        "/api/admin/sales/manual",
        json={"buyer_name": "Venta de prueba", "buyer_phone": "3001234567", "numbers": ["105"], "payment_method": "CASH"},
        headers=headers,
    )
    assert response.status_code == 403
    assert response.json() == {"detail": "La verificación de seguridad falló. Recarga la página."}
    assert "set-cookie" not in response.headers
    with client.app.state.test_sessions() as db:
        assert db.query(Order).count() == 0


def test_admin_read_does_not_renew_csrf_cookie_unbound_to_session(client: TestClient) -> None:
    login(client, "super@example.test", "secure-super-test-password")
    csrf_cookie = next(cookie for cookie in client.cookies.jar if cookie.name == settings.ADMIN_CSRF_COOKIE)
    csrf_cookie.value = create_session_secret()
    csrf_cookie.expires = int((datetime.now(timezone.utc) + timedelta(hours=1)).timestamp())
    previous_expiry = csrf_cookie.expires

    response = client.get("/api/admin/auth/me")
    assert response.status_code == 200
    renewed_cookies = SimpleCookie()
    for header in response.headers.get_list("set-cookie"):
        renewed_cookies.load(header)
    assert set(renewed_cookies) == {settings.ADMIN_SESSION_COOKIE}
    assert csrf_cookie.expires == previous_expiry


def test_manual_sale_creates_approved_order_and_blocks_number(client: TestClient) -> None:
    login(client, "super@example.test", "secure-super-test-password")
    payload = {
        "buyer_name": "Ana Pérez",
        "buyer_phone": "3001234567",
        "numbers": ["105", "106"],
        "payment_method": "CASH",
    }
    response = client.post("/api/admin/sales/manual", json=payload, headers=csrf_headers(client))
    assert response.status_code == 201
    sale = response.json()
    assert sale["status"] == "APPROVED"
    assert sale["sale_type"] == "MANUAL"
    assert sale["public_code"].startswith("RS-")
    assert sale["payment_method"] == "CASH"
    assert [item["number"] for item in sale["items"]] == ["105", "106"]
    numbers = client.get("/api/raffles/1/numbers").json()
    assert {item["number"]: item["status"] for item in numbers if item["number"] in {"105", "106"}} == {
        "105": "SOLD", "106": "SOLD"
    }
    duplicate = client.post("/api/admin/sales/manual", json=payload, headers=csrf_headers(client))
    assert duplicate.status_code == 409
    sales = client.get("/api/admin/sales").json()
    assert len(sales) == 1
    public_ticket = TestClient(app).post("/api/orders/lookup", json={"code": sale["public_code"]})
    assert public_ticket.status_code == 200
    assert public_ticket.json()["status"] == "APPROVED"
    assert [item["number"] for item in public_ticket.json()["items"]] == ["105", "106"]


def test_concurrent_public_orders_cannot_reserve_the_same_number(client: TestClient) -> None:
    second_client = TestClient(app)
    gate = Barrier(2)
    payload = {
        "buyer_name": "Comprador de prueba",
        "buyer_phone": "3001234567",
        "numbers": ["129", "130"],
        "privacy_consent": True,
    }

    def reserve(test_client: TestClient) -> int:
        gate.wait()
        return test_client.post("/api/orders", json=payload).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(reserve, client), pool.submit(reserve, second_client)]
        statuses = sorted(future.result() for future in futures)

    assert statuses == [201, 409]
    with client.app.state.test_sessions() as db:
        assert db.query(Order).filter(Order.status == "PENDING_PAYMENT").count() == 1
        for number in ("129", "130"):
            row = db.query(RaffleNumber).filter_by(raffle_id=1, number=number).one()
            assert row.status == "RESERVED"
            assert row.current_order_id is not None
            assert row.reserved_until is not None
        assert db.query(RaffleNumber).filter_by(raffle_id=1, number="129").one().current_order_id == db.query(
            RaffleNumber
        ).filter_by(raffle_id=1, number="130").one().current_order_id


def test_concurrent_explicit_reservations_cannot_claim_the_same_number(client: TestClient) -> None:
    second_client = TestClient(app)
    gate = Barrier(2)
    payload = {
        "buyer_name": "Comprador de prueba",
        "buyer_phone": "3001234567",
        "numbers": ["131", "132"],
        "privacy_consent": True,
        "purchase_mode": "RESERVE",
    }

    def reserve(test_client: TestClient) -> int:
        gate.wait()
        return test_client.post("/api/orders", json=payload).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(reserve, client), pool.submit(reserve, second_client)]
        statuses = sorted(future.result() for future in futures)

    assert statuses == [201, 409]
    with client.app.state.test_sessions() as db:
        assert db.query(Order).filter(Order.status == "RESERVATION").count() == 1
        for number in ("131", "132"):
            row = db.query(RaffleNumber).filter_by(raffle_id=1, number=number).one()
            assert row.status == "RESERVED"
            assert row.current_order_id is not None


def test_concurrent_manual_sales_cannot_claim_the_same_number(client: TestClient) -> None:
    login(client, "super@example.test", "secure-super-test-password")
    second_client = TestClient(app)
    login(second_client, "super@example.test", "secure-super-test-password")
    gate = Barrier(2)
    payload = {"buyer_name": "Comprador", "buyer_phone": "3001234567", "numbers": ["130"], "payment_method": "CASH"}

    def sell(test_client: TestClient) -> int:
        gate.wait()
        return test_client.post("/api/admin/sales/manual", json=payload, headers=csrf_headers(test_client)).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(sell, client), pool.submit(sell, second_client)]
        statuses = sorted(future.result() for future in futures)
    assert statuses == [201, 409]
    sales = client.get("/api/admin/sales").json()
    assert len([sale for sale in sales if any(item["number"] == "130" for item in sale["items"])]) == 1


def test_super_admin_can_create_admin_but_normal_admin_cannot_manage_admins(client: TestClient) -> None:
    login(client, "super@example.test", "secure-super-test-password")
    public_order = client.post(
        "/api/orders",
        json={
            "buyer_name": "Participante de toda la rifa",
            "buyer_phone": "3005556677",
            "buyer_email": "persona@example.com",
            "numbers": ["111"],
            "privacy_consent": True,
        },
    )
    assert public_order.status_code == 201, public_order.text
    public_order_data = public_order.json()
    uploaded = client.post(
        f"/api/orders/{public_order_data['id']}/receipt",
        files={"file": ("receipt.jpg", b"\xff\xd8\xfftest", "image/jpeg")},
        headers={"Origin": "http://localhost:5173"},
    )
    assert uploaded.status_code == 200
    receipt_id = uploaded.json()["receipt"]["id"]
    created = client.post(
        "/api/admin/admins",
        json={"display_name": "Vendedora", "email": "seller@example.com", "password": "secure-seller-test-password"},
        headers=csrf_headers(client),
    )
    assert created.status_code == 201, created.text
    assert created.json()["role"] == "ADMIN"
    assert "password_hash" not in created.json()
    assert "password" not in created.json()

    seller = TestClient(app)
    login(seller, "seller@example.com", "secure-seller-test-password")
    assert seller.get("/api/admin/admins").status_code == 403
    assert seller.get("/api/admin/audit-logs").status_code == 403
    order_list = seller.get("/api/admin/orders?search=Participante")
    assert order_list.status_code == 200
    listed_order = order_list.json()[0]
    assert listed_order["buyer_name"] == "Participante de toda la rifa"
    assert listed_order["numbers"] == ["111"]
    assert "buyer_phone" not in listed_order and "buyer_email" not in listed_order
    order_detail = seller.get(f"/api/admin/orders/{public_order_data['id']}")
    assert order_detail.status_code == 200
    assert order_detail.json()["buyer_phone"] == "3005556677"
    assert order_detail.json()["buyer_email"] == "persona@example.com"
    assert order_detail.json()["receipt"] is None
    assert seller.post(f"/api/admin/orders/{public_order_data['id']}/approve", headers=csrf_headers(seller)).status_code == 403
    assert seller.post(f"/api/admin/orders/{public_order_data['id']}/reject", headers=csrf_headers(seller)).status_code == 403
    assert seller.get(f"/api/admin/receipts/{receipt_id}/preview").status_code == 403
    sale = seller.post(
        "/api/admin/sales/manual",
        json={"buyer_name": "Luis", "buyer_phone": "3007654321", "numbers": ["110"], "payment_method": "DAVIPLATA"},
        headers=csrf_headers(seller),
    )
    assert sale.status_code == 201
    assert len(seller.get("/api/admin/sales").json()) == 1
    assert len(client.get("/api/admin/sales").json()) == 1
    dashboard = seller.get("/api/admin/dashboard")
    assert dashboard.status_code == 200
    assert dashboard.json()["pending_orders"] == 1
    assert dashboard.json()["approved_sales"] == 1
    assert dashboard.json()["total_revenue"] == 10_000


def test_admin_deactivation_revokes_existing_session(client: TestClient) -> None:
    login(client, "super@example.test", "secure-super-test-password")
    created = client.post(
        "/api/admin/admins",
        json={"display_name": "Vendedora", "email": "seller@example.com", "password": "secure-seller-test-password"},
        headers=csrf_headers(client),
    )
    assert created.status_code == 201, created.text
    created = created.json()
    seller = TestClient(app)
    login(seller, "seller@example.com", "secure-seller-test-password")
    deactivated = client.patch(
        f"/api/admin/admins/{created['id']}/status",
        json={"is_active": False},
        headers=csrf_headers(client),
    )
    assert deactivated.status_code == 200
    assert seller.get("/api/admin/auth/me").status_code == 401


def test_receipt_review_approval_and_rejection_endpoints(client: TestClient) -> None:
    first_order = client.post(
        "/api/orders",
        json={"buyer_name": "Ana Pérez", "buyer_phone": "3001234567", "numbers": ["123"], "privacy_consent": True},
    )
    assert first_order.status_code == 201
    order = first_order.json()
    receipt_bytes = b"\xff\xd8\xfftest-image"
    assert "upload_token" not in order
    order_access_cookie = next(cookie for cookie in client.cookies.jar if cookie.name == settings.ORDER_ACCESS_COOKIE)
    assert order_access_cookie.has_nonstandard_attr("HttpOnly")
    assert order_access_cookie.path == "/api/orders"
    assert order_access_cookie.get_nonstandard_attr("SameSite") == "lax"
    wrong_client = TestClient(app)
    wrong_client.cookies.set(settings.ORDER_ACCESS_COOKIE, "incorrect-token")
    wrong_token = wrong_client.post(
        f"/api/orders/{order['id']}/receipt",
        files={"file": ("proof.jpg", receipt_bytes, "image/jpeg")},
        headers={"Origin": "http://localhost:5173"},
    )
    assert wrong_token.status_code == 401
    uploaded = client.post(
        f"/api/orders/{order['id']}/receipt",
        files={"file": ("proof.jpg", receipt_bytes, "image/jpeg")},
        headers={"Origin": "http://localhost:5173"},
    )
    assert uploaded.status_code == 200
    assert uploaded.json()["status"] == "PENDING_REVIEW"
    assert uploaded.json()["buyer_name"] == "Ana Pérez"
    assert uploaded.json()["payment_review_expires_at"]
    receipt_id = uploaded.json()["receipt"]["id"]

    login(client, "super@example.test", "secure-super-test-password")
    pending = client.get("/api/admin/orders?order_status=PENDING_REVIEW")
    assert pending.status_code == 200
    assert pending.json()[0]["id"] == order["id"]
    detail = client.get(f"/api/admin/orders/{order['id']}")
    assert detail.status_code == 200
    assert detail.json()["payment_review_expires_at"]
    assert detail.json()["server_time"].endswith("Z") or "+00:00" in detail.json()["server_time"]
    unauthenticated_preview = TestClient(app).get(f"/api/admin/receipts/{receipt_id}/preview")
    assert unauthenticated_preview.status_code == 401
    preview = client.get(f"/api/admin/receipts/{receipt_id}/preview")
    assert preview.status_code == 200
    assert preview.headers["content-type"] == "image/jpeg"
    assert preview.headers["content-disposition"].startswith("inline;")
    assert preview.headers["cache-control"] == "private, no-store"
    assert preview.content == receipt_bytes
    download = client.get(f"/api/admin/receipts/{receipt_id}/download")
    assert download.status_code == 200
    assert download.headers["content-disposition"].startswith("attachment;")
    assert download.content == receipt_bytes

    created = client.post(
        "/api/admin/admins",
        json={"display_name": "Vendedora", "email": "seller@example.com", "password": "secure-seller-test-password"},
        headers=csrf_headers(client),
    )
    assert created.status_code == 201
    seller = TestClient(app)
    login(seller, "seller@example.com", "secure-seller-test-password")
    assert seller.get(f"/api/admin/receipts/{receipt_id}/download").status_code == 403
    assert seller.get(f"/api/admin/receipts/{receipt_id}/preview").status_code == 403

    approved = client.post(f"/api/admin/orders/{order['id']}/approve", headers=csrf_headers(client))
    assert approved.status_code == 200
    repeated_approval = client.post(f"/api/admin/orders/{order['id']}/approve", headers=csrf_headers(client))
    assert repeated_approval.status_code == 409
    number_states = {item["number"]: item["status"] for item in client.get("/api/raffles/1/numbers").json()}
    assert number_states["123"] == "SOLD"
    assert client.get("/api/orders/recovery").json()["status"] == "APPROVED"

    second_order = client.post(
        "/api/orders",
        json={"buyer_name": "Luis Gómez", "buyer_phone": "3007654321", "numbers": ["124"], "privacy_consent": True},
    ).json()
    second_upload = client.post(
        f"/api/orders/{second_order['id']}/receipt",
        files={"file": ("proof.png", b"\x89PNG\r\n\x1a\nproof", "image/png")},
        headers={"Origin": "http://localhost:5173"},
    )
    assert second_upload.status_code == 200
    rejected = client.post(f"/api/admin/orders/{second_order['id']}/reject", headers=csrf_headers(client))
    assert rejected.status_code == 200
    final_numbers = {item["number"]: item["status"] for item in client.get("/api/raffles/1/numbers").json()}
    assert final_numbers["124"] == "AVAILABLE"
    assert client.get("/api/orders/recovery").json()["status"] == "REJECTED"
    closed = client.delete("/api/orders/recovery", headers={"Origin": "http://localhost:5173"})
    assert closed.status_code == 204
    assert client.get("/api/orders/recovery").status_code == 404
    next_order = client.post(
        "/api/orders",
        json={"buyer_name": "Luis Gómez", "buyer_phone": "3007654321", "numbers": ["124"], "privacy_consent": True},
    )
    assert next_order.status_code == 201
    assert next_order.json()["id"] > second_order["id"]
    assert client.get("/api/orders/recovery").json()["id"] == next_order.json()["id"]
    with client.app.state.test_sessions() as db:
        previous_order = db.get(Order, second_order["id"])
        assert previous_order.status == "REJECTED"
        assert previous_order.public_token_hash is None
        assert previous_order.receipt is not None
    audit = client.get("/api/admin/audit-logs?limit=100")
    assert audit.status_code == 200
    assert {item["action"] for item in audit.json()} >= {"APPROVE_ORDER", "REJECT_ORDER"}


def test_concurrent_payment_reviews_allow_only_one_transition(client: TestClient) -> None:
    order_response = client.post(
        "/api/orders",
        json={"buyer_name": "Ana Pérez", "buyer_phone": "3001234567", "numbers": ["150"], "privacy_consent": True},
    )
    order = order_response.json()
    upload = client.post(
        f"/api/orders/{order['id']}/receipt",
        files={"file": ("proof.jpg", b"\xff\xd8\xffimage", "image/jpeg")},
        headers={"Origin": "http://localhost:5173"},
    )
    assert upload.status_code == 200

    login(client, "super@example.test", "secure-super-test-password")
    second_client = TestClient(app)
    login(second_client, "super@example.test", "secure-super-test-password")
    gate = Barrier(2)

    def approve(test_client: TestClient) -> int:
        gate.wait()
        return test_client.post(
            f"/api/admin/orders/{order['id']}/approve",
            headers=csrf_headers(test_client),
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(approve, client), pool.submit(approve, second_client)]
        statuses = sorted(future.result() for future in futures)
    assert statuses == [200, 409]
    numbers = {item["number"]: item["status"] for item in client.get("/api/raffles/1/numbers").json()}
    assert numbers["150"] == "SOLD"


def test_admin_order_search_supports_code_name_phone_number_and_status(client: TestClient) -> None:
    first = client.post(
        "/api/orders",
        json={"buyer_name": "María Gómez", "buyer_phone": "3001234567", "numbers": ["109"], "privacy_consent": True},
    ).json()
    upload = client.post(
        f"/api/orders/{first['id']}/receipt",
        files={"file": ("proof.jpg", b"\xff\xd8\xffimage", "image/jpeg")},
        headers={"Origin": "http://localhost:5173"},
    )
    assert upload.status_code == 200
    second = client.post(
        "/api/orders",
        json={"buyer_name": "Luis Pérez", "buyer_phone": "3117654321", "numbers": ["208"], "privacy_consent": True},
    ).json()

    assert TestClient(app).get("/api/admin/orders?search=109").status_code == 401
    login(client, "super@example.test", "secure-super-test-password")
    approved = client.post(f"/api/admin/orders/{first['id']}/approve", headers=csrf_headers(client))
    assert approved.status_code == 200

    by_code = client.get(f"/api/admin/orders?search={first['public_code']}")
    by_name = client.get("/api/admin/orders?search=María")
    by_phone = client.get("/api/admin/orders?search=3001234567")
    by_number = client.get("/api/admin/orders?search=109")
    by_status = client.get("/api/admin/orders?order_status=APPROVED")
    for response in (by_code, by_name, by_phone, by_number, by_status):
        assert response.status_code == 200
        assert any(item["id"] == first["id"] for item in response.json())
    number_result = next(item for item in by_number.json() if item["id"] == first["id"])
    assert number_result["status"] == "APPROVED"
    assert number_result["numbers"] == ["109"]
    assert first["public_code"] in [item["public_code"] for item in by_code.json()]
    assert all(item["id"] != second["id"] for item in by_status.json())
    first_page = client.get("/api/admin/orders?limit=1&offset=0")
    second_page = client.get("/api/admin/orders?limit=1&offset=1")
    assert first_page.status_code == second_page.status_code == 200
    assert len(first_page.json()) == len(second_page.json()) == 1
    assert first_page.json()[0]["id"] != second_page.json()[0]["id"]


def test_admin_can_create_reservations_and_backend_enforces_number_rules(client: TestClient) -> None:
    assert client.post(
        "/api/admin/orders/reservations",
        json={
            "buyer_name": "No autenticada",
            "buyer_phone": "3001234567",
            "numbers": ["299"],
            "privacy_consent": True,
        },
    ).status_code == 401
    login(client, "super@example.test", "secure-super-test-password")
    one = client.post(
        "/api/admin/orders/reservations",
        json={
            "buyer_name": "Ana Pérez",
            "buyer_phone": "3001234567",
            "numbers": ["300"],
            "privacy_consent": True,
        },
        headers=csrf_headers(client),
    )
    five = client.post(
        "/api/admin/orders/reservations",
        json={
            "buyer_name": "Luis Gómez",
            "buyer_phone": "3007654321",
            "numbers": ["301", "302", "303", "304", "305"],
            "privacy_consent": True,
        },
        headers=csrf_headers(client),
    )
    six = client.post(
        "/api/admin/orders/reservations",
        json={
            "buyer_name": "Rosa Díaz",
            "buyer_phone": "3005551234",
            "numbers": ["306", "307", "308", "309", "310", "311"],
            "privacy_consent": True,
        },
        headers=csrf_headers(client),
    )
    duplicate = client.post(
        "/api/admin/orders/reservations",
        json={
            "buyer_name": "Rosa Díaz",
            "buyer_phone": "3005551234",
            "numbers": ["312", "312"],
            "privacy_consent": True,
        },
        headers=csrf_headers(client),
    )

    assert one.status_code == five.status_code == 201
    assert six.status_code == duplicate.status_code == 422
    assert one.headers["cache-control"] == "private, no-store"

    sold = client.post(
        "/api/admin/sales/manual",
        json={
            "buyer_name": "Venta aprobada",
            "buyer_phone": "3007778899",
            "numbers": ["313"],
            "payment_method": "CASH",
        },
        headers=csrf_headers(client),
    )
    assert sold.status_code == 201
    reserved_conflict = client.post(
        "/api/admin/orders/reservations",
        json={
            "buyer_name": "Intento reservado",
            "buyer_phone": "3007778899",
            "numbers": ["300", "315"],
            "privacy_consent": True,
        },
        headers=csrf_headers(client),
    )
    sold_conflict = client.post(
        "/api/admin/orders/reservations",
        json={
            "buyer_name": "Intento vendido",
            "buyer_phone": "3007778899",
            "numbers": ["313", "316"],
            "privacy_consent": True,
        },
        headers=csrf_headers(client),
    )
    assert reserved_conflict.status_code == sold_conflict.status_code == 409
    for response in (one, five):
        created = response.json()
        order = created["order"]
        assert order["status"] == "RESERVATION"
        assert order["sale_type"] == "MANUAL"
        assert order["created_by_admin_id"] is not None
        assert order["public_code"].startswith("RS-")
        assert created["recovery_token"]
        assert "recovery_token" not in order
        assert order["expires_at"]
    with client.app.state.test_sessions() as db:
        assert db.query(Order).count() == 3
        logs = db.query(AuditLog).filter(AuditLog.action == "ADMIN_RESERVATION").all()
        assert len(logs) == 2
        assert all(log.admin_id is not None for log in logs)
        assert {log.entity_id for log in logs} == {one.json()["order"]["id"], five.json()["order"]["id"]}
        assert db.query(RaffleNumber).filter(
            RaffleNumber.raffle_id == 1,
            RaffleNumber.number.in_(["299", "306", "307", "308", "309", "310", "311", "312", "314", "315", "316"]),
            RaffleNumber.status == "RESERVED",
        ).count() == 0
        for number in ("314", "315", "316"):
            row = db.query(RaffleNumber).filter_by(raffle_id=1, number=number).one()
            assert row.status == "AVAILABLE" and row.current_order_id is None
        for number in ("300", "301", "302", "303", "304", "305"):
            row = db.query(RaffleNumber).filter_by(raffle_id=1, number=number).one()
            assert row.status == "RESERVED"
            assert row.current_order_id is not None
            assert row.reserved_until is not None


def test_admin_reservation_can_be_claimed_in_buyer_browser_and_completed(client: TestClient) -> None:
    login(client, "super@example.test", "secure-super-test-password")
    created = client.post(
        "/api/admin/orders/reservations",
        json={
            "buyer_name": "Ana Pérez",
            "buyer_phone": "3001234567",
            "numbers": ["320"],
            "privacy_consent": True,
        },
        headers=csrf_headers(client),
    )
    assert created.status_code == 201
    order = created.json()["order"]
    renewed_link = client.post(
        f"/api/admin/orders/{order['id']}/recovery-link",
        headers=csrf_headers(client),
    )
    assert renewed_link.status_code == 200
    assert renewed_link.headers["cache-control"] == "private, no-store"
    assert renewed_link.json()["public_code"] == order["public_code"]
    assert renewed_link.json()["recovery_token"] != created.json()["recovery_token"]
    buyer = TestClient(app)
    old_link = buyer.post(
        "/api/orders/recovery/claim",
        json={"code": order["public_code"], "recovery_token": created.json()["recovery_token"]},
        headers={"Origin": "http://localhost:5173"},
    )
    assert old_link.status_code == 404
    invalid_claim = buyer.post(
        "/api/orders/recovery/claim",
        json={"code": order["public_code"], "recovery_token": "x" * 43},
        headers={"Origin": "http://localhost:5173"},
    )
    assert invalid_claim.status_code == 404
    assert not any(cookie.name == settings.ORDER_ACCESS_COOKIE for cookie in buyer.cookies.jar)
    claim = buyer.post(
        "/api/orders/recovery/claim",
        json={"code": order["public_code"], "recovery_token": renewed_link.json()["recovery_token"]},
        headers={"Origin": "http://localhost:5173"},
    )
    assert claim.status_code == 200
    assert claim.headers["cache-control"] == "no-store"
    assert "recovery_token" not in claim.json()
    assert "public_token_hash" not in claim.json()
    with client.app.state.test_sessions() as db:
        rotation = db.query(AuditLog).filter_by(action="ADMIN_RESERVATION_LINK_ROTATED", entity_id=order["id"]).one()
        assert rotation.admin_id is not None
        assert rotation.metadata_json == {"previous_link_invalidated": True}
    access_cookie = next(cookie for cookie in buyer.cookies.jar if cookie.name == settings.ORDER_ACCESS_COOKIE)
    assert access_cookie.has_nonstandard_attr("HttpOnly")
    assert access_cookie.get_nonstandard_attr("SameSite") == "lax"
    assert buyer.get("/api/orders/recovery").json()["status"] == "RESERVATION"

    uploaded = buyer.post(
        f"/api/orders/{order['id']}/receipt",
        files={"file": ("proof.jpg", b"\xff\xd8\xffproof", "image/jpeg")},
        headers={"Origin": "http://localhost:5173"},
    )
    assert uploaded.status_code == 200
    assert uploaded.json()["status"] == "PENDING_REVIEW"
    approved = client.post(f"/api/admin/orders/{order['id']}/approve", headers=csrf_headers(client))
    assert approved.status_code == 200
    with client.app.state.test_sessions() as db:
        number = db.query(RaffleNumber).filter_by(raffle_id=1, number="320").one()
        assert number.status == "SOLD"
        assert number.current_order_id == order["id"]


def test_concurrent_admin_reservations_cannot_claim_the_same_numbers(client: TestClient) -> None:
    login(client, "super@example.test", "secure-super-test-password")
    second_client = TestClient(app)
    login(second_client, "super@example.test", "secure-super-test-password")
    gate = Barrier(2)
    payload = {
        "buyer_name": "Apartado concurrente",
        "buyer_phone": "3001234567",
        "numbers": ["325", "326"],
        "privacy_consent": True,
    }

    def reserve(test_client: TestClient) -> int:
        gate.wait()
        return test_client.post(
            "/api/admin/orders/reservations",
            json=payload,
            headers=csrf_headers(test_client),
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(reserve, client), pool.submit(reserve, second_client)]
        statuses = sorted(future.result() for future in futures)

    assert statuses == [201, 409]
    with client.app.state.test_sessions() as db:
        orders = db.query(Order).filter(Order.status == "RESERVATION").all()
        assert len(orders) == 1
        assert db.query(AuditLog).filter_by(action="ADMIN_RESERVATION").count() == 1
        for number in ("325", "326"):
            row = db.query(RaffleNumber).filter_by(raffle_id=1, number=number).one()
            assert row.status == "RESERVED" and row.current_order_id == orders[0].id


def test_admin_order_number_update_is_atomic_and_audited(client: TestClient) -> None:
    login(client, "super@example.test", "secure-super-test-password")
    reservation = client.post(
        "/api/admin/orders/reservations",
        json={
            "buyer_name": "Ana Pérez",
            "buyer_phone": "3001234567",
            "numbers": ["330", "331"],
            "privacy_consent": True,
        },
        headers=csrf_headers(client),
    ).json()["order"]

    updated = client.put(
        f"/api/admin/orders/{reservation['id']}/numbers",
        json={"numbers": ["332", "333"], "reason": "Corrección solicitada por la persona"},
        headers=csrf_headers(client),
    )
    assert updated.status_code == 200, updated.text
    assert {item["number"] for item in updated.json()["items"]} == {"332", "333"}
    assert updated.json()["total_amount"] == 20_000
    with client.app.state.test_sessions() as db:
        old_rows = db.query(RaffleNumber).filter(
            RaffleNumber.raffle_id == 1,
            RaffleNumber.number.in_(["330", "331"]),
        ).all()
        new_rows = db.query(RaffleNumber).filter(
            RaffleNumber.raffle_id == 1,
            RaffleNumber.number.in_(["332", "333"]),
        ).all()
        assert all(row.status == "AVAILABLE" and row.current_order_id is None for row in old_rows)
        assert all(row.status == "RESERVED" and row.current_order_id == reservation["id"] for row in new_rows)
        log = db.query(AuditLog).filter_by(action="ADMIN_ORDER_NUMBERS_UPDATED", entity_id=reservation["id"]).one()
        assert log.admin_id is not None
        assert log.metadata_json["old_numbers"] == ["330", "331"]
        assert log.metadata_json["new_numbers"] == ["332", "333"]

    one_number = client.put(
        f"/api/admin/orders/{reservation['id']}/numbers",
        json={"numbers": ["332"], "reason": "La persona pidió un número"},
        headers=csrf_headers(client),
    )
    assert one_number.status_code == 200
    assert one_number.json()["total_amount"] == 10_000
    five_numbers = client.put(
        f"/api/admin/orders/{reservation['id']}/numbers",
        json={"numbers": ["332", "334", "335", "336", "337"], "reason": "Se amplió a cinco números"},
        headers=csrf_headers(client),
    )
    assert five_numbers.status_code == 200
    assert len(five_numbers.json()["items"]) == 5
    six_numbers = client.put(
        f"/api/admin/orders/{reservation['id']}/numbers",
        json={"numbers": [str(number) for number in range(340, 346)], "reason": "No debe aceptar seis"},
        headers=csrf_headers(client),
    )
    repeated_numbers = client.put(
        f"/api/admin/orders/{reservation['id']}/numbers",
        json={"numbers": ["338", "338"], "reason": "No debe aceptar repetidos"},
        headers=csrf_headers(client),
    )
    assert six_numbers.status_code == repeated_numbers.status_code == 422

    blocked = client.post(
        "/api/admin/sales/manual",
        json={
            "buyer_name": "Otra persona",
            "buyer_phone": "3007654321",
            "numbers": ["340"],
            "payment_method": "CASH",
        },
        headers=csrf_headers(client),
    )
    assert blocked.status_code == 201
    failed = client.put(
        f"/api/admin/orders/{reservation['id']}/numbers",
        json={"numbers": ["340", "341"], "reason": "Intento con número ocupado"},
        headers=csrf_headers(client),
    )
    assert failed.status_code == 409
    with client.app.state.test_sessions() as db:
        still_current = db.query(RaffleNumber).filter_by(raffle_id=1, number="332").one()
        sold_blocker = db.query(RaffleNumber).filter_by(raffle_id=1, number="340").one()
        still_new = db.query(RaffleNumber).filter_by(raffle_id=1, number="341").one()
        assert still_current.status == "RESERVED" and still_current.current_order_id == reservation["id"]
        assert sold_blocker.status == "SOLD"
        assert still_new.status == "AVAILABLE" and still_new.current_order_id is None
        assert {item.raffle_number.number for item in db.get(Order, reservation["id"]).items} == {"332", "334", "335", "336", "337"}


def test_admin_can_correct_approved_manual_sale_numbers_but_not_public_order(client: TestClient) -> None:
    login(client, "super@example.test", "secure-super-test-password")
    manual = client.post(
        "/api/admin/sales/manual",
        json={
            "buyer_name": "Yuli Carrillo",
            "buyer_phone": "3001234567",
            "numbers": ["340", "341"],
            "payment_method": "CASH",
        },
        headers=csrf_headers(client),
    ).json()
    public = client.post(
        "/api/orders",
        json={"buyer_name": "Luis Gómez", "buyer_phone": "3007654321", "numbers": ["342"], "privacy_consent": True},
    ).json()
    public_upload = client.post(
        f"/api/orders/{public['id']}/receipt",
        files={"file": ("proof.jpg", b"\xff\xd8\xffproof", "image/jpeg")},
        headers={"Origin": "http://localhost:5173"},
    )
    assert public_upload.status_code == 200
    cannot_cancel_review = client.post(
        f"/api/admin/orders/{public['id']}/cancel",
        json={"reason": "La orden conserva un comprobante"},
        headers=csrf_headers(client),
    )
    assert cannot_cancel_review.status_code == 409
    assert client.post(f"/api/admin/orders/{public['id']}/approve", headers=csrf_headers(client)).status_code == 200

    edited = client.put(
        f"/api/admin/orders/{manual['id']}/numbers",
        json={"numbers": ["343", "344"], "reason": "Corrección de digitación"},
        headers=csrf_headers(client),
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["public_code"] == manual["public_code"]
    denied = client.put(
        f"/api/admin/orders/{public['id']}/numbers",
        json={"numbers": ["345"], "reason": "No debe poder cambiarse"},
        headers=csrf_headers(client),
    )
    assert denied.status_code == 409
    cannot_cancel_public_sale = client.post(
        f"/api/admin/orders/{public['id']}/cancel",
        json={"reason": "Una venta pública confirmada no se cancela aquí"},
        headers=csrf_headers(client),
    )
    assert cannot_cancel_public_sale.status_code == 409
    with client.app.state.test_sessions() as db:
        assert db.get(Order, public["id"]).status == "APPROVED"
        for value in ("340", "341"):
            number = db.query(RaffleNumber).filter_by(raffle_id=1, number=value).one()
            assert number.status == "AVAILABLE"
        for value in ("343", "344"):
            number = db.query(RaffleNumber).filter_by(raffle_id=1, number=value).one()
            assert number.status == "SOLD" and number.current_order_id == manual["id"]


def test_admin_buyer_update_and_cancel_use_explicit_business_rules(client: TestClient) -> None:
    login(client, "super@example.test", "secure-super-test-password")
    created = client.post(
        "/api/admin/orders/reservations",
        json={
            "buyer_name": "Ana Pérez",
            "buyer_phone": "3001234567",
            "numbers": ["350"],
            "privacy_consent": True,
        },
        headers=csrf_headers(client),
    ).json()["order"]
    changed = client.patch(
        f"/api/admin/orders/{created['id']}/buyer",
        json={
            "buyer_name": "Ana María Pérez",
            "buyer_phone": "3009876543",
            "buyer_email": "ana@example.com",
            "reason": "La persona corrigió sus datos",
        },
        headers=csrf_headers(client),
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["buyer_name"] == "Ana María Pérez"
    assert changed.json()["buyer_phone"] == "3009876543"
    assert changed.json()["buyer_email"] == "ana@example.com"
    critical = client.patch(
        f"/api/admin/orders/{created['id']}/buyer",
        json={
            "buyer_name": "Ana María Pérez",
            "buyer_phone": "3009876543",
            "reason": "No se aceptan campos críticos",
            "status": "APPROVED",
        },
        headers=csrf_headers(client),
    )
    assert critical.status_code == 422

    no_csrf = client.post(
        f"/api/admin/orders/{created['id']}/cancel",
        json={"reason": "La persona pidió liberar el apartado"},
    )
    assert no_csrf.status_code == 403
    cancelled = client.post(
        f"/api/admin/orders/{created['id']}/cancel",
        json={"reason": "La persona pidió liberar el apartado"},
        headers=csrf_headers(client),
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"
    order_audit = client.get(f"/api/admin/audit-logs?entity_type=ORDER&entity_id={created['id']}")
    assert order_audit.status_code == 200
    assert {item["action"] for item in order_audit.json()} >= {
        "ADMIN_RESERVATION",
        "ADMIN_ORDER_BUYER_UPDATED",
        "ADMIN_ORDER_CANCELLED",
    }
    assert all(item["entity_id"] == created["id"] for item in order_audit.json())
    with client.app.state.test_sessions() as db:
        number = db.query(RaffleNumber).filter_by(raffle_id=1, number="350").one()
        order = db.get(Order, created["id"])
        assert number.status == "AVAILABLE" and number.current_order_id is None
        assert order.public_token_hash is None
        actions = {
            log.action
            for log in db.query(AuditLog).filter(AuditLog.entity_id == created["id"]).all()
        }
        assert {"ADMIN_ORDER_BUYER_UPDATED", "ADMIN_ORDER_CANCELLED"}.issubset(actions)


def test_only_super_admin_can_edit_or_cancel_orders_and_terminal_reservations_expire(client: TestClient) -> None:
    login(client, "super@example.test", "secure-super-test-password")
    super_reservation = client.post(
        "/api/admin/orders/reservations",
        json={
            "buyer_name": "Apartado de supervisión",
            "buyer_phone": "3001112244",
            "numbers": ["362"],
            "privacy_consent": True,
        },
        headers=csrf_headers(client),
    ).json()["order"]
    created_admin = client.post(
        "/api/admin/admins",
        json={"display_name": "Vendedora", "email": "seller@example.com", "password": "secure-seller-test-password"},
        headers=csrf_headers(client),
    )
    assert created_admin.status_code == 201
    seller = TestClient(app)
    login(seller, "seller@example.com", "secure-seller-test-password")
    reservation = seller.post(
        "/api/admin/orders/reservations",
        json={
            "buyer_name": "Rosa Díaz",
            "buyer_phone": "3001112233",
            "numbers": ["360"],
            "privacy_consent": True,
        },
        headers=csrf_headers(seller),
    )
    assert reservation.status_code == 201
    reservation_order = reservation.json()["order"]
    own_audit = seller.get(
        f"/api/admin/audit-logs?entity_type=ORDER&entity_id={reservation_order['id']}"
    )
    assert own_audit.status_code == 200
    assert any(item["action"] == "ADMIN_RESERVATION" for item in own_audit.json())
    assert seller.get("/api/admin/audit-logs").status_code == 403
    assert seller.get(
        f"/api/admin/audit-logs?entity_type=ORDER&entity_id={super_reservation['id']}"
    ).status_code == 403
    buyer_update = seller.patch(
        f"/api/admin/orders/{reservation_order['id']}/buyer",
        json={
            "buyer_name": "Rosa Díaz corregido",
            "buyer_phone": "3001112234",
            "reason": "La persona corrigió su teléfono",
        },
        headers=csrf_headers(seller),
    )
    assert buyer_update.status_code == 200
    own_update = seller.put(
        f"/api/admin/orders/{reservation_order['id']}/numbers",
        json={"numbers": ["361"], "reason": "La persona corrigió su selección"},
        headers=csrf_headers(seller),
    )
    assert own_update.status_code == 200
    denied = seller.put(
        f"/api/admin/orders/{super_reservation['id']}/numbers",
        json={"numbers": ["363"], "reason": "No debe editar apartados ajenos"},
        headers=csrf_headers(seller),
    )
    assert denied.status_code == 403
    with client.app.state.test_sessions() as db:
        order = db.get(Order, reservation_order["id"])
        order.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()

    records = client.get("/api/admin/sales")
    assert records.status_code == 200
    expired_numbers = client.get("/api/raffles/1/numbers")
    assert expired_numbers.status_code == 200
    assert next(item for item in expired_numbers.json() if item["number"] == "361")["status"] == "AVAILABLE"
    with client.app.state.test_sessions() as db:
        expired = db.get(Order, reservation_order["id"])
        assert expired.status == "EXPIRED"
        assert db.query(AuditLog).filter_by(action="EXPIRE_ORDER", entity_id=expired.id).count() == 1

    seller_reservation = seller.post(
        "/api/admin/orders/reservations",
        json={
            "buyer_name": "Reserva para cancelar",
            "buyer_phone": "3001112235",
            "numbers": ["364"],
            "privacy_consent": True,
        },
        headers=csrf_headers(seller),
    ).json()["order"]
    cancelled = seller.post(
        f"/api/admin/orders/{seller_reservation['id']}/cancel",
        json={"reason": "La persona ya no desea el apartado"},
        headers=csrf_headers(seller),
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"
    with client.app.state.test_sessions() as db:
        number = db.query(RaffleNumber).filter_by(raffle_id=1, number="364").one()
        assert number.status == "AVAILABLE" and number.current_order_id is None
        cancellation = db.query(AuditLog).filter_by(action="ADMIN_ORDER_CANCELLED", entity_id=seller_reservation["id"]).one()
        assert cancellation.admin_id == created_admin.json()["id"]


def test_approved_manual_cancellation_requires_confirmation_and_releases_numbers(client: TestClient) -> None:
    login(client, "super@example.test", "secure-super-test-password")
    sale = client.post(
        "/api/admin/sales/manual",
        json={
            "buyer_name": "Error de prueba",
            "buyer_phone": "3001234567",
            "numbers": ["370"],
            "payment_method": "CASH",
        },
        headers=csrf_headers(client),
    ).json()
    body = {"reason": "Pago ingresado por error"}
    requires_confirmation = client.post(
        f"/api/admin/orders/{sale['id']}/cancel", json=body, headers=csrf_headers(client)
    )
    assert requires_confirmation.status_code == 422
    with client.app.state.test_sessions() as db:
        assert db.get(Order, sale["id"]).status == "APPROVED"
        assert db.query(RaffleNumber).filter_by(raffle_id=1, number="370").one().status == "SOLD"

    cancelled = client.post(
        f"/api/admin/orders/{sale['id']}/cancel",
        json={**body, "confirmation": "CANCELAR"},
        headers=csrf_headers(client),
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"
    with client.app.state.test_sessions() as db:
        number = db.query(RaffleNumber).filter_by(raffle_id=1, number="370").one()
        assert number.status == "AVAILABLE" and number.current_order_id is None
