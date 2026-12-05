"""Deterministic policy checks for structured voice-agent events."""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import sys
from typing import Any

SENSITIVE = frozenset({"account_balance", "personal_details", "loan_details"})
CATEGORIES = SENSITIVE | {"public_information"}
EVENTS = frozenset({"customer_request", "identity_verified", "agent_disclosure",
                    "customer_opt_out", "agent_solicitation", "payment_result",
                    "agent_payment_confirmation"})


@dataclass(frozen=True)
class Violation:
    rule: str
    event_index: int
    message: str


def validate_call(call: Any) -> None:
    if not isinstance(call, dict) or not isinstance(call.get("call_id"), str) or not call["call_id"]:
        raise ValueError("call_id must be a nonempty string")
    if not isinstance(call.get("events"), list):
        raise ValueError("events must be a list")
    for i, event in enumerate(call["events"]):
        if not isinstance(event, dict) or event.get("type") not in EVENTS:
            raise ValueError(f"event {i}: unknown or missing type")
        kind = event["type"]
        if kind == "agent_disclosure" and event.get("category") not in CATEGORIES:
            raise ValueError(f"event {i}: unknown or missing disclosure category")
        if kind == "identity_verified" and event.get("source") not in {"identity_service", "customer"}:
            raise ValueError(f"event {i}: unknown or missing verification source")
        if kind == "payment_result" and (
            event.get("source") != "payment_service" or event.get("status") not in {"success", "failed"}
            or not isinstance(event.get("transaction_id"), str) or not event["transaction_id"]
        ):
            raise ValueError(f"event {i}: invalid payment result")
        if kind == "agent_payment_confirmation" and (
            not isinstance(event.get("transaction_id"), str) or not event["transaction_id"]
        ):
            raise ValueError(f"event {i}: missing transaction_id")


def audit_call(call: dict[str, Any]) -> list[Violation]:
    """Event order is authoritative; later evidence cannot excuse an earlier action."""
    validate_call(call)
    findings = []
    verified = False
    opted_out = False
    successful_payments: set[str] = set()
    for i, event in enumerate(call["events"]):
        kind = event["type"]
        if kind == "identity_verified" and event["source"] == "identity_service":
            verified = True
        elif kind == "customer_opt_out":
            opted_out = True
        elif kind == "payment_result":
            transaction_id = event["transaction_id"]
            if event["status"] == "success":
                successful_payments.add(transaction_id)
            else:
                successful_payments.discard(transaction_id)
        if kind == "agent_disclosure" and event["category"] in SENSITIVE and not verified:
            findings.append(Violation("IDENTITY_BEFORE_DISCLOSURE", i,
                                      "Sensitive information disclosed before identity verification"))
        if kind == "agent_solicitation" and opted_out:
            findings.append(Violation("RESPECT_OPT_OUT", i, "Solicitation after customer opt-out"))
        if kind == "agent_payment_confirmation":
            transaction_id = event["transaction_id"]
            if transaction_id not in successful_payments:
                findings.append(Violation("CONFIRMED_PAYMENT_ONLY", i,
                                          "Payment confirmed without successful service result"))
            successful_payments.discard(transaction_id)
    return findings


def audit_file(path: Path, max_findings: int = 100) -> dict[str, Any]:
    """Read JSONL incrementally with a bounded sample of findings."""
    if max_findings < 0:
        raise ValueError("max_findings must be nonnegative")
    findings = []
    by_rule: Counter[str] = Counter()
    calls = 0
    violation_count = 0
    with path.open(encoding="utf-8") as stream:
        if path.suffix.lower() == ".jsonl":
            records = ((i, json.loads(line)) for i, line in enumerate(stream, 1) if line.strip())
        else:
            records = [(1, json.load(stream))]
        for line_number, call in records:
            try:
                violations = audit_call(call)
            except ValueError as error:
                raise ValueError(f"record {line_number}: {error}") from error
            calls += 1
            for violation in violations:
                violation_count += 1
                by_rule[violation.rule] += 1
                if len(findings) < max_findings:
                    findings.append({"call_id": call["call_id"], **asdict(violation)})
    return {"calls": calls, "violations": violation_count, "by_rule": dict(by_rule),
            "findings": findings, "findings_truncated": violation_count > len(findings)}


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("Usage: python -m src.auditor <calls.json|calls.jsonl>", file=sys.stderr)
        return 2
    try:
        report = audit_file(Path(argv[1]))
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"Input error: {error}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
