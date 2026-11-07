"""Fenced PostgreSQL laboratory access. Never reads Settings or any .env file."""

import hashlib
import json
import os
import subprocess

from sqlalchemy import create_engine, event, select, text
from sqlalchemy.engine import URL, make_url

from app.models.audit_log import AuditLog
from app.models.order import Order, OrderItem, PaymentReceipt
from app.models.raffle import Raffle, RaffleNumber
from app.services.reservation_recovery_manifest import INCIDENT_ID, ORIGINAL_NUMBERS, EXCLUDED_ORDERS

CONTAINER = "rifa-restore-test"
HOST = "127.0.0.1"
PORT = 55432
DATABASE = "rifa_restore_test"
VERSION = 170011
ELIGIBLE_IDS = set(ORIGINAL_NUMBERS) - EXCLUDED_ORDERS
ELIGIBLE_NUMBERS = {value for key, values in ORIGINAL_NUMBERS.items() if key in ELIGIBLE_IDS for value in values}
TABLES = (Order.__table__, RaffleNumber.__table__, OrderItem.__table__,
          PaymentReceipt.__table__, AuditLog.__table__, Raffle.__table__)


class LocalSafetyError(RuntimeError):
    """A fixed, non-personal error code suitable for local CLI output."""


def validate_local_target(database_url, incident_id):
    url = make_url(database_url)
    if (url.get_backend_name() != "postgresql" or url.host not in {HOST, "localhost"}
        or url.port != PORT or url.database != DATABASE or url.query or incident_id != INCIDENT_ID):
        raise LocalSafetyError("local_target_or_incident_rejected")
    return url


def _docker(arguments, *, environment=None):
    result = subprocess.run(["docker", *arguments], capture_output=True, text=True,
                            timeout=15, env=environment)
    if result.returncode:
        raise LocalSafetyError("local_docker_inspection_failed")
    return json.loads(result.stdout)


def container_connection(*, host=HOST, port=PORT, database=DATABASE, incident_id=INCIDENT_ID):
    # Validate requested routing before inspecting credentials or touching Docker.
    validate_local_target(URL.create("postgresql+psycopg2", host=host, port=port, database=database), incident_id)
    contexts = _docker(["context", "inspect"])
    if len(contexts) != 1:
        raise LocalSafetyError("ambiguous_docker_context")
    endpoint = contexts[0].get("Endpoints", {}).get("docker", {}).get("Host", "")
    parts = endpoint.removeprefix("npipe:").strip("/").split("/")
    if (not endpoint.startswith("npipe:") or len(parts) != 3 or parts[:2] != [".", "pipe"]
        or parts[2] not in {"dockerDesktopLinuxEngine", "docker_engine"}):
        raise LocalSafetyError("docker_endpoint_is_not_local_named_pipe")
    child = {key: value for key, value in os.environ.items() if key.upper() not in {
        "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH",
    }}
    containers = _docker(["--host", endpoint, "inspect", CONTAINER], environment=child)
    if len(containers) != 1:
        raise LocalSafetyError("ambiguous_local_container")
    container = containers[0]
    bindings = container.get("NetworkSettings", {}).get("Ports", {}).get("5432/tcp") or []
    if (container.get("Name") != f"/{CONTAINER}" or not container.get("State", {}).get("Running")
        or not any(b.get("HostIp") == HOST and b.get("HostPort") == str(PORT) for b in bindings)):
        raise LocalSafetyError("local_container_or_port_mapping_mismatch")
    values = dict(entry.split("=", 1) for entry in container.get("Config", {}).get("Env", []) if "=" in entry)
    if not values.get("POSTGRES_PASSWORD"):
        raise LocalSafetyError("container_password_unavailable")
    url = URL.create("postgresql+psycopg2", username=values.get("POSTGRES_USER", "postgres"),
                     password=values["POSTGRES_PASSWORD"], host=host, port=port, database=database)
    validate_local_target(url, incident_id)
    return url, {"container": CONTAINER, "container_id": container["Id"][:12],
                 "host": HOST, "port": PORT, "database": DATABASE,
                 "docker_endpoint_is_local_named_pipe": True,
                 "credential_source": "container_configuration_not_project_env"}


def local_engine(database_url, *, incident_id=INCIDENT_ID, apply=False):
    url = validate_local_target(database_url, incident_id)
    engine = create_engine(url, hide_parameters=True,
                           isolation_level="SERIALIZABLE" if apply else "REPEATABLE READ",
                           execution_options={"postgresql_readonly": not apply}, connect_args={
                               "hostaddr": HOST, "host": HOST, "port": PORT, "dbname": DATABASE,
                               "sslmode": "disable", "connect_timeout": 5,
                               "options": "-c search_path=public -c statement_timeout=30000 -c lock_timeout=5000 "
                                          f"-c default_transaction_read_only={'off' if apply else 'on'}",
                               "application_name": "rifa_isolated_recovery_lab",
                           })

    @event.listens_for(engine, "begin")
    def verify_server(connection):
        actual = connection.exec_driver_sql(
            "SELECT current_database(), current_setting('server_version_num')::int, "
            "inet_server_port(), current_setting('transaction_read_only'), "
            "current_setting('transaction_isolation')"
        ).one()
        if (actual[0] != DATABASE or actual[1] != VERSION or actual[2] != 5432
            or actual[3] != ("off" if apply else "on")
            or actual[4] != ("serializable" if apply else "repeatable read")):
            raise LocalSafetyError("local_postgresql_server_or_transaction_mismatch")

    return engine


