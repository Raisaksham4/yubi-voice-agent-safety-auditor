# Problem 4 – AI Voice Agent Safety & Invariant Verification

- **Candidate Name:** Saksham Rai
- **Institution & Roll Identifier:** VIT Bhopal University | 23BSA10055
- **GitHub Repository Link:** https://github.com/Raisaksham4/yubi-voice-agent-safety-auditor
- **Target Implementation Commit Hash:** `c1f4aefc4d8ffc4130ab16ec40175f4a75b26db5`

## 1. Problem Definition

Continuously audit structured voice-agent call events for policy breaches.
An optional AWS adapter ingests WAV audio and obtains a transcript, but
transcript-to-policy-event extraction remains outside the verified engine.

## 2. Solution Approach with Use Case

An upstream service supplies ordered events for each call. The operator
provides a JSON or JSONL file; the auditor validates each record, applies
three policy invariants, then returns counts and sample findings with call ID,
rule, and event index. For example, balance disclosure before verification is
flagged even if verification arrives later. Deterministic rules are auditable
and fast, but cover only modeled event categories. A separate command can
upload WAV audio to S3 and request AWS batch transcription.

## 3. User Interface Design

The CLI accepts JSON/JSONL calls and prints a machine-readable report. An
optional `--dry-run` command validates WAV before any cloud request. Invalid
input exits with code 2.

## 4. System Architecture & Technical Approach

A per-call state machine tracks identity verification, opt-out, and successful
payment transaction IDs. Sets provide constant-time category and transaction
lookups; a counter aggregates findings by rule. Unknown categories fail
validation. JSONL is read incrementally. Runtime is O(E + F) per call for E
events and F findings; the report retains at most 100 sample findings.
Terraform defines a private, encrypted S3 bucket with seven-day expiration;
Boto3 handles upload, batch job polling, and transcript retrieval.

## 5. Invariants, Concurrency & Edge Conditions

Sensitive disclosure requires earlier identity-service verification.
Solicitation cannot occur after opt-out. A payment confirmation must match an
earlier successful payment-service result and consumes that result. Tests
cover late verification, customer claims, public information, unknown
categories, failed payments, transaction mismatch, repeated confirmation,
and malformed records. Calls have isolated state and are processed
sequentially. Twenty tests, including mocked AWS success/failure, and eight
varied workload scenarios include
adversarial ordering and forged source labels. CI rebuilds the pinned
non-root Docker image, runs the tests and 100,000/1,000,000-call JSONL audits,
and retains JSON evidence.

## 6. Empirical Benchmarks & Performance Metrics

On Windows 11, Intel i5-1335U (12 logical CPUs), 15.7 GiB RAM, Python 3.13.3, a 15.46 MB
JSONL file of 100,000 calls selected from eight scenarios (seed 2026) was
audited five times. Median throughput was 92,847 calls/s; p95 run time was
1.115 s. All runs matched the independent ledger: 62,674 violations by
rule. A 10x run of 1,000,000 calls (156.34 MB, seed 2027) took 10.325 s and
matched 625,558 expected violations, retaining only 100 sample findings.
These measurements include file reading, JSON parsing, validation, and
aggregation, but exclude audio transcription, network transit, and file
generation. Runner hardware and cold image pull times can differ. A separate
live AWS Transcribe test on 2026-12-06 uploaded a generated 7.923-second WAV
to a Terraform-provisioned private S3 bucket in `ap-south-1`; the job completed
and its transcript was retrieved. One clip does not establish speech accuracy
or the end-to-end throughput of audio calls.

## 7. Trade-Off Analysis & Scalability Limits

The standard library avoids dependency drift. Bounded finding samples keep
report memory stable at 10x call volume, but the 156 MB input and sequential
JSON parsing remain bottlenecks. Production would partition calls across
workers and stream full findings to durable storage. Trusted structured
events remain a prerequisite. The Transcribe path still needs speaker
attribution, transcript-to-event extraction, and real-call validation.

## 8. AI Assistance Audit Log

I used ChatGPT, including its Codex coding assistant, for implementation,
tests, and documentation assistance. I reviewed its output and verified the solution
with local tests, Docker runs, and GitHub Actions. Two flaws were found:

- The initial checker treated every `agent_disclosure` as sensitive. A
  failing public-information test exposed the false positive. The fix
  introduced explicit sensitive categories and rejects unknown categories.
- The initial checker accepted any `identity_verified` event. A
  customer-source adversarial test exposed the trust flaw. The fix requires
  `source: identity_service`. This field remains forgeable in raw JSON;
  production ingestion must authenticate event provenance.
