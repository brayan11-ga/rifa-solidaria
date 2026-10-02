export function canContinuePublicOrder(status: string): boolean {
  return status === "PENDING_PAYMENT" || status === "PENDING_REVIEW";
}

export function canStartNewPurchase(status: string): boolean {
  return status === "PENDING_REVIEW" || status === "APPROVED" || status === "REJECTED" || status === "EXPIRED";
}
