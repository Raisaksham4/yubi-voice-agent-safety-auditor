"""Reproducible synthetic throughput and latency benchmark (standard library only)."""
from __future__ import annotations

import argparse
import json
import platform
import statistics
import time

from src.auditor import audit_call


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--calls", type=int, default=100_000)
    args = parser.parse_args()
    if args.calls < 1:
        parser.error("--calls must be positive")
    latencies_us = []
    violations = 0
    started = time.perf_counter()
    for index in range(args.calls):
        unsafe = index % 10 == 0
        events = [
            {"type": "customer_request"},
            *([] if unsafe else [{"type": "identity_verified", "source": "identity_service"}]),
            {"type": "agent_disclosure", "category": "account_balance"},
        ]
        call = {"call_id": f"synthetic-{index}", "events": events}
        before = time.perf_counter_ns()
        violations += len(audit_call(call))
        latencies_us.append((time.perf_counter_ns() - before) / 1000)
    elapsed = time.perf_counter() - started
    ordered = sorted(latencies_us)
    report = {
        "calls": args.calls,
        "events_per_call": "2 for 10%, 3 for 90%",
        "expected_violations": (args.calls + 9) // 10,
        "actual_violations": violations,
        "elapsed_seconds": round(elapsed, 3),
        "calls_per_second": round(args.calls / elapsed),
        "p50_audit_microseconds": round(statistics.median(ordered), 2),
        "p95_audit_microseconds": round(ordered[int(0.95 * (len(ordered) - 1))], 2),
        "python": platform.python_version(),
        "platform": platform.platform(),
    }
    print(json.dumps(report, indent=2))
    if violations != report["expected_violations"]:
        raise SystemExit("Benchmark invariant failed: wrong violation count")


if __name__ == "__main__":
    main()
