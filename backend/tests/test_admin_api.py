from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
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
from app.core.security import get_password_hash
from app.api.routes import public as public_routes
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.admin_user import AdminUser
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
    assert local_deadline.date().isoformat() == settings.RAFFLE_DRAW_DATE.isoformat()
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
    assert restored.get("/api/admin/auth/me").status_code == 401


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
    assert seller.get("/api/admin/orders").status_code == 403
    sale = seller.post(
        "/api/admin/sales/manual",
        json={"buyer_name": "Luis", "buyer_phone": "3007654321", "numbers": ["110"], "payment_method": "DAVIPLATA"},
        headers=csrf_headers(seller),
    )
    assert sale.status_code == 201
    assert len(seller.get("/api/admin/sales").json()) == 1
    assert len(client.get("/api/admin/sales").json()) == 1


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
