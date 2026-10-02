const EXPLICIT_TIME_ZONE = /(?:Z|[+-]\d{2}:\d{2})$/i;

export function parseUtcTimestamp(value: string | null | undefined): number | null {
  if (!value || !EXPLICIT_TIME_ZONE.test(value)) return null;
  const timestamp = Date.parse(value);
  return Number.isFinite(timestamp) ? timestamp : null;
}

export function getRemainingSeconds(expiresAt: string | null, serverNowMs = Date.now()): number {
  const expiry = parseUtcTimestamp(expiresAt);
  if (expiry === null) return 0;
  return Math.max(0, Math.ceil((expiry - serverNowMs) / 1000));
}

export function formatCountdown(totalSeconds: number): string {
  const safeSeconds = Math.max(0, Math.floor(totalSeconds));
  const minutes = Math.floor(safeSeconds / 60).toString().padStart(2, "0");
  const seconds = (safeSeconds % 60).toString().padStart(2, "0");
  return `${minutes}:${seconds}`;
}
