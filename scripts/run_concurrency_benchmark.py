#!/usr/bin/env python
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import threading
import time

from seatlock.db import Database
from seatlock.service import ReservationService
from seatlock.unsafe import UnsafeInventory


class FakeClock:
    def __init__(self, value=10_000.0):
        self.value = float(value)
    def __call__(self):
        return self.value
    def advance(self, seconds):
        self.value += float(seconds)


def run_unsafe(capacity=5, contenders=20):
    barrier = threading.Barrier(contenders)
    inventory = UnsafeInventory(
        capacity,
        barrier=barrier,
    )

    with ThreadPoolExecutor(max_workers=contenders) as pool:
        results = list(
            pool.map(
                lambda _: inventory.reserve(),
                range(contenders),
            )
        )

    return {
        "capacity": capacity,
        "contenders": contenders,
        "reported_successes": int(sum(results)),
        "final_available_value": inventory.available,
        "oversold_by": inventory.oversold_by,
        "invariant_preserved": (
            inventory.confirmed <= capacity
            and inventory.available >= 0
        ),
    }


def run_safe(capacity=5, contenders=100):
    with tempfile.TemporaryDirectory() as tmp:
        db = Database(Path(tmp) / "seatlock.db")
        service = ReservationService(db)
        slot_id = service.create_slot(
            "Concurrency benchmark",
            capacity,
        )

        def attempt(i):
            return service.create_hold(
                slot_id,
                f"user-{i:03d}",
                idempotency_key=f"request-{i:03d}",
                hold_id=f"hold-{i:03d}",
            )

        with ThreadPoolExecutor(max_workers=32) as pool:
            results = list(pool.map(attempt, range(contenders)))

        successful_pairs = [
            (i, result)
            for i, result in enumerate(results)
            if result.ok
        ]
        successes = [r for _, r in successful_pairs]
        failures = [r for r in results if not r.ok]

        # Confirm all successful holds.
        confirmations = [
            service.confirm_hold(r.hold_id)
            for r in successes
        ]

        invariant = service.inventory_invariant(slot_id)

        # Retry one request that is known to have succeeded.
        duplicate_index, original = successful_pairs[0]
        duplicate = service.create_hold(
            slot_id,
            f"user-{duplicate_index:03d}",
            idempotency_key=f"request-{duplicate_index:03d}",
            hold_id="must-not-exist",
        )

        invariant_after_duplicate = service.inventory_invariant(slot_id)

        return {
            "capacity": capacity,
            "contenders": contenders,
            "successful_holds": len(successes),
            "sold_out_responses": len(
                [x for x in failures if x.reason == "sold_out"]
            ),
            "confirmed_reservations": len(
                [x for x in confirmations if x.ok]
            ),
            "duplicate_request_detected": bool(duplicate.duplicate),
            "duplicate_hold_id_matches_original": (
                duplicate.hold_id == original.hold_id
            ),
            "invariant": invariant,
            "invariant_after_duplicate": invariant_after_duplicate,
        }


def run_expiry():
    clock = FakeClock()
    with tempfile.TemporaryDirectory() as tmp:
        db = Database(Path(tmp) / "expiry.db")
        service = ReservationService(
            db,
            hold_ttl_seconds=10,
            clock=clock,
        )
        slot_id = service.create_slot("Expiry demo", 2)

        first = service.create_hold(
            slot_id,
            "alice",
            hold_id="h1",
        )
        second = service.create_hold(
            slot_id,
            "bob",
            hold_id="h2",
        )

        before = service.inventory_invariant(slot_id)
        clock.advance(11)
        expired = service.expire_holds()
        after = service.inventory_invariant(slot_id)

        return {
            "holds_created": int(first.ok) + int(second.ok),
            "before_expiry": before,
            "expired_holds": expired,
            "after_expiry": after,
        }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", required=True)
    args = p.parse_args()

    started = time.perf_counter()
    unsafe = run_unsafe()
    safe = run_safe()
    expiry = run_expiry()
    elapsed = time.perf_counter() - started

    summary = {
        "benchmark_type": "controlled concurrency correctness benchmark",
        "unsafe_read_check_write": unsafe,
        "atomic_transactional_path": safe,
        "hold_expiry": expiry,
        "elapsed_seconds": round(elapsed, 4),
        "scope_note": (
            "The unsafe path deliberately synchronizes stale reads to expose a race. "
            "The safe path uses a real SQLite file with concurrent threads and an atomic "
            "conditional inventory update inside a write transaction. This is a correctness "
            "benchmark, not a production throughput benchmark."
        ),
    }

    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(summary, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
