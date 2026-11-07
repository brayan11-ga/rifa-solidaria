"""Single inclusive Colombia draw-date rule and controlled deadline extensions."""

from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import or_, select, text, update
from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog
from app.models.order import Order, OrderItem, PaymentReceipt
from app.models.raffle import RaffleNumber

COLOMBIA = timezone(timedelta(hours=-5), "America/Bogota")


def draw_deadline_utc(draw_date: date) -> datetime:
    """The draw date is inclusive; close at the following Colombia midnight."""
    return datetime.combine(draw_date + timedelta(days=1), time.min, COLOMBIA).astimezone(timezone.utc)


def is_draw_boundary(value: datetime | None) -> bool:
    return value is not None and value.astimezone(COLOMBIA).time() == time.min


def stale_draw_order_ids(
    db: Session, raffle_id: int | None, target: datetime,
    reservation_minutes: int, review_hours: int,
) -> list[int]:
    """Fail closed for obsolete draw-bound holds; never silently resurrect them.

Non-midnight deadlines are individual timeouts, not historical draw closes.
They retain their existing expiration behavior.
"""
    query = select(Order).where(Order.status.in_(("RESERVATION", "PENDING_PAYMENT", "PENDING_REVIEW"))).order_by(Order.id)
    if raffle_id is not None:
        query = query.where(Order.raffle_id == raffle_id)
    orders = list(db.scalars(query))
    receipts = {r.order_id: r for r in db.scalars(select(PaymentReceipt).where(
        PaymentReceipt.order_id.in_([o.id for o in orders if o.status == "PENDING_REVIEW"])
    ))}
    stale = []
    for order in orders:
        deadline = order.payment_review_expires_at if order.status == "PENDING_REVIEW" else order.expires_at
        if order.status == "RESERVATION":
            if deadline is None or (deadline != target and is_draw_boundary(deadline)):
                stale.append(order.id)
        elif deadline is not None and deadline < target and is_draw_boundary(deadline):
            if order.status == "PENDING_PAYMENT":
                individual = order.created_at + timedelta(minutes=reservation_minutes)
            else:
                receipt = receipts.get(order.id)
                if receipt is None:
                    stale.append(order.id)  # Ambiguous evidence must not release numbers.
                    continue
                individual = receipt.uploaded_at + timedelta(hours=review_hours)
            if individual > deadline:
                stale.append(order.id)
    return stale


class DeadlineExtensionConflict(RuntimeError):
    def __init__(self, report: dict):
        super().__init__("Deadline extension blocked; inspect the non-personal report")
        self.report = report


