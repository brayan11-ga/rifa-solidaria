const PUBLIC_TICKET_CODE_PATTERN = /^RS-[A-HJ-NP-Z2-9]{16}$/i;

export function formatPublicTicketCode(order: { public_code: string }): string {
  return order.public_code;
}

export function normalizePublicTicketCode(value: string): string | null {
  const normalized = value.trim().toUpperCase();
  return PUBLIC_TICKET_CODE_PATTERN.test(normalized) ? normalized : null;
}
