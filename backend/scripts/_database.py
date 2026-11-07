"""Explicit target checks and read-only connections for maintenance commands."""

import hashlib
import json
from pathlib import Path
import re

from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url


def database_identity(database_url: str) -> dict:
    url = make_url(database_url)
    host = (url.host or "").lower()
    project = None
    direct = re.fullmatch(r"db\.([a-z0-9]{20})\.supabase\.co", host)
    pooled = re.fullmatch(r"postgres\.([a-z0-9]{20})", url.username or "")
    if direct:
        project = direct[1]
    elif host.endswith(".pooler.supabase.com") and pooled:
        project = pooled[1]
    # A direct connection and a pooler connection to the same logical database
    # have the same fingerprint. Credentials are never included or displayed.
    logical_target = f"{project or host}|{url.database or ''}"
    return {"host": host, "supabase_project_ref": project,
            "database_fingerprint": hashlib.sha256(logical_target.encode()).hexdigest()}


def add_target_arguments(parser):
    parser.add_argument("--identity-only", action="store_true", help="Print host/project/fingerprint without connecting")
    parser.add_argument("--expected-host")
    parser.add_argument("--expected-project")
    parser.add_argument("--apply", action="store_true", help="Requires all explicit authorization arguments")
    parser.add_argument("--confirm")
    parser.add_argument("--render-verified-fingerprint")
    parser.add_argument("--report", type=Path, help="Optional local JSON report; contains no buyer data")


def validate_target(args, database_url: str, authorization: str) -> dict:
    identity = database_identity(database_url)
    if args.identity_only:
        if args.apply:
            raise ValueError("identity_only_cannot_apply")
        return identity
    if not args.expected_host or args.expected_host.lower() != identity["host"]:
        raise ValueError("expected_host_missing_or_mismatch")
    if not args.expected_project or args.expected_project != identity["supabase_project_ref"]:
        raise ValueError("expected_project_missing_or_mismatch")
    if (args.render_verified_fingerprint is not None
        and args.render_verified_fingerprint != identity["database_fingerprint"]):
        raise ValueError("render_verified_fingerprint_mismatch")
    if make_url(database_url).get_backend_name() != "postgresql":
        raise ValueError("maintenance_cli_requires_postgresql")
    if args.apply and (args.confirm != authorization or
                       args.render_verified_fingerprint != identity["database_fingerprint"]):
        raise ValueError("apply_requires_explicit_confirmation_and_render_verified_fingerprint")
    return identity


def maintenance_engine(database_url: str, *, apply: bool):
    url = make_url(database_url)
    if url.get_backend_name() != "postgresql":
        raise ValueError("maintenance_cli_requires_postgresql")
    # Override URL-supplied connection options so a dry run cannot accidentally
    # inherit a read-write session. Refuse non-TLS connections.
    query = dict(url.query)
    query.pop("options", None)
    query.pop("sslmode", None)
    url = url.set(query=query)
    options = ("-c statement_timeout=60000 -c lock_timeout=5000 "
               "-c application_name=rifa_controlled_maintenance "
               f"-c default_transaction_read_only={'off' if apply else 'on'}")
    engine = create_engine(url, hide_parameters=True, connect_args={
        "connect_timeout": 10, "sslmode": "require", "options": options,
    }, isolation_level="SERIALIZABLE" if apply else "REPEATABLE READ",
        execution_options={"postgresql_readonly": not apply})

    @event.listens_for(engine, "begin")
    def verify_read_only(connection):
        if not apply:
            # psycopg2 starts the transaction on this SELECT. Verify before any
            # business query and never initialize the application or its jobs.
            actual = connection.exec_driver_sql("SELECT current_setting('transaction_read_only')").scalar_one()
            if actual != "on":
                raise RuntimeError("database_did_not_enforce_read_only")

    return engine


def emit_report(args, report: dict) -> None:
    payload = json.dumps(report, indent=2, ensure_ascii=False, default=str)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(payload + "\n", encoding="utf-8")
        print(json.dumps({key: value for key, value in report.items() if key not in {
            "candidates", "exclusions", "other_expirations_excluded", "changes",
        }}, ensure_ascii=False, default=str))
    else:
        print(payload)
