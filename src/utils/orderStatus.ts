import type { OrderStatus } from "../types/purchase";

export const orderStatusLabel: Record<OrderStatus, string> = {
  PENDING_PAYMENT: "Reserva pendiente de pago",
  RESERVATION: "Reserva pendiente de pago",
  PENDING_REVIEW: "Pago pendiente de confirmación",
  APPROVED: "Pago confirmado",
  REJECTED: "Pago rechazado",
  EXPIRED: "Reserva vencida",
  CANCELLED: "Orden cancelada",
};

export function orderStatusClass(status: OrderStatus): string {
  switch (status) {
    case "PENDING_PAYMENT":
    case "RESERVATION":
    case "PENDING_REVIEW":
      return "pendingStatus";
    case "APPROVED":
      return "approvedStatus";
    case "REJECTED":
    case "EXPIRED":
      return "rejectedStatus";
    case "CANCELLED":
      return "status";
  }
}
