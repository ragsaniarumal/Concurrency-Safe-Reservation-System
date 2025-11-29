from __future__ import annotations

import threading
import time


class UnsafeInventory:
    """Deliberately broken read-check-write inventory for race demonstrations."""

    def __init__(self, capacity: int, barrier: threading.Barrier | None = None):
        self.capacity = int(capacity)
        self.available = int(capacity)
        self.confirmed = 0
        self.barrier = barrier

    def reserve(self):
        seen = self.available
        if seen <= 0:
            return False

        if self.barrier is not None:
            try:
                self.barrier.wait(timeout=2)
            except threading.BrokenBarrierError:
                pass

        # Widen the race window so concurrent callers can all act on stale state.
        time.sleep(0.002)
        self.available = seen - 1
        self.confirmed += 1
        return True

    @property
    def oversold_by(self):
        return max(0, self.confirmed - self.capacity)
