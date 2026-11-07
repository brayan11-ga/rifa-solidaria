"""All writes in this module target isolated in-memory SQLite databases."""

from argparse import Namespace
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, event, select, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

from app.models import Base
from app.models.audit_log import AuditLog
from app.models.order import Order, OrderItem, PaymentReceipt
from app.models.raffle import Raffle, RaffleNumber
from app.services.draw_deadlines import (
    COLOMBIA, DeadlineExtensionConflict, draw_deadline_utc, extend_draw_deadlines, stale_draw_order_ids,
)
from app.services.reservation_recovery import (
    AUDIT_START, NEW_DEADLINE, OLD_DEADLINE, RECOVERY_ACTION, RecoveryConflict, run_recovery,
)
from app.services.reservation_recovery_manifest import (
    INCIDENT_ID, ORIGINAL_AUDITS, ORIGINAL_NUMBERS,
)
from scripts._database import database_identity, maintenance_engine, validate_target

NOW = datetime(2026, 11, 6, 22, tzinfo=timezone.utc)


def make_order(order_id, *, status="EXPIRED", deadline=OLD_DEADLINE, created=None):
    return Order(id=order_id, raffle_id=1, public_code=f"RS-{order_id:016d}",
                 buyer_name="Isolated fixture", buyer_phone="0000000000", buyer_email=None,
                 public_token_hash="a" * 64, total_amount=10_000,
                 status=status, expires_at=deadline,
                 created_at=created or datetime(2026, 10, 10, 12, tzinfo=timezone.utc),
                 sale_type="PUBLIC", payment_method="DAVIPLATA")


