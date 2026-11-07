"""Local restored-copy experiment. Production connection settings are never loaded."""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", choices=("127.0.0.1", "localhost"), default="127.0.0.1")
    parser.add_argument("--port", choices=(55432,), type=int, default=55432)
    parser.add_argument("--database", choices=("rifa_restore_test",), default="rifa_restore_test")
    parser.add_argument("--incident-id", choices=("RIFA-2026-11-06-DRAW-DATE-RECOVERY",), required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm")
    parser.add_argument("--baseline", type=Path, required=True, help="Non-personal fingerprint baseline from dry run")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        from scripts._local_postgres import (
            LocalSafetyError, container_connection, local_engine, snapshot, diagnostics, verify_preservation,
        )
        from app.services.reservation_recovery import run_recovery
        from sqlalchemy.orm import Session
        if args.apply and args.confirm != args.incident_id:
            raise LocalSafetyError("local_apply_requires_explicit_incident_confirmation")
        url, identity = container_connection(host=args.host, port=args.port, database=args.database,
                                             incident_id=args.incident_id)
        reader = local_engine(url)
        try:
            with Session(reader, autoflush=False) as db:
                plan = run_recovery(db)
            if not plan["ready"]:
                raise LocalSafetyError("local_simulation_does_not_match_incident")
            if args.baseline.exists():
                baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
                current = snapshot(reader, historical_audit_max=baseline["historical_audit_max"])
                if not all(verify_preservation(baseline, current).values()):
                    raise LocalSafetyError("local_protected_data_changed_since_baseline")
                if plan["proposed_orders"] and baseline["full_fingerprints"] != current["full_fingerprints"]:
                    raise LocalSafetyError("local_original_snapshot_changed")
            elif args.apply:
                raise LocalSafetyError("local_apply_requires_existing_dry_run_baseline")
            else:
                baseline = snapshot(reader)
                args.baseline.parent.mkdir(parents=True, exist_ok=True)
                args.baseline.write_text(json.dumps(baseline, indent=2) + "\n", encoding="utf-8")
            report = plan
            if args.apply:
                writer = local_engine(url, apply=True)
                try:
                    with Session(writer, autoflush=False) as db:
                        report = run_recovery(db, apply=True)
                finally:
                    writer.dispose()
            after = snapshot(reader, historical_audit_max=baseline["historical_audit_max"])
            report["preservation_checks"] = verify_preservation(baseline, after)
            report["diagnostics"] = diagnostics(reader)
            report["local_database"] = identity
            report["database_transaction_read_only"] = not args.apply
            report["production_settings_loaded"] = "app.core.config" in sys.modules
            if report["production_settings_loaded"] or not all(report["preservation_checks"].values()):
                raise LocalSafetyError("local_post_run_preservation_or_isolation_failed")
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
            print(json.dumps({key: value for key, value in report.items()
                              if key not in {"candidates", "exclusions", "other_expirations_excluded"}}, default=str))
            return 0
        finally:
            reader.dispose()
    except Exception as exc:
        safe = str(exc) if type(exc).__name__ == "LocalSafetyError" else "local_lab_failed_details_suppressed"
        print(json.dumps({"error": safe, "type": type(exc).__name__}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
