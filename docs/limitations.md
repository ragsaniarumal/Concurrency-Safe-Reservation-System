# Limitations

- SQLite is used for a laptop-runnable implementation, not horizontal scaling.
- The benchmark measures correctness under contention, not production throughput.
- Each hold consumes exactly one unit; adjacent-seat selection and seat maps are outside scope.
- Authentication, payment processing and user accounts are intentionally omitted.
- The unsafe race benchmark is deliberately synchronized to expose the stale-read bug deterministically.
- A production expiry worker would run continuously and use stronger observability and failure handling.