def _digest(connection, statement):
    rows = [list(row) for row in connection.execute(statement)]
    return hashlib.sha256(json.dumps(rows, default=str, sort_keys=True, ensure_ascii=True).encode()).hexdigest()


def snapshot(engine, *, historical_audit_max=None):
    """Only aggregate fingerprints leave memory; no buyer or receipt data is emitted."""
    with engine.connect() as connection:
        if historical_audit_max is None:
            historical_audit_max = connection.execute(text("SELECT coalesce(max(id), 0) FROM audit_logs")).scalar_one()
        full = {table.name: _digest(connection, select(table).order_by(table.c.id)) for table in TABLES}
        protected = {
            "order_original_fields": _digest(connection, select(*[
                col for col in Order.__table__.c if col.name not in {"status", "expires_at", "updated_at"}
            ]).order_by(Order.id)),
            "non_candidate_orders": _digest(connection, select(Order.__table__).where(
                Order.id.not_in(ELIGIBLE_IDS)).order_by(Order.id)),
            "number_original_fields": _digest(connection, select(*[
                col for col in RaffleNumber.__table__.c
                if col.name not in {"status", "reserved_until", "current_order_id", "updated_at"}
            ]).order_by(RaffleNumber.id)),
            "non_candidate_numbers": _digest(connection, select(RaffleNumber.__table__).where(
                RaffleNumber.number.not_in(ELIGIBLE_NUMBERS)).order_by(RaffleNumber.id)),
            "order_items": full["order_items"], "payment_receipts": full["payment_receipts"],
            "raffles": full["raffles"],
            "historical_audit_logs": _digest(connection, select(AuditLog.__table__).where(
                AuditLog.id <= historical_audit_max).order_by(AuditLog.id)),
        }
        counts = {}
        for table in TABLES:
            counts[table.name] = connection.execute(select(text("count(*)")).select_from(table)).scalar_one()
        return {"historical_audit_max": historical_audit_max, "row_counts": counts,
                "full_fingerprints": full, "protected_fingerprints": protected}


def diagnostics(engine):
    with engine.connect() as connection:
        orders = dict(connection.execute(text("SELECT status, count(*) FROM orders GROUP BY status ORDER BY status")).all())
        numbers = dict(connection.execute(text("SELECT status, count(*) FROM raffle_numbers GROUP BY status ORDER BY status")).all())
        integrity = connection.execute(text("""
            SELECT
              count(*) FILTER (WHERE n.status='AVAILABLE' AND (n.current_order_id IS NOT NULL OR n.reserved_until IS NOT NULL)) AS available_with_owner_or_expiry,
              count(*) FILTER (WHERE n.status='RESERVED' AND (o.id IS NULL OR o.status NOT IN ('RESERVATION','PENDING_PAYMENT','PENDING_REVIEW'))) AS reserved_without_valid_order,
              count(*) FILTER (WHERE n.status='SOLD' AND (o.id IS NULL OR o.status<>'APPROVED')) AS sold_without_approved_order,
              count(*) FILTER (WHERE n.current_order_id IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM order_items i WHERE i.order_id=n.current_order_id AND i.raffle_number_id=n.id
              )) AS numbers_without_matching_order_item,
              count(*) FILTER (WHERE n.status='RESERVED' AND o.status IN ('RESERVATION','PENDING_PAYMENT')
                AND n.reserved_until IS DISTINCT FROM o.expires_at) AS reservation_deadline_mismatch
            FROM raffle_numbers n LEFT JOIN orders o ON o.id=n.current_order_id WHERE n.raffle_id=1
        """)).mappings().one()
        active_order_mismatch = connection.execute(text("""
            SELECT count(*) FROM orders o WHERE o.raffle_id=1
              AND o.status IN ('RESERVATION','PENDING_PAYMENT','PENDING_REVIEW','APPROVED')
              AND (NOT EXISTS (SELECT 1 FROM order_items i WHERE i.order_id=o.id)
                OR EXISTS (SELECT 1 FROM order_items i JOIN raffle_numbers n ON n.id=i.raffle_number_id
                  WHERE i.order_id=o.id AND (n.current_order_id IS DISTINCT FROM o.id
                    OR n.status<>CASE WHEN o.status='APPROVED' THEN 'SOLD' ELSE 'RESERVED' END)))
        """)).scalar_one()
        reassigned = [dict(row) for row in connection.execute(text(
            "SELECT number,status,current_order_id FROM raffle_numbers WHERE number IN ('811','919') ORDER BY number"
        )).mappings()]
        recovery_audits = connection.execute(text(
            "SELECT count(*) FROM audit_logs WHERE action='RECOVER_DRAW_DATE_RESERVATION' "
            "AND metadata_json->>'incident_id'=:incident"
        ), {"incident": INCIDENT_ID}).scalar_one()
        return {"order_states": orders, "number_states": numbers,
                "integrity": {**dict(integrity), "active_orders_with_invalid_claims": active_order_mismatch},
                "excluded_number_owners": reassigned, "recovery_audits": recovery_audits,
                "server_version": "17.11"}


def verify_preservation(baseline, current):
    return {key: current["protected_fingerprints"].get(key) == value
            for key, value in baseline["protected_fingerprints"].items()}
