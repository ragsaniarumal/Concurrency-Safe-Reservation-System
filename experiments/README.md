# Experiments

Run:

```bash
python scripts/run_concurrency_benchmark.py \
  --output experiments/concurrency_summary.json
```

The committed result is a correctness benchmark, not a throughput claim.

It compares:

```text
unsafe read-check-write
vs
atomic transactional reservation
```

and separately verifies hold expiry returns inventory.
