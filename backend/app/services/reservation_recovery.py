"""One-transaction recovery of original orders; never invokes application flows."""

from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog
from app.models.order import Order, OrderItem, PaymentReceipt
from app.models.raffle import RaffleNumber
from app.services.reservation_recovery_manifest import (
    INCIDENT_ID, EXPECTED_ORDERS, EXPECTED_NUMBERS, EXCLUDED_ORDERS,
    ORIGINAL_NUMBERS, ORIGINAL_AUDITS,
)

OLD_DEADLINE = datetime(2026, 11, 6, 5, tzinfo=timezone.utc)
NEW_DEADLINE = datetime(2026, 11, 13, 5, tzinfo=timezone.utc)
AUDIT_START = datetime(2026, 11, 6, 5, 24, 55, tzinfo=timezone.utc)
AUDIT_END = datetime(2026, 11, 6, 5, 24, 56, tzinfo=timezone.utc)
RECOVERY_ACTION = "RECOVER_DRAW_DATE_RESERVATION"
MANIFEST_DIGEST = hashlib.sha256(json.dumps(ORIGINAL_NUMBERS, sort_keys=True).encode()).hexdigest()


class RecoveryConflict(RuntimeError):
    def __init__(self, report: dict):
        super().__init__("Recovery blocked; inspect the non-personal report")
        self.report = report


def _iso(value):
    return value.isoformat() if value is not None else None


def _metadata(order_id: int) -> dict:
    return {
        "incident_id": INCIDENT_ID, "manifest_sha256": MANIFEST_DIGEST,
        "original_expire_audit_id": ORIGINAL_AUDITS[order_id],
        "previous_status": "EXPIRED", "new_status": "RESERVATION",
        "numbers": list(ORIGINAL_NUMBERS[order_id]),
        "previous_expires_at": OLD_DEADLINE.isoformat(),
        "new_expires_at": NEW_DEADLINE.isoformat(),
        "previous_number_status": "AVAILABLE", "new_number_status": "RESERVED",
        "previous_current_order_id": None, "new_current_order_id": order_id,
        "previous_reserved_until": None, "new_reserved_until": NEW_DEADLINE.isoformat(),
    }


