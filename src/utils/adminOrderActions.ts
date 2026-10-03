import type { AdminOrder, AdminUser, OrderStatus } from "../types/purchase";

const BUYER_EDITABLE_STATES: OrderStatus[] = ["RESERVATION", "PENDING_PAYMENT", "PENDING_REVIEW", "APPROVED"];
const ACTIVE_UNPAID_STATES: OrderStatus[] = ["RESERVATION", "PENDING_PAYMENT"];
type OrderManagementRecord = Pick<AdminOrder, "status" | "sale_type" | "receipt" | "created_by_admin_id">;
type OrderManagementActor = Pick<AdminUser, "id" | "role">;

function isOwnAdministrativeReservation(order: OrderManagementRecord, actor: OrderManagementActor): boolean {
  return actor.role === "ADMIN"
    && order.status === "RESERVATION"
    && order.sale_type === "MANUAL"
    && order.created_by_admin_id === actor.id
    && !order.receipt;
}

export function canEditOrderBuyer(order: OrderManagementRecord, actor: OrderManagementActor): boolean {
  if (actor.role === "SUPER_ADMIN") return BUYER_EDITABLE_STATES.includes(order.status);
  return isOwnAdministrativeReservation(order, actor);
}

export function canEditOrderNumbers(order: OrderManagementRecord, actor: OrderManagementActor): boolean {
  if (actor.role === "ADMIN") return isOwnAdministrativeReservation(order, actor) && !order.receipt;
  return ACTIVE_UNPAID_STATES.includes(order.status)
    || (order.status === "APPROVED" && order.sale_type === "MANUAL" && !order.receipt);
}

export function canCancelOrder(order: OrderManagementRecord, actor: OrderManagementActor): boolean {
  return canEditOrderNumbers(order, actor);
}

export function requiresCancellationConfirmation(
  order: OrderManagementRecord,
): boolean {
  return order.status === "APPROVED" && order.sale_type === "MANUAL" && !order.receipt;
}

export function editableNumberLimit(
  order: OrderManagementRecord,
): number {
  return requiresCancellationConfirmation(order) ? 900 : 5;
}

export function selectionLimitReached(selectedCount: number, limit: number | undefined): boolean {
  return typeof limit === "number" && selectedCount >= limit;
}
