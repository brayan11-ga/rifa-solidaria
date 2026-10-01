from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.security import get_password_hash
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.admin_user import AdminUser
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

    def override_get_db():
        with test_sessions() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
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
    response = client.get("/api/raffles/1/numbers")
    assert response.status_code == 200
    assert len(response.json()) == 900
    assert response.json()[0]["number"] == "100"
    assert response.json()[-1]["number"] == "999"


def test_concurrent_public_orders_cannot_reserve_the_same_number(client: TestClient) -> None:
    gate = Barrier(2)

    def reserve(name: str) -> int:
        gate.wait()
        return client.post(
            "/api/orders",
            json={"buyer_name": name, "buyer_phone": "3001234567", "numbers": ["170"]},
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(reserve, "Ana Pérez"), pool.submit(reserve, "Luis Gómez")]
        statuses = sorted(future.result() for future in futures)
    assert statuses == [201, 409]
    number = next(item for item in client.get("/api/raffles/1/numbers").json() if item["number"] == "170")
    assert number["status"] == "RESERVED"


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
        json={"buyer_name": "Ana Pérez", "buyer_phone": "3001234567", "numbers": ["123"]},
    )
    assert first_order.status_code == 201
    order = first_order.json()
    receipt_bytes = b"\xff\xd8\xfftest-image"
    wrong_token = client.post(
        f"/api/orders/{order['id']}/receipt",
        files={"file": ("proof.jpg", receipt_bytes, "image/jpeg")},
        headers={"X-Order-Token": "incorrect-token"},
    )
    assert wrong_token.status_code == 401
    uploaded = client.post(
        f"/api/orders/{order['id']}/receipt",
        files={"file": ("proof.jpg", receipt_bytes, "image/jpeg")},
        headers={"X-Order-Token": order["upload_token"]},
    )
    assert uploaded.status_code == 200
    assert uploaded.json()["status"] == "PENDING_REVIEW"
    receipt_id = uploaded.json()["receipt"]["id"]

    login(client, "super@example.test", "secure-super-test-password")
    pending = client.get("/api/admin/orders?order_status=PENDING_REVIEW")
    assert pending.status_code == 200
    assert pending.json()[0]["id"] == order["id"]
    download = client.get(f"/api/admin/receipts/{receipt_id}/download")
    assert download.status_code == 200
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

    approved = client.post(f"/api/admin/orders/{order['id']}/approve", headers=csrf_headers(client))
    assert approved.status_code == 200
    repeated_approval = client.post(f"/api/admin/orders/{order['id']}/approve", headers=csrf_headers(client))
    assert repeated_approval.status_code == 409
    number_states = {item["number"]: item["status"] for item in client.get("/api/raffles/1/numbers").json()}
    assert number_states["123"] == "SOLD"

    second_order = client.post(
        "/api/orders",
        json={"buyer_name": "Luis Gómez", "buyer_phone": "3007654321", "numbers": ["124"]},
    ).json()
    second_upload = client.post(
        f"/api/orders/{second_order['id']}/receipt",
        files={"file": ("proof.png", b"\x89PNG\r\n\x1a\nproof", "image/png")},
        headers={"X-Order-Token": second_order["upload_token"]},
    )
    assert second_upload.status_code == 200
    rejected = client.post(f"/api/admin/orders/{second_order['id']}/reject", headers=csrf_headers(client))
    assert rejected.status_code == 200
    final_numbers = {item["number"]: item["status"] for item in client.get("/api/raffles/1/numbers").json()}
    assert final_numbers["124"] == "AVAILABLE"
    audit = client.get("/api/admin/audit-logs?limit=100")
    assert audit.status_code == 200
    assert {item["action"] for item in audit.json()} >= {"APPROVE_ORDER", "REJECT_ORDER"}


def test_concurrent_payment_reviews_allow_only_one_transition(client: TestClient) -> None:
    order_response = client.post(
        "/api/orders",
        json={"buyer_name": "Ana Pérez", "buyer_phone": "3001234567", "numbers": ["150"]},
    )
    order = order_response.json()
    upload = client.post(
        f"/api/orders/{order['id']}/receipt",
        files={"file": ("proof.jpg", b"\xff\xd8\xffimage", "image/jpeg")},
        headers={"X-Order-Token": order["upload_token"]},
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