@pytest.fixture
def database():
    engine = create_engine("sqlite+pysqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    with Session(engine) as db, db.begin():
        db.add(Raffle(id=1, name="Isolated recovery fixture", price_per_number=10_000))
        db.flush()
        db.add_all(RaffleNumber(id=n - 99, raffle_id=1, number=str(n), status="AVAILABLE")
                   for n in range(100, 1000))
        for order_id, values in ORIGINAL_NUMBERS.items():
            order = make_order(order_id)
            order.total_amount = 10_000 * len(values)
            db.add(order)
            db.add(AuditLog(id=ORIGINAL_AUDITS[order_id], action="EXPIRE_ORDER", entity_type="ORDER",
                            entity_id=order_id, created_at=AUDIT_START + timedelta(microseconds=805500),
                            metadata_json={"reason": "unpaid_reservation_deadline"}))
        for order_id in (427, 428, 700):
            db.add(make_order(order_id, status="APPROVED", deadline=None))
        for index, order_id in enumerate([289, 290] + list(range(600, 614))):
            order = make_order(order_id)
            if order_id in (289, 290):
                order.expires_at = NEW_DEADLINE
                order.payment_review_expires_at = datetime(2026, 10, 29, 15, tzinfo=timezone.utc)
            db.add(order)
            db.add(AuditLog(id=1000 + index, action="EXPIRE_ORDER", entity_type="ORDER", entity_id=order_id,
                            created_at=datetime(2026, 10, 30, 12, tzinfo=timezone.utc),
                            metadata_json={"reason": "review_timeout" if order_id in (289, 290) else "reservation_timeout"}))
        db.add(make_order(701, status="CANCELLED"))
        db.flush()
        for order_id, values in ORIGINAL_NUMBERS.items():
            for value in values:
                db.add(OrderItem(order_id=order_id, raffle_number_id=int(value) - 99, unit_price=10_000))
        for order_id, value in ((427, "811"), (428, "919"), (700, "999")):
            number = db.get(RaffleNumber, int(value) - 99)
            number.status = "SOLD"
            number.current_order_id = order_id
            db.add(OrderItem(order_id=order_id, raffle_number_id=number.id, unit_price=10_000))
        for order_id in (289, 290):
            db.add(PaymentReceipt(order_id=order_id, file_path="test-only", original_filename="fixture.jpg",
                                  mime_type="image/jpeg", file_size=3, status="PENDING"))
    yield engine
    engine.dispose()


def run(engine, *, apply=False):
    with Session(engine, autoflush=False) as db:
        return run_recovery(db, apply=apply, now=NOW)


def protected_snapshot(engine):
    with engine.connect() as c:
        orders = [col for col in Order.__table__.c if col.name not in {"status", "expires_at", "updated_at"}]
        return (c.execute(select(*orders).order_by(Order.id)).all(),
                c.execute(select(OrderItem).order_by(OrderItem.id)).all(),
                c.execute(select(PaymentReceipt).order_by(PaymentReceipt.id)).all(),
                c.execute(select(AuditLog).where(AuditLog.id <= 1015).order_by(AuditLog.id)).all())


def test_default_simulation_proposes_exact_audited_set_without_writes(database):
    statements = []
    event.listen(database, "before_cursor_execute", lambda c, u, statement, p, x, m: statements.append(statement))
    report = run(database)
    assert report["ready"]
    assert (report["proposed_orders"], report["proposed_numbers"]) == (143, 214)
    assert report["applied_orders"] == 0
    assert {r["order_id"] for r in report["exclusions"]} == {85, 184}
    assert {r["order_id"] for r in report["other_expirations_excluded"]} == {289, 290, *range(600, 614)}
    assert all(s.lstrip().upper().startswith("SELECT") for s in statements)


def test_apply_changes_only_reservation_fields_and_preserves_approved_sales(database):
    before = protected_snapshot(database)
    result = run(database, apply=True)
    assert result["applied_orders"] == 143
    assert protected_snapshot(database) == before
    with Session(database) as db:
        assert len(list(db.scalars(select(Order).where(Order.status == "RESERVATION")))) == 143
        assert len(list(db.scalars(select(RaffleNumber).where(RaffleNumber.status == "RESERVED")))) == 214
        for order_id in (85, 184, 289, 290, *range(600, 614)):
            assert db.get(Order, order_id).status == "EXPIRED"
        for order_id, value in ((427, "811"), (428, "919"), (700, "999")):
            assert db.get(Order, order_id).status == "APPROVED"
            number = db.scalar(select(RaffleNumber).where(RaffleNumber.number == value))
            assert (number.status, number.current_order_id) == ("SOLD", order_id)
        assert db.get(Order, 701).status == "CANCELLED"
        logs = list(db.scalars(select(AuditLog).where(AuditLog.action == RECOVERY_ACTION)))
        assert len(logs) == 143
        assert all(log.metadata_json["incident_id"] == INCIDENT_ID for log in logs)
        assert all("buyer" not in str(log.metadata_json) for log in logs)


@pytest.mark.parametrize("state,owner,deadline", [
    ("SOLD", 700, None), ("RESERVED", 700, NEW_DEADLINE),
    ("AVAILABLE", 700, None), ("AVAILABLE", None, NEW_DEADLINE),
])
def test_unexpected_ownership_or_state_blocks_entire_recovery(database, state, owner, deadline):
    with Session(database) as db, db.begin():
        n = db.scalar(select(RaffleNumber).where(RaffleNumber.number == "126"))
        n.status, n.current_order_id, n.reserved_until = state, owner, deadline
    assert not run(database)["ready"]
    with pytest.raises(RecoveryConflict):
        run(database, apply=True)
    with Session(database) as db:
        assert db.get(Order, 13).status == "EXPIRED"
        assert not list(db.scalars(select(AuditLog).where(AuditLog.action == RECOVERY_ACTION)))


def test_receipt_blocks_recovery_without_modifying_receipt(database):
    with Session(database) as db, db.begin():
        db.add(PaymentReceipt(order_id=12, file_path="fixture-only", original_filename="fixture.jpg",
                              mime_type="image/jpeg", file_size=3))
    before = protected_snapshot(database)
    with pytest.raises(RecoveryConflict):
        run(database, apply=True)
    assert protected_snapshot(database) == before


@pytest.mark.parametrize("change", ["item", "audit", "status", "deadline", "review", "previous_recovery"])
def test_changed_evidence_is_never_silently_skipped(database, change):
    with Session(database) as db, db.begin():
        if change == "item":
            item = db.scalar(select(OrderItem).where(OrderItem.order_id == 12))
            item.raffle_number_id = 899  # Different number, even though free.
        elif change == "audit":
            db.get(AuditLog, 454).metadata_json = {"reason": "reservation_timeout"}
        elif change == "status":
            db.get(Order, 12).status = "APPROVED"
        elif change == "deadline":
            db.get(Order, 12).expires_at = OLD_DEADLINE - timedelta(days=1)
        elif change == "review":
            db.get(Order, 12).payment_review_expires_at = OLD_DEADLINE
        else:
            db.add(AuditLog(action=RECOVERY_ACTION, entity_type="ORDER", entity_id=12,
                            metadata_json={"incident_id": INCIDENT_ID}))
    assert not run(database)["ready"]
    with pytest.raises(RecoveryConflict):
        run(database, apply=True)


def test_failure_after_first_order_rolls_back_every_write(database):
    original = Session.execute
    updates = 0

    def fail_midway(db, statement, *args, **kwargs):
        nonlocal updates
        if statement.is_update and statement.table.name == "orders":
            updates += 1
            if updates == 2:
                raise RuntimeError("isolated injected failure")
        return original(db, statement, *args, **kwargs)

    with patch.object(Session, "execute", fail_midway), pytest.raises(RuntimeError):
        run(database, apply=True)
    report = run(database)
    assert report["ready"] and report["proposed_orders"] == 143
    with Session(database) as db:
        assert not list(db.scalars(select(AuditLog).where(AuditLog.action == RECOVERY_ACTION)))


def test_second_apply_is_idempotent_and_detects_subsequent_drift(database):
    run(database, apply=True)
    before = protected_snapshot(database)
    second = run(database, apply=True)
    assert second["ready"] and second["applied_orders"] == 0
    assert second["already_recovered_orders"] == 143
    assert protected_snapshot(database) == before
    with Session(database) as db, db.begin():
        db.get(Order, 12).expires_at += timedelta(days=1)
    with pytest.raises(RecoveryConflict):
        run(database, apply=True)


def test_deadline_covers_entire_november_12_and_refuses_late_recovery(database):
    assert draw_deadline_utc(date(2026, 11, 12)) == NEW_DEADLINE
    assert NEW_DEADLINE.astimezone(COLOMBIA) == datetime(2026, 11, 13, 0, tzinfo=COLOMBIA)
    with Session(database) as db:
        report = run_recovery(db, now=NEW_DEADLINE)
    assert not report["ready"]


def test_identity_requires_project_in_addition_to_shared_pooler_host():
    url = "postgresql+psycopg2://postgres.abcdefghijklmnopqrst:never-print@aws-0-us-east-1.pooler.supabase.com/postgres"
    identity = database_identity(url)
    assert "never-print" not in str(identity)
    args = Namespace(identity_only=False, expected_host=identity["host"], expected_project="wrong",
                     apply=False, confirm=None, render_verified_fingerprint=None)
    with pytest.raises(ValueError):
        validate_target(args, url, INCIDENT_ID)
    args.expected_project = identity["supabase_project_ref"]
    validate_target(args, url, INCIDENT_ID)
    args.apply = True
    with pytest.raises(ValueError):
        validate_target(args, url, INCIDENT_ID)
    args.confirm, args.render_verified_fingerprint = INCIDENT_ID, identity["database_fingerprint"]
    validate_target(args, url, INCIDENT_ID)
    direct = "postgresql://postgres:other@db.abcdefghijklmnopqrst.supabase.co/postgres"
    assert database_identity(direct)["database_fingerprint"] == identity["database_fingerprint"]


def test_actual_recovery_queries_lock_orders_items_numbers_in_stable_order(database):
    locked_sql = []

    def capture(state):
        if state.is_select and getattr(state.statement, "_for_update_arg", None) is not None:
            locked_sql.append(str(state.statement.compile(dialect=postgresql.dialect())))

    event.listen(Session, "do_orm_execute", capture)
    try:
        run(database, apply=True)
    finally:
        event.remove(Session, "do_orm_execute", capture)
    assert len(locked_sql) == 3
    for sql, table in zip(locked_sql, ("orders", "order_items", "raffle_numbers")):
        assert f"ORDER BY {table}.id FOR UPDATE" in sql


def extension(db, *, apply=False, now=None):
    return extend_draw_deadlines(db, raffle_id=1, previous_close=OLD_DEADLINE,
                                 draw_date=date(2026, 11, 12), reservation_minutes=15,
                                 review_hours=24, apply=apply,
                                 now=now or OLD_DEADLINE - timedelta(minutes=1))


def test_future_extension_and_guard_prevent_obsolete_public_expiration(database, monkeypatch):
    from app.core.config import settings
    from app.services.orders import expire_stale_reservations
    from fastapi import HTTPException
    monkeypatch.setattr(settings, "RAFFLE_DRAW_DATE", date(2026, 11, 12))
    with Session(database) as db, db.begin():
        o = db.get(Order, 12)
        o.status = "RESERVATION"
        n = db.scalar(select(RaffleNumber).where(RaffleNumber.number == "126"))
        n.status, n.current_order_id, n.reserved_until = "RESERVED", 12, OLD_DEADLINE
    class IncidentClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW if tz is None else NOW.astimezone(tz)

    with patch("app.services.orders.datetime", IncidentClock), Session(database) as db, pytest.raises(HTTPException) as caught:
        expire_stale_reservations(db, 1)
    assert caught.value.detail["code"] == "RAFFLE_DEADLINES_OUT_OF_SYNC"
    with Session(database) as db:
        assert extension(db)["proposed_orders"] == 1
    with Session(database) as db:
        assert extension(db, apply=True)["applied_orders"] == 1
    with Session(database) as db:
        assert extension(db, apply=True)["applied_orders"] == 0
    with patch("app.services.orders.datetime", IncidentClock), Session(database) as db:
        assert expire_stale_reservations(db, 1) == []
    with Session(database) as db:
        assert db.get(Order, 12).status == "RESERVATION"
        assert db.get(Order, 12).expires_at == NEW_DEADLINE
        assert db.get(Order, 13).status == "EXPIRED"
        assert db.get(Order, 427).status == "APPROVED"


def test_future_extension_respects_individual_payment_and_review_limits(database):
    with Session(database) as db, db.begin():
        payment = db.get(Order, 12)
        payment.status, payment.created_at = "PENDING_PAYMENT", OLD_DEADLINE - timedelta(minutes=5)
        review = db.get(Order, 13)
        review.status, review.payment_review_expires_at = "PENDING_REVIEW", OLD_DEADLINE
        db.add(PaymentReceipt(order_id=13, file_path="test-only", original_filename="fixture.jpg",
                              mime_type="image/jpeg", file_size=3, status="PENDING",
                              uploaded_at=OLD_DEADLINE - timedelta(hours=12)))
        for order_id in (12, 13):
            for item in db.scalars(select(OrderItem).where(OrderItem.order_id == order_id)):
                n = db.get(RaffleNumber, item.raffle_number_id)
                n.status, n.current_order_id = "RESERVED", order_id
                n.reserved_until = OLD_DEADLINE if order_id == 12 else None
    with Session(database) as db:
        assert extension(db, apply=True)["applied_orders"] == 2
    with Session(database) as db:
        assert db.get(Order, 12).expires_at == OLD_DEADLINE + timedelta(minutes=10)
        assert db.get(Order, 13).payment_review_expires_at == OLD_DEADLINE + timedelta(hours=12)
        assert db.get(Order, 13).status == "PENDING_REVIEW"


def test_future_extension_refuses_to_revive_past_close_holds(database):
    with Session(database) as db, db.begin():
        db.get(Order, 12).status = "RESERVATION"
        n = db.scalar(select(RaffleNumber).where(RaffleNumber.number == "126"))
        n.status, n.current_order_id, n.reserved_until = "RESERVED", 12, OLD_DEADLINE
    with Session(database) as db, pytest.raises(DeadlineExtensionConflict):
        extension(db, apply=True, now=NOW)
    with Session(database) as db:
        assert db.get(Order, 12).expires_at == OLD_DEADLINE


@pytest.mark.parametrize("clipped", [True, False])
def test_guard_distinguishes_draw_clips_from_legitimate_individual_timeouts(database, clipped):
    with Session(database) as db, db.begin():
        payment = db.get(Order, 12)
        payment.status = "PENDING_PAYMENT"
        payment.created_at = OLD_DEADLINE - timedelta(minutes=5 if clipped else 15)
        review = db.get(Order, 13)
        review.status = "PENDING_REVIEW"
        review.payment_review_expires_at = OLD_DEADLINE
        db.add(PaymentReceipt(order_id=13, file_path="fixture-only", original_filename="fixture.jpg",
                              mime_type="image/jpeg", file_size=3,
                              uploaded_at=OLD_DEADLINE - timedelta(hours=12 if clipped else 24)))
    with Session(database) as db:
        actual = stale_draw_order_ids(db, 1, NEW_DEADLINE, 15, 24)
    assert actual == ([12, 13] if clipped else [])


def test_conditional_update_conflict_reports_failure_and_rolls_back(database):
    from types import SimpleNamespace
    original = Session.execute

    def lose_number_race(db, statement, *args, **kwargs):
        if statement.is_update and statement.table.name == "raffle_numbers":
            return SimpleNamespace(rowcount=0)
        return original(db, statement, *args, **kwargs)

    with patch.object(Session, "execute", lose_number_race), pytest.raises(RecoveryConflict) as caught:
        run(database, apply=True)
    assert caught.value.report["ready"] is False
    assert caught.value.report["applied_orders"] == 0
    assert run(database)["proposed_orders"] == 143


def test_cli_refuses_unconfirmed_apply_before_opening_connection(monkeypatch, capsys):
    from app.core.config import settings
    from scripts.recover_draw_date_reservations import main
    monkeypatch.setattr(settings, "DATABASE_URL",
                        "postgresql+psycopg2://postgres.abcdefghijklmnopqrst:private-fixture@aws-0-us-east-1.pooler.supabase.com/postgres")
    with patch("scripts._database.maintenance_engine") as connect:
        code = main(["--apply", "--expected-host", "aws-0-us-east-1.pooler.supabase.com",
                     "--expected-project", "abcdefghijklmnopqrst"])
    assert code == 2
    connect.assert_not_called()
    output = capsys.readouterr().out
    assert "private-fixture" not in output
    assert "apply_requires_explicit_confirmation" in output


def test_postgresql_simulation_explicitly_requests_driver_read_only():
    engine = maintenance_engine("postgresql+psycopg2://test:test@localhost/test", apply=False)
    try:
        assert engine.get_execution_options()["postgresql_readonly"] is True
        assert engine.hide_parameters is True
    finally:
        engine.dispose()
