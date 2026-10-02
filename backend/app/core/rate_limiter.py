from collections import OrderedDict, deque
from collections.abc import Callable
from math import ceil
from threading import Lock
from time import monotonic


class InMemoryRateLimiter:
    """Thread-safe sliding-window limiter whose state lives in one process only.

    Counters reset on process restart and are not shared across instances; use a
    distributed storage implementation if the service scales beyond one instance.
    """

    def __init__(self, limit: int, window_seconds: int, clock: Callable[[], float] = monotonic) -> None:
        if limit <= 0 or window_seconds <= 0:
            raise ValueError("Rate limit and window must be greater than zero")
        self.limit = limit
        self.window_seconds = window_seconds
        self._clock = clock
        self._lock = Lock()
        self._requests: OrderedDict[str, deque[float]] = OrderedDict()

    def consume(self, key: str) -> int | None:
        """Record one allowed request, or return its Retry-After seconds."""
        with self._lock:
            now = self._clock()
            cutoff = now - self.window_seconds

            while self._requests:
                _oldest_key, oldest_requests = next(iter(self._requests.items()))
                if oldest_requests[-1] > cutoff:
                    break
                self._requests.popitem(last=False)

            requests = self._requests.get(key)
            if requests is not None:
                while requests and requests[0] <= cutoff:
                    requests.popleft()
                if not requests:
                    del self._requests[key]
                    requests = None

            if requests is not None and len(requests) >= self.limit:
                return max(1, ceil(self.window_seconds - (now - requests[0])))

            if requests is None:
                requests = deque()
                self._requests[key] = requests
            requests.append(now)
            self._requests.move_to_end(key)
            return None
