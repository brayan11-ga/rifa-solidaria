export interface PollingScheduler {
  setInterval(callback: () => void, delayMs: number): number;
  clearInterval(id: number): void;
}

const browserScheduler: PollingScheduler = {
  setInterval: (callback, delayMs) => window.setInterval(callback, delayMs),
  clearInterval: (id) => window.clearInterval(id),
};

export const ORDER_STATUS_POLL_INTERVAL_MS = 7_000;

export function startOrderStatusPolling(
  poll: () => Promise<void> | void,
  scheduler: PollingScheduler = browserScheduler,
): () => void {
  let active = true;
  let requestInFlight = false;
  const timer = scheduler.setInterval(() => {
    if (!active || requestInFlight) return;
    requestInFlight = true;
    void Promise.resolve(poll())
      .catch(() => undefined)
      .finally(() => { requestInFlight = false; });
  }, ORDER_STATUS_POLL_INTERVAL_MS);

  return () => {
    active = false;
    scheduler.clearInterval(timer);
  };
}
