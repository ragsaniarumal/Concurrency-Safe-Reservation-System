from concurrent.futures import ThreadPoolExecutor
from seatlock.db import Database
from seatlock.service import ReservationService

def test_atomic_path_never_exceeds_capacity(tmp_path):
    service = ReservationService(Database(tmp_path / "x.db"))
    slot = service.create_slot("Workshop", 4)

    def attempt(i):
        return service.create_hold(
            slot,
            f"user-{i}",
            hold_id=f"h-{i}",
            idempotency_key=f"req-{i}",
        )

    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(attempt, range(40)))

    assert sum(r.ok for r in results) == 4
    assert service.get_slot(slot)["available"] == 0
    assert service.inventory_invariant(slot)["valid"] is True