def run_recovery(db: Session, *, apply: bool = False, now: datetime | None = None) -> dict:
    """Use a fresh session. Dry runs only SELECT; apply commits once or rolls back all.

CLI authorization and database identity checks are separate from this testable
service. PostgreSQL apply serializes recovery runs and locks original records.
"""
    if db.in_transaction() or db.new or db.dirty or db.deleted:
        raise ValueError("Recovery requires a fresh, clean session")
    now = now or datetime.now(timezone.utc)
    with db.begin(), db.no_autoflush:
        if apply and db.bind.dialect.name == "postgresql":
            db.execute(text("SELECT pg_advisory_xact_lock(20261106, 143214)"))
        order_query = select(Order).where(Order.id.in_(ORIGINAL_NUMBERS)).order_by(Order.id)
        if apply:
            order_query = order_query.with_for_update()
        orders = {o.id: o for o in db.scalars(order_query)}
        item_query = select(OrderItem).where(OrderItem.order_id.in_(ORIGINAL_NUMBERS)).order_by(OrderItem.id)
        if apply:
            item_query = item_query.with_for_update()
        items = list(db.scalars(item_query))
        items_by_order = defaultdict(list)
        for item in items:
            items_by_order[item.order_id].append(item)
        number_query = select(RaffleNumber).where(
            RaffleNumber.raffle_id == 1,
            RaffleNumber.number.in_({n for values in ORIGINAL_NUMBERS.values() for n in values}),
        ).order_by(RaffleNumber.id)
        if apply:
            number_query = number_query.with_for_update()
        numbers = {n.id: n for n in db.scalars(number_query)}
        logs = list(db.scalars(select(AuditLog).where(
            (AuditLog.entity_type == "ORDER") & AuditLog.entity_id.in_(ORIGINAL_NUMBERS)
            | (AuditLog.id.between(454, 598))
            | (AuditLog.action == RECOVERY_ACTION)
        ).order_by(AuditLog.id)))
        original_logs = {log.id: log for log in logs if 454 <= log.id <= 598}
        receipts = set(db.scalars(select(PaymentReceipt.order_id).where(
            PaymentReceipt.order_id.in_(ORIGINAL_NUMBERS)
        )))
        current_claims = defaultdict(set)
        for owner_id, value in db.execute(select(RaffleNumber.current_order_id, RaffleNumber.number).where(
            RaffleNumber.current_order_id.in_(ORIGINAL_NUMBERS)
        )):
            current_claims[owner_id].add(value)
        recovery_logs = [log for log in logs if
                         (log.metadata_json or {}).get("incident_id") == INCIDENT_ID]
        recovered_by_order = defaultdict(list)
        for log in recovery_logs:
            recovered_by_order[log.entity_id].append(log)
        report = {
            "incident_id": INCIDENT_ID, "mode": "apply" if apply else "dry-run",
            "generated_at_utc": now.isoformat(),
            "old_deadline_utc": OLD_DEADLINE.isoformat(),
            "new_deadline_utc": NEW_DEADLINE.isoformat(),
            "expected_orders": EXPECTED_ORDERS, "expected_numbers": EXPECTED_NUMBERS,
            "proposed_orders": 0, "proposed_numbers": 0, "already_recovered_orders": 0,
            "candidates": [], "exclusions": [], "conflicts": [],
        }
        if now >= NEW_DEADLINE:
            report["conflicts"].append("recovery_deadline_already_passed")
        if len(original_logs) != 145:
            report["conflicts"].append("original_audit_set_changed")
        for order_id, audit_id in ORIGINAL_AUDITS.items():
            audit = original_logs.get(audit_id)
            if not audit or not (
                audit.action == "EXPIRE_ORDER" and audit.entity_type == "ORDER"
                and audit.entity_id == order_id
                and (audit.metadata_json or {}).get("reason") == "unpaid_reservation_deadline"
                and AUDIT_START <= audit.created_at < AUDIT_END
            ):
                report["conflicts"].append({"order_id": order_id, "reason": "original_audit_manifest_mismatch"})
        eligible = set(ORIGINAL_NUMBERS) - EXCLUDED_ORDERS
        if recovery_logs and set(recovered_by_order) != eligible:
            report["conflicts"].append("partial_or_foreign_previous_recovery")
        proposals = []
        for order_id, expected_values in sorted(ORIGINAL_NUMBERS.items()):
            order = orders.get(order_id)
            owned_items = items_by_order[order_id]
            rows = [numbers.get(item.raffle_number_id) for item in owned_items]
            entry = {
                "order_id": order_id, "status": order.status if order else None,
                "expires_at": _iso(order.expires_at) if order else None,
                "payment_review_expires_at": _iso(order.payment_review_expires_at) if order else None,
                "has_receipt": order_id in receipts,
                "numbers": [{"number": n.number, "status": n.status,
                             "current_order_id": n.current_order_id,
                             "reserved_until": _iso(n.reserved_until)} for n in rows if n],
                "expected_numbers": list(expected_values), "reasons": [],
            }
            if order_id in EXCLUDED_ORDERS:
                entry["reasons"] = ["mandatory_exclusion_reassigned_number"]
                report["exclusions"].append(entry)
                continue
            errors = entry["reasons"]
            audit = original_logs.get(ORIGINAL_AUDITS[order_id])
            if not audit or not (
                audit.action == "EXPIRE_ORDER" and audit.entity_type == "ORDER"
                and audit.entity_id == order_id
                and (audit.metadata_json or {}).get("reason") == "unpaid_reservation_deadline"
                and AUDIT_START <= audit.created_at < AUDIT_END
            ):
                errors.append("original_expiration_audit_mismatch")
            if not order or order.raffle_id != 1:
                errors.append("missing_order_or_wrong_raffle")
            if sorted(n.number for n in rows if n) != list(expected_values) or any(n is None for n in rows):
                errors.append("original_order_items_changed")
            if any(item.unit_price != 10_000 for item in owned_items):
                errors.append("original_item_price_changed")
            if order and order.total_amount != sum(item.unit_price for item in owned_items):
                errors.append("order_amount_mismatch_requires_review")
            if order_id in receipts:
                errors.append("receipt_requires_manual_review")
            if order and order.payment_review_expires_at is not None:
                errors.append("payment_review_evidence")
            prior = recovered_by_order.get(order_id, [])
            for log in logs:
                if log.entity_id != order_id or log.entity_type != "ORDER":
                    continue
                if ("RECOVER" in log.action or "RESTORE" in log.action) and log not in prior:
                    errors.append("other_recovery_evidence")
                if log.created_at >= AUDIT_END and log.action in {
                    "APPROVE_ORDER", "REJECT_ORDER", "MANUAL_SALE",
                    "ADMIN_ORDER_CANCELLED", "ADMIN_ORDER_NUMBERS_UPDATED",
                }:
                    errors.append("post_incident_order_change_requires_review")
            if recovery_logs:
                if len(prior) != 1 or prior[0].action != RECOVERY_ACTION or prior[0].metadata_json != _metadata(order_id):
                    errors.append("incompatible_previous_recovery_audit")
                if not order or order.status != "RESERVATION" or order.expires_at != NEW_DEADLINE:
                    errors.append("previous_recovery_order_drift")
                if any(n and (n.status != "RESERVED" or n.current_order_id != order_id
                              or n.reserved_until != NEW_DEADLINE) for n in rows):
                    errors.append("previous_recovery_number_drift")
                if current_claims[order_id] != set(expected_values):
                    errors.append("previous_recovery_claims_drift")
                if not errors:
                    entry["result"] = "already_recovered"
                    report["already_recovered_orders"] += 1
            else:
                if not order or order.status != "EXPIRED" or order.expires_at != OLD_DEADLINE:
                    errors.append("order_no_longer_matches_expired_incident_state")
                if any(n and (n.status != "AVAILABLE" or n.current_order_id is not None
                              or n.reserved_until is not None) for n in rows):
                    errors.append("number_not_free_requires_manual_review")
                if current_claims[order_id]:
                    errors.append("expired_order_has_unexpected_current_claims")
                if not errors:
                    entry["result"] = "proposed"
                    proposals.append((order, rows))
            if errors:
                entry["result"] = "blocked"
                report["conflicts"].append({"order_id": order_id, "reasons": errors})
            report["candidates"].append(entry)
        # Individual payment/review timeouts are evidence for exclusion, never candidates.
        other_expirations = list(db.execute(select(AuditLog.entity_id, AuditLog.metadata_json).where(
            AuditLog.action == "EXPIRE_ORDER", AuditLog.entity_type == "ORDER",
            AuditLog.entity_id.not_in(ORIGINAL_NUMBERS),
        )))
        report["other_expirations_excluded"] = [
            {"order_id": order_id, "reason": (metadata or {}).get("reason")
             if (metadata or {}).get("reason") in {"reservation_timeout", "review_timeout"}
             else "other_expiration_not_in_incident"}
            for order_id, metadata in other_expirations
        ]
        report["proposed_orders"] = len(proposals)
        report["proposed_numbers"] = sum(len(rows) for _, rows in proposals)
        report["already_recovered_numbers"] = sum(
            len(entry["expected_numbers"]) for entry in report["candidates"]
            if entry.get("result") == "already_recovered"
        )
        if recovery_logs:
            if (report["already_recovered_orders"], report["already_recovered_numbers"]) != (EXPECTED_ORDERS, EXPECTED_NUMBERS):
                report["conflicts"].append("previous_recovery_count_mismatch")
        elif (len(proposals), report["proposed_numbers"]) != (EXPECTED_ORDERS, EXPECTED_NUMBERS):
            report["conflicts"].append("expected_143_orders_214_numbers_not_met")
        report["ready"] = not report["conflicts"]
        report["applied_orders"] = 0
        if apply:
            if not report["ready"]:
                raise RecoveryConflict(report)
            # All rows were locked and validated before the first write. Conditions
            # also protect against ownership changes on engines without row locks.
            for order, rows in proposals:
                changed = db.execute(update(Order).where(
                    Order.id == order.id, Order.raffle_id == 1,
                    Order.status == "EXPIRED", Order.expires_at == OLD_DEADLINE,
                    Order.payment_review_expires_at.is_(None),
                    ~select(PaymentReceipt.id).where(PaymentReceipt.order_id == Order.id).exists(),
                ).values(status="RESERVATION", expires_at=NEW_DEADLINE, updated_at=now)
                  .execution_options(synchronize_session=False))
                if changed.rowcount != 1:
                    raise RecoveryConflict({**report, "ready": False, "conflicts": ["concurrent_order_change"]})
                for number in rows:
                    changed = db.execute(update(RaffleNumber).where(
                        RaffleNumber.id == number.id, RaffleNumber.raffle_id == 1,
                        RaffleNumber.status == "AVAILABLE", RaffleNumber.current_order_id.is_(None),
                        RaffleNumber.reserved_until.is_(None),
                    ).values(status="RESERVED", current_order_id=order.id,
                             reserved_until=NEW_DEADLINE, updated_at=now)
                      .execution_options(synchronize_session=False))
                    if changed.rowcount != 1:
                        raise RecoveryConflict({**report, "ready": False, "conflicts": ["concurrent_number_change"]})
                db.add(AuditLog(action=RECOVERY_ACTION, entity_type="ORDER", entity_id=order.id,
                                metadata_json=_metadata(order.id), created_at=now))
            db.flush()
            recovered_ids = [order.id for order, _ in proposals]
            final_orders = list(db.execute(select(Order.id, Order.status, Order.expires_at).where(
                Order.id.in_(recovered_ids)
            )))
            final_numbers = list(db.execute(select(
                RaffleNumber.number, RaffleNumber.status, RaffleNumber.current_order_id,
                RaffleNumber.reserved_until,
            ).where(RaffleNumber.current_order_id.in_(recovered_ids))))
            expected_owners = {number: order.id for order, rows in proposals for number in (n.number for n in rows)}
            if (len(final_orders) != len(proposals)
                or any(status != "RESERVATION" or deadline != NEW_DEADLINE for _, status, deadline in final_orders)
                or len(final_numbers) != len(expected_owners)
                or any(status != "RESERVED" or owner != expected_owners.get(number) or deadline != NEW_DEADLINE
                       for number, status, owner, deadline in final_numbers)):
                raise RecoveryConflict({**report, "ready": False, "conflicts": ["post_update_invariant_failed"]})
            report["applied_orders"] = len(proposals)
        return report