def extend_draw_deadlines(
    db: Session, *, raffle_id: int, previous_close: datetime, draw_date: date,
    reservation_minutes: int, review_hours: int, apply: bool = False,
    now: datetime | None = None,
) -> dict:
    """Extend still-live draw-capped holds only. Expired orders are never revived.

Invoke during a controlled date change, before the old close. The recovery of
already-expired incident orders is intentionally a separate operation.
"""
    if db.in_transaction() or db.new or db.dirty or db.deleted:
        raise ValueError("Deadline extension requires a fresh, clean session")
    now = now or datetime.now(timezone.utc)
    target = draw_deadline_utc(draw_date)
    if previous_close.tzinfo is None or not is_draw_boundary(previous_close) or target <= previous_close:
        raise ValueError("extension_requires_an_explicit_earlier_colombia_midnight")
    if reservation_minutes <= 0 or review_hours <= 0:
        raise ValueError("individual_time_limits_must_be_positive")
    operation_id = f"DRAW-DEADLINE-EXTENSION:{raffle_id}:{previous_close.isoformat()}:{target.isoformat()}"
    report = {"operation_id": operation_id, "mode": "apply" if apply else "dry-run",
              "previous_close": previous_close.isoformat(), "new_close": target.isoformat(),
              "changes": [], "conflicts": [], "applied_orders": 0}
    with db.begin(), db.no_autoflush:
        if apply and db.bind.dialect.name == "postgresql":
            db.execute(text("SELECT pg_advisory_xact_lock(20261106, 143214)"))
        query = select(Order).where(Order.raffle_id == raffle_id, or_(
            (Order.status.in_(("RESERVATION", "PENDING_PAYMENT"))) & (Order.expires_at == previous_close),
            (Order.status == "PENDING_REVIEW") & (Order.payment_review_expires_at == previous_close),
        )).order_by(Order.id)
        if apply:
            query = query.with_for_update()
        orders = list(db.scalars(query))
        if orders and now >= previous_close:
            report["conflicts"].append("old_close_passed_requires_separate_incident_review")
        item_query = select(OrderItem).where(OrderItem.order_id.in_([o.id for o in orders])).order_by(OrderItem.id)
        if apply:
            item_query = item_query.with_for_update()
        items = list(db.scalars(item_query))
        number_query = select(RaffleNumber).where(
            RaffleNumber.id.in_([i.raffle_number_id for i in items])
        ).order_by(RaffleNumber.id)
        if apply:
            number_query = number_query.with_for_update()
        numbers = {n.id: n for n in db.scalars(number_query)}
        receipts = {r.order_id: r for r in db.scalars(select(PaymentReceipt).where(
            PaymentReceipt.order_id.in_([o.id for o in orders])
        ))}
        proposals = []
        for order in orders:
            order_items = [i for i in items if i.order_id == order.id]
            rows = [numbers[i.raffle_number_id] for i in order_items if i.raffle_number_id in numbers]
            receipt = receipts.get(order.id)
            if (not rows or len(rows) != len(order_items) or
                any(n.raffle_id != raffle_id or n.status != "RESERVED" or n.current_order_id != order.id for n in rows)):
                report["conflicts"].append({"order_id": order.id, "reason": "number_ownership_mismatch"})
                continue
            column = "expires_at"
            new_deadline = target
            if order.status == "PENDING_REVIEW":
                if receipt is None or receipt.status != "PENDING" or any(n.reserved_until is not None for n in rows):
                    report["conflicts"].append({"order_id": order.id, "reason": "review_evidence_mismatch"})
                    continue
                column = "payment_review_expires_at"
                new_deadline = min(receipt.uploaded_at + timedelta(hours=review_hours), target)
            else:
                if receipt is not None or order.payment_review_expires_at is not None or any(
                    n.reserved_until != previous_close for n in rows
                ):
                    report["conflicts"].append({"order_id": order.id, "reason": "reservation_evidence_mismatch"})
                    continue
                if order.status == "PENDING_PAYMENT":
                    new_deadline = min(order.created_at + timedelta(minutes=reservation_minutes), target)
            if new_deadline <= previous_close:
                continue  # An individual timeout must never become a draw-long hold.
            entry = {"order_id": order.id, "status": order.status, "deadline_column": column,
                     "previous_deadline": previous_close.isoformat(), "new_deadline": new_deadline.isoformat(),
                     "numbers": sorted(n.number for n in rows)}
            report["changes"].append(entry)
            proposals.append((order, rows, column, new_deadline, entry))
        remaining_stale = set(stale_draw_order_ids(
            db, raffle_id, target, reservation_minutes, review_hours
        )) - {o.id for o, *_ in proposals}
        if remaining_stale:
            report["conflicts"].append({"reason": "other_obsolete_draw_deadlines", "order_ids": sorted(remaining_stale)})
        report["proposed_orders"] = len(proposals)
        report["ready"] = not report["conflicts"]
        if apply:
            if not report["ready"]:
                raise DeadlineExtensionConflict(report)
            for order, rows, column, deadline, entry in proposals:
                changed = db.execute(update(Order).where(
                    Order.id == order.id, Order.status == order.status,
                    getattr(Order, column) == previous_close,
                ).values({column: deadline, "updated_at": now}).execution_options(synchronize_session=False))
                if changed.rowcount != 1:
                    raise DeadlineExtensionConflict({**report, "ready": False, "conflicts": ["concurrent_order_change"]})
                if column == "expires_at":
                    for number in rows:
                        changed = db.execute(update(RaffleNumber).where(
                            RaffleNumber.id == number.id, RaffleNumber.status == "RESERVED",
                            RaffleNumber.current_order_id == order.id,
                            RaffleNumber.reserved_until == previous_close,
                        ).values(reserved_until=deadline, updated_at=now).execution_options(synchronize_session=False))
                        if changed.rowcount != 1:
                            raise DeadlineExtensionConflict({**report, "ready": False, "conflicts": ["concurrent_number_change"]})
                db.add(AuditLog(action="EXTEND_DRAW_DEADLINE", entity_type="ORDER", entity_id=order.id,
                                metadata_json={"operation_id": operation_id, **entry,
                                               "reservation_minutes": reservation_minutes, "review_hours": review_hours},
                                created_at=now))
            db.flush()
            report["applied_orders"] = len(proposals)
        return report
