import type { OrderStatus } from "../types/purchase";

export const orderStatusLabel: Record<OrderStatus, string> = {
  PENDING_PAYMENT: "Pendiente de pago",
  PENDING_REVIEW: "Pendiente de revisión",
  APPROVED: "Aprobada",
  REJECTED: "Rechazada",
  EXPIRED: "Vencida",
  CANCELLED: "Cancelada",
};

export function orderStatusClass(status: OrderStatus): string {
  switch (status) {
    case "PENDING_PAYMENT":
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
