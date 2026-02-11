from seatlock.db import Database
from seatlock.service import ReservationService

def test_idempotent_hold_does_not_consume_second_seat(tmp_path):
    service = ReservationService(Database(tmp_path / "x.db"))
    slot = service.create_slot("Workshop", 2)

    first = service.create_hold(
        slot, "alice",
        idempotency_key="req-1",
        hold_id="h1",
    )
    second = service.create_hold(
        slot, "alice",
        idempotency_key="req-1",
        hold_id="h2",
    )

    assert first.ok and second.ok
    assert second.duplicate is True
    assert second.hold_id == "h1"
    assert service.get_slot(slot)["available"] == 1
