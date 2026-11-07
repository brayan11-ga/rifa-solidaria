"""Opt-in integration tests against the fenced restored laboratory only.

Rollback experiments run before the committed recovery and leave all table rows
unchanged. PostgreSQL sequences can advance during a rolled-back INSERT.
"""

import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.engine import URL
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.models.order import Order, OrderItem
from app.models.raffle import RaffleNumber
from app.services.reservation_recovery import run_recovery
from app.services.reservation_recovery_manifest import INCIDENT_ID
from scripts._local_postgres import (
    DATABASE, HOST, PORT, LocalSafetyError, container_connection,
    local_engine, snapshot, validate_local_target,
)


def local_url(**overrides):
    args = dict(drivername="postgresql+psycopg2", username="fixture", password="fixture-only",
                host=HOST, port=PORT, database=DATABASE)
    args.update(overrides)
    return URL.create(**args)


@pytest.mark.parametrize("override", [
    {"host": "db.external.invalid"}, {"host": "0.0.0.0"}, {"host": "::1"},
    {"host": "localhost.external.invalid"}, {"port": 5432}, {"port": 6543},
    {"database": "postgres"}, {"drivername": "sqlite"},
    {"query": {"host": "db.external.invalid"}},
])
def test_local_target_rejects_any_other_routing(override):
    with pytest.raises(LocalSafetyError):
        validate_local_target(local_url(**override), INCIDENT_ID)


def test_incident_is_required_and_rejected_before_docker_access():
    with patch("scripts._local_postgres._docker") as docker:
        with pytest.raises(LocalSafetyError):
            container_connection(incident_id="another-incident")
    docker.assert_not_called()


def test_localhost_is_pinned_to_ipv4_loopback_at_driver_level():
    with patch("scripts._local_postgres.create_engine", wraps=create_engine) as factory:
        engine = local_engine(local_url(host="localhost"))
    try:
        options = factory.call_args.kwargs
        assert options["connect_args"]["hostaddr"] == "127.0.0.1"
        assert options["connect_args"]["port"] == 55432
        assert options["connect_args"]["dbname"] == "rifa_restore_test"
        assert options["execution_options"]["postgresql_readonly"] is True
    finally:
        engine.dispose()


def test_remote_docker_context_is_rejected_without_inspecting_container():
    with patch("scripts._local_postgres._docker", return_value=[{
        "Endpoints": {"docker": {"Host": "ssh://remote.invalid"}},
    }]) as docker:
        with pytest.raises(LocalSafetyError):
            container_connection()
    assert docker.call_count == 1


@pytest.fixture(scope="module")
def postgres_lab():
    if os.environ.get("RIFA_RUN_LOCAL_POSTGRES_TESTS") != "1":
        pytest.skip("Local PostgreSQL experiments require explicit opt-in")
    url, identity = container_connection()
    reader, writer = local_engine(url), local_engine(url, apply=True)
    proofs = []
    try:
        with Session(reader) as db:
            plan = run_recovery(db)
        assert plan["ready"] and plan["proposed_orders"] == 143 and plan["proposed_numbers"] == 214
        yield reader, writer, proofs
    finally:
        reader.dispose()
        writer.dispose()
        if proofs:
            path = Path(__file__).resolve().parents[2] / "docs" / "LOCAL_POSTGRES_ROLLBACK_PROOF.json"
            path.write_text(json.dumps({"database": identity, "server_version": "17.11",
                                        "checks": proofs, "all_three_experiments_passed": len(proofs) == 3},
                                       indent=2) + "\n", encoding="utf-8")


class InjectedFailure(RuntimeError):
    pass


@pytest.mark.parametrize("failure_point", ["second_order_update", "after_audit_insert"])
def test_postgresql_rolls_back_orders_numbers_and_audits(postgres_lab, failure_point):
    reader, writer, proofs = postgres_lab
    before = snapshot(reader)
    metrics = {"order_updates_attempted": 0, "audit_inserts_executed": 0}

    def before_execute(connection, cursor, statement, parameters, context, many):
        if statement.lstrip().upper().startswith("UPDATE ORDERS "):
            metrics["order_updates_attempted"] += 1
            if failure_point == "second_order_update" and metrics["order_updates_attempted"] == 2:
                raise InjectedFailure("isolated_rollback_probe")

    def after_execute(connection, cursor, statement, parameters, context, many):
        if statement.lstrip().upper().startswith("INSERT INTO AUDIT_LOGS "):
            metrics["audit_inserts_executed"] += 1
            if failure_point == "after_audit_insert":
                raise InjectedFailure("isolated_audit_rollback_probe")

    event.listen(writer, "before_cursor_execute", before_execute)
    event.listen(writer, "after_cursor_execute", after_execute)
    try:
        with Session(writer, autoflush=False) as db, pytest.raises(InjectedFailure):
            run_recovery(db, apply=True)
    finally:
        event.remove(writer, "before_cursor_execute", before_execute)
        event.remove(writer, "after_cursor_execute", after_execute)
    after = snapshot(reader)
    assert before == after
    assert metrics["order_updates_attempted"] >= 2
    if failure_point == "after_audit_insert":
        assert metrics["audit_inserts_executed"] >= 1
        assert metrics["order_updates_attempted"] == 143
    proofs.append({"test": failure_point, **metrics, "all_table_fingerprints_unchanged": True,
                   "all_row_counts_unchanged": True, "complete_rollback": True})


def test_postgresql_for_update_really_blocks_competing_sessions(postgres_lab):
    reader, writer, proofs = postgres_lab
    before = snapshot(reader)
    blocked = {}
    isolation = []

    def probe_locks(connection, cursor, statement, parameters, context, many):
        if not statement.lstrip().upper().startswith("UPDATE ORDERS "):
            return
        isolation.append(connection.exec_driver_sql("SELECT current_setting('transaction_isolation')").scalar_one())
        statements = {
            "orders": select(Order.id).where(Order.id == 12).with_for_update(nowait=True),
            "order_items": select(OrderItem.id).where(OrderItem.order_id == 12).with_for_update(nowait=True),
            "raffle_numbers": select(RaffleNumber.id).where(RaffleNumber.number == "126").with_for_update(nowait=True),
        }
        for label, query in statements.items():
            with writer.connect() as competitor:
                try:
                    competitor.execute(query).all()
                except DBAPIError as exc:
                    blocked[label] = exc.orig.pgcode
                finally:
                    competitor.rollback()
        raise InjectedFailure("isolated_lock_probe_rollback")

    event.listen(writer, "before_cursor_execute", probe_locks)
    try:
        with Session(writer, autoflush=False) as db, pytest.raises(InjectedFailure):
            run_recovery(db, apply=True)
    finally:
        event.remove(writer, "before_cursor_execute", probe_locks)
    assert blocked == {"orders": "55P03", "order_items": "55P03", "raffle_numbers": "55P03"}
    assert isolation == ["serializable"]
    assert snapshot(reader) == before
    proofs.append({"test": "real_competing_row_locks", "sqlstates": blocked,
                   "transaction_isolation": isolation[0], "all_table_fingerprints_unchanged": True})
