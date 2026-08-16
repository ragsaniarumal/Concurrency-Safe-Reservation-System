# SeatLock - Concurrency-Safe Reservation System

**Concurrency-safe reservation holds for scarce capacity**

SeatLock asks:

> **What happens when 100 users try to reserve the last 5 seats at the same time?**

The project focuses on the database correctness problem behind reservation systems rather than building a large booking frontend.

## The race condition

A naive implementation looks harmless:

```text
available = SELECT available

if available > 0:
    UPDATE available = available - 1
    create reservation
```

But two requests can both read the same old value.

SeatLock includes a deliberately broken implementation so the race is visible.

## Safe reservation path

The real service uses an atomic conditional update inside one write transaction:

```sql
UPDATE slots
SET available = available - 1
WHERE id = ? AND available > 0;
```

Only if exactly one row changes does the transaction insert the hold.

```text
BEGIN
   ↓
atomic inventory decrement
   ↓
insert hold
   ↓
COMMIT
```

The invariant is:

```text
available >= 0

available
+ active holds
+ confirmed reservations represented by confirmed holds
=
capacity
```

## Reservation lifecycle

```text
AVAILABLE CAPACITY
       ↓
   ACTIVE HOLD
    /       \
confirm     timeout
  ↓           ↓
CONFIRMED   EXPIRED
  ↓
cancel
  ↓
capacity returned
```

A hold expires after a configurable TTL.

## Idempotency

Clients may retry after a timeout.

```text
request #1
idempotency_key = abc
        ↓
hold H1 created

request #2
same key
        ↓
return H1
```

No second seat is consumed.

## Controlled concurrency result

I ran the included benchmark.

### Deliberately unsafe implementation

```text
Capacity:             5
Synchronized users:  20
Reported successes:  20
Oversold by:          15
Invariant preserved: no
```

All 20 callers observed stale capacity before writing.

### Atomic transactional implementation

```text
Capacity:               5
Concurrent contenders: 100
Successful holds:       5
Sold-out responses:    95
Confirmed reservations: 5

Final available:        0
Occupied:               5
Invariant preserved:   yes
```

A duplicate retry of one successful request was also detected and returned the original hold without consuming another seat.

### Expiry test

```text
Capacity:        2
Active holds:    2
Available:       0

after TTL expiry:

Expired holds:   2
Available:       2
Invariant:       valid
```

The exact run is stored in:

```text
experiments/concurrency_summary.json
```

This is a **correctness-under-contention benchmark**, not a throughput benchmark.

## API

Start:

```bash
python scripts/run_api.py \
  --db data/seatlock.db \
  --port 8080
```

Create a slot:

```bash
curl -X POST http://127.0.0.1:8080/slots \
  -H "content-type: application/json" \
  -d '{"name":"Systems Workshop","capacity":5}'
```

Create a temporary hold:

```bash
curl -X POST http://127.0.0.1:8080/holds \
  -H "content-type: application/json" \
  -d '{
    "slot_id":1,
    "user_id":"student-17",
    "idempotency_key":"workshop-student-17"
  }'
```

Confirm:

```bash
curl -X POST \
  http://127.0.0.1:8080/holds/<hold-id>/confirm
```

Cancel:

```bash
curl -X POST \
  http://127.0.0.1:8080/holds/<hold-id>/cancel
```

Expire stale holds:

```bash
curl -X POST \
  http://127.0.0.1:8080/maintenance/expire-holds
```

## Repository layout

```text
.
├── configs/
├── docs/
├── experiments/
│   └── concurrency_summary.json
├── scripts/
│   ├── run_api.py
│   └── run_concurrency_benchmark.py
├── src/seatlock/
│   ├── api.py
│   ├── db.py
│   ├── models.py
│   ├── service.py
│   └── unsafe.py
└── tests/
```

## Installation

```bash
python -m pip install -e ".[dev]"
pytest -q
```

## Why this is useful in an interview

The project gives concrete answers to:

- Why can read-check-write oversell inventory?
- Why does the hold consume capacity before confirmation?
- Why should confirmation not decrement inventory again?
- What happens when a hold expires?
- How do duplicate client retries avoid consuming another seat?
- Which invariant proves the reservation state is internally consistent?

## Limitations

- single-node SQLite implementation;
- one capacity unit per hold;
- no payments or authentication;
- correctness benchmark rather than load/latency benchmark.

See [`docs/limitations.md`](docs/limitations.md).
