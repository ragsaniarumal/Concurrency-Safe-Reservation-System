import threading
from concurrent.futures import ThreadPoolExecutor
from seatlock.unsafe import UnsafeInventory

def test_deliberately_unsafe_read_check_write_can_oversell():
    contenders = 12
    inventory = UnsafeInventory(
        capacity=3,
        barrier=threading.Barrier(contenders),
    )
    with ThreadPoolExecutor(max_workers=contenders) as pool:
        results = list(pool.map(lambda _: inventory.reserve(), range(contenders)))

    assert sum(results) == contenders
    assert inventory.confirmed > inventory.capacity
    assert inventory.oversold_by == contenders - inventory.capacity
