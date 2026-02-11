from seatlock.db import Database
from seatlock.service import ReservationService

def test_hold_decrements_inventory_and_confirm_preserves_it(tmp_path):
    service = ReservationService(Database(tmp_path / "x.db"))
    slot = service.create_slot("Workshop", 2)

    hold = service.create_hold(slot, "alice", hold_id="h1")
    assert hold.ok
    assert service.get_slot(slot)["available"] == 1

    confirmed = service.confirm_hold("h1")
    assert confirmed.ok
    inv = service.inventory_invariant(slot)
    assert inv["available"] == 1
    assert inv["occupied"] == 1
    assert inv["valid"] is True

def test_sold_out_does_not_make_inventory_negative(tmp_path):
    service = ReservationService(Database(tmp_path / "x.db"))
    slot = service.create_slot("Workshop", 1)
    assert service.create_hold(slot, "alice", hold_id="h1").ok
    second = service.create_hold(slot, "bob", hold_id="h2")
    assert second.ok is False
    assert second.reason == "sold_out"
    assert service.get_slot(slot)["available"] == 0
