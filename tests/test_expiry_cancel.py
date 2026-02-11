from seatlock.db import Database
from seatlock.service import ReservationService

class Clock:
    def __init__(self): self.t = 100.0
    def __call__(self): return self.t
    def advance(self, n): self.t += n

def test_expiry_returns_capacity(tmp_path):
    clock = Clock()
    service = ReservationService(
        Database(tmp_path / "x.db"),
        hold_ttl_seconds=10,
        clock=clock,
    )
    slot = service.create_slot("Workshop", 1)
    assert service.create_hold(slot, "alice", hold_id="h1").ok
    assert service.get_slot(slot)["available"] == 0

    clock.advance(11)
    assert service.expire_holds() == 1
    assert service.get_slot(slot)["available"] == 1
    assert service.get_hold("h1")["status"] == "expired"

def test_cancel_confirmed_reservation_returns_capacity_once(tmp_path):
    service = ReservationService(Database(tmp_path / "x.db"))
    slot = service.create_slot("Workshop", 1)
    service.create_hold(slot, "alice", hold_id="h1")
    service.confirm_hold("h1")

    assert service.cancel_hold("h1") is True
    assert service.get_slot(slot)["available"] == 1
    assert service.cancel_hold("h1") is False
    assert service.get_slot(slot)["available"] == 1
