# Problem 4 – AI Voice Agent Safety & Invariant Verification

Candidate Name: Saksham Rai
Institution & Roll Identifier: VIT Bhopal University | 23BSA10055
GitHub Repository Link: https://github.com/Raisaksham4/yubi-voice-agent-safety-auditor
Target Commit Hash: 812222c78abb2862dbe1c2ea22feb4343a1bd6bb

## 1. Problem Definition

Continuously audit structured voice-agent call events for policy breaches.
The prototype checks event order and service evidence; it does not process
audio or infer intent from raw transcripts.

## 2. Solution Approach with Use Case

An upstream service supplies ordered events for each call. The auditor
validates the record, applies three policy invariants, and returns a JSON
report with call ID, rule, event index, and summary counts. For example, an
account-balance disclosure before identity verification is flagged even if
verification arrives later. Deterministic rules are auditable and easy to
test, while their coverage is limited to modeled event categories.

## 3. User Interface Design

The command-line interface accepts one JSON call or a JSONL collection and
prints a machine-readable JSON report. Invalid input exits with code 2.

## 4. System Architecture & Technical Approach

A per-call state machine tracks identity verification, customer opt-out, and
successful payment transaction IDs. Event validation rejects unknown
categories. JSONL is read incrementally. Runtime is O(E + F) per call for E
events and F findings; the complete report retains O(F) findings.

## 5. Invariants, Concurrency & Edge Conditions

Sensitive disclosure requires earlier identity-service verification.
Solicitation cannot occur after opt-out. A payment confirmation must match an
earlier successful payment-service result and consumes that result. Tests
cover late verification, customer claims, public information, unknown
categories, failed payments, transaction mismatch, repeated confirmation,
and malformed records. Calls have isolated state and are processed
sequentially; no parallel execution claim is made. GitHub Actions rebuilds
the pinned Docker image, verifies non-root execution, runs tests and a
benchmark, and retains JSON evidence from each run.

## 6. Empirical Benchmarks & Performance Metrics

On Windows 11 with Python 3.13.3, one synthetic run processed 100,000 calls
in 0.511 seconds (195,677 calls/s). Per-call rule-engine latency was 3.2 μs
median and 5.1 μs p95. Each call had two or three structured events;
exactly 10,000 deliberately unsafe calls produced 10,000 findings. These
figures exclude audio processing, I/O, network, and report serialization.
Re-run the included benchmark on the evaluation host before citing its
measurements there.

## 7. Trade-Off Analysis & Scalability Limits

The standard library avoids dependency drift and keeps setup simple. The
rule engine requires trusted structured events, so a production pipeline
needs authenticated ingestion and speech-to-event extraction. At 10× scale,
finding retention and JSON output would become bottlenecks; stream findings
to durable storage, partition by call ID, and keep aggregate counters
separate.

## 8. AI Assistance Audit Log

OpenAI Codex assisted with code and test design. Its initial checker treated
every `agent_disclosure` as sensitive, producing false positives for public
information. A targeted failing test exposed the error. The fix added an
explicit sensitive-category allowlist and fail-closed validation for unknown
categories. Codex also initially accepted any `identity_verified` event; a
customer-source adversarial test exposed that trust flaw. The checker now
requires `source: identity_service`. That field remains forgeable in raw
JSON, so authenticated upstream provenance is required in production.
