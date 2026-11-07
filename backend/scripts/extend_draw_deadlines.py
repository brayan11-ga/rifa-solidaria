"""Controlled extension of still-live reservations after a draw-date change."""

import argparse
from datetime import datetime
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    try:
        from scripts._database import add_target_arguments, emit_report, maintenance_engine, validate_target
        add_target_arguments(parser)
        parser.add_argument("--previous-close", help="Previous exclusive close, ISO 8601 with UTC offset")
        args = parser.parse_args(argv)
        from app.core.config import settings
        from app.services.draw_deadlines import DeadlineExtensionConflict, extend_draw_deadlines
        from sqlalchemy.orm import Session
        identity = validate_target(args, settings.DATABASE_URL, "EXTEND-DRAW-DEADLINES")
        if args.identity_only:
            emit_report(args, {"database": identity})
            return 0
        if not args.previous_close:
            raise ValueError("previous_close_required")
        previous = datetime.fromisoformat(args.previous_close)
        engine = maintenance_engine(settings.DATABASE_URL, apply=args.apply)
        try:
            with Session(engine, autoflush=False, expire_on_commit=False) as db:
                try:
                    report = extend_draw_deadlines(
                        db, raffle_id=settings.RAFFLE_ID, previous_close=previous,
                        draw_date=settings.RAFFLE_DRAW_DATE,
                        reservation_minutes=settings.RESERVATION_EXPIRE_MINUTES,
                        review_hours=settings.PAYMENT_REVIEW_HOURS, apply=args.apply,
                    )
                except DeadlineExtensionConflict as conflict:
                    report = conflict.report
            report["database"] = identity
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
                      "previous_close_required", "extension_requires_an_explicit_earlier_colombia_midnight",
                      "individual_time_limits_must_be_positive"}
        print(json.dumps({"error": str(exc) if str(exc) in safe_codes else "invalid_arguments_or_configuration"}))
        return 2
    except Exception as exc:
        print(json.dumps({"error": "maintenance_failed_details_suppressed", "type": type(exc).__name__}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
