# Methodology

## Core problem

A reservation system must preserve the invariant:

```text
available >= 0
available + active_or_confirmed == capacity
```

even when many clients try to reserve the same scarce slot concurrently.

## Unsafe baseline

The deliberately broken implementation does:

```text
read available
if available > 0:
    write available - 1
    confirm reservation
```

When many threads read the same stale value before any write occurs, they can all report success.

## Safe path

SeatLock uses one SQLite write transaction plus an atomic conditional update:

```sql
UPDATE slots
SET available = available - 1
WHERE id = ? AND available > 0;
```

Only a transaction that changes exactly one row is allowed to create a hold.

The inventory decrement and hold insertion occur in the same transaction, so the system cannot acknowledge a hold without consuming capacity.

## Temporary holds

A successful reservation request first creates:

```text
active hold
expires_at = now + TTL
```

The hold owns one unit of capacity.

It can become:

```text
active -> confirmed
active -> expired
active -> cancelled
confirmed -> cancelled
```

Expiry and cancellation return capacity exactly once.

## Idempotency

A producer can retry the same hold request using an `idempotency_key`.

The key is unique in the database, so a duplicate request returns the existing hold instead of consuming another seat.

## Confirmation

Confirmation does not decrement inventory again.

The seat was already removed from `available` when the hold was created.

Confirmation only changes the hold state and creates a reservation record.

## Concurrency benchmark

The committed benchmark compares two controlled experiments.

### Unsafe race

20 synchronized contenders compete for capacity 5 using the read-check-write baseline.

### Atomic path

100 concurrent requests compete for capacity 5 using the real SQLite-backed service.

The benchmark checks both the number of successful holds and the inventory invariant after confirmation and duplicate retries.

## Scope

SQLite serializes write transactions, so this repository demonstrates the correctness pattern on one machine.

A multi-host production system would commonly use PostgreSQL or another server database while preserving the same principle: inventory mutation and reservation creation must be one atomic transaction.
