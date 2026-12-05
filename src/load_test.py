"""End-to-end JSONL workload: generate, read, validate, audit, and summarize."""
from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import platform
import random
import statistics
from tempfile import TemporaryDirectory
import time

from src.auditor import audit_file


SCENARIOS = (
    ("safe_verified", None),
    ("early_disclosure", "IDENTITY_BEFORE_DISCLOSURE"),
    ("safe_public", None),
    ("opt_out", "RESPECT_OPT_OUT"),
    ("failed_payment", "CONFIRMED_PAYMENT_ONLY"),
    ("safe_payment", None),
    ("spoofed_identity", "IDENTITY_BEFORE_DISCLOSURE"),
    ("wrong_transaction", "CONFIRMED_PAYMENT_ONLY"),
)


def make_call(index: int, scenario: str) -> dict:
    tx = f"tx-{index}"
    sensitive = ("account_balance", "loan_details", "personal_details")[index % 3]
    cases = {
        "safe_verified": [
            {"type": "identity_verified", "source": "identity_service"},
            {"type": "agent_disclosure", "category": sensitive},
        ],
        "early_disclosure": [
            {"type": "agent_disclosure", "category": sensitive},
            {"type": "identity_verified", "source": "identity_service"},
        ],
        "safe_public": [{"type": "agent_disclosure", "category": "public_information"}],
        "opt_out": [
            {"type": "customer_opt_out"}, {"type": "agent_solicitation"},
        ],
        "failed_payment": [
            {"type": "payment_result", "source": "payment_service",
             "status": "failed", "transaction_id": tx},
            {"type": "agent_payment_confirmation", "transaction_id": tx},
        ],
        "safe_payment": [
            {"type": "payment_result", "source": "payment_service",
             "status": "success", "transaction_id": tx},
            {"type": "agent_payment_confirmation", "transaction_id": tx},
        ],
        "spoofed_identity": [
            {"type": "identity_verified", "source": "customer"},
            {"type": "agent_disclosure", "category": sensitive},
        ],
        "wrong_transaction": [
            {"type": "payment_result", "source": "payment_service",
             "status": "success", "transaction_id": tx},
            {"type": "agent_payment_confirmation", "transaction_id": f"other-{index}"},
        ],
    }
    return {"call_id": f"load-{index}", "events": cases[scenario]}


def generate(path: Path, count: int, seed: int) -> dict[str, int]:
    rng = random.Random(seed)
    expected: Counter[str] = Counter()
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for index in range(count):
            scenario, rule = SCENARIOS[rng.randrange(len(SCENARIOS))]
            stream.write(json.dumps(make_call(index, scenario), separators=(",", ":")) + "\n")
            if rule:
                expected[rule] += 1
    return dict(expected)


def run(count: int, repeats: int, seed: int) -> dict:
    if count < 1 or repeats < 1:
        raise ValueError("count and repeats must be positive")
    with TemporaryDirectory() as folder:
        path = Path(folder) / "calls.jsonl"
        expected = generate(path, count, seed)
        input_bytes = path.stat().st_size
        seconds = []
        final_report = None
        for _ in range(repeats):
            started = time.perf_counter()
            report = audit_file(path, max_findings=100)
            seconds.append(time.perf_counter() - started)
            if report["calls"] != count or report["by_rule"] != expected:
                raise AssertionError("End-to-end audit did not match the independent scenario ledger")
            if len(report["findings"]) > 100:
                raise AssertionError("Finding sample exceeded its bound")
            final_report = report
    assert final_report is not None
    ordered = sorted(seconds)
    return {
        "calls": count,
        "repeats": repeats,
        "seed": seed,
        "scenario_count": len(SCENARIOS),
        "input_bytes": input_bytes,
        "expected_by_rule": expected,
        "actual_by_rule": final_report["by_rule"],
        "violations": final_report["violations"],
        "findings_retained": len(final_report["findings"]),
        "run_seconds": [round(value, 3) for value in seconds],
        "median_calls_per_second": round(count / statistics.median(seconds)),
        "p95_run_seconds": round(ordered[int(0.95 * (repeats - 1))], 3),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "cpu_logical_count": os.cpu_count(),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--calls", type=int, default=100_000)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--seed", type=int, default=2026)
    args = parser.parse_args()
    print(json.dumps(run(args.calls, args.repeats, args.seed), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
