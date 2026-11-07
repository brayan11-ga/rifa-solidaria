"""Default: read-only simulation. --apply is reserved for a later authorization."""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    # Imports stay inside the protected entry point: configuration and connection
    # errors must never print a URL, a password, SQL parameters or a traceback.
    try:
        from scripts._database import add_target_arguments, emit_report, maintenance_engine, validate_target
        add_target_arguments(parser)
        args = parser.parse_args(argv)
        from app.core.config import settings
        from app.services.reservation_recovery import NEW_DEADLINE, RecoveryConflict, run_recovery
        from app.services.reservation_recovery_manifest import INCIDENT_ID
        from app.services.draw_deadlines import draw_deadline_utc
        from sqlalchemy.orm import Session

        identity = validate_target(args, settings.DATABASE_URL, INCIDENT_ID)
        if args.identity_only:
            emit_report(args, {"database": identity})
            return 0
        if settings.RAFFLE_ID != 1 or draw_deadline_utc(settings.RAFFLE_DRAW_DATE) != NEW_DEADLINE:
            raise ValueError("configured_raffle_or_draw_deadline_mismatch")
        engine = maintenance_engine(settings.DATABASE_URL, apply=args.apply)
        try:
            with Session(engine, autoflush=False, expire_on_commit=False) as db:
                try:
                    report = run_recovery(db, apply=args.apply)
                except RecoveryConflict as conflict:
                    report = conflict.report
            report["database"] = identity
            report["database_identity_verified_against_arguments"] = True
            report["render_identity_verified_by_operator"] = args.render_verified_fingerprint == identity["database_fingerprint"]
            report["database_transaction_read_only"] = not args.apply
            emit_report(args, report)
            return 0 if report["ready"] else 2
        finally:
            engine.dispose()
    except ValueError as exc:
        safe_codes = {"identity_only_cannot_apply", "expected_host_missing_or_mismatch",
                      "expected_project_missing_or_mismatch", "maintenance_cli_requires_postgresql",
                      "apply_requires_explicit_confirmation_and_render_verified_fingerprint",
                      "render_verified_fingerprint_mismatch",
                      "configured_raffle_or_draw_deadline_mismatch"}
        print(json.dumps({"error": str(exc) if str(exc) in safe_codes else "invalid_arguments_or_configuration"}))
        return 2
    except Exception as exc:
        print(json.dumps({"error": "maintenance_failed_details_suppressed", "type": type(exc).__name__}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
