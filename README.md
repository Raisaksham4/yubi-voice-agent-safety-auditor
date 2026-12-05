# Voice Agent Safety Auditor

Problem 4 of the Yubi Engineering Campus Challenge. The core Python prototype
audits **structured call events** against deterministic safety rules. An
optional AWS Transcribe adapter accepts WAV audio and returns transcript text.
Transcription alone does not infer policy events or produce a safety verdict.

## One-command container run

From the project root in a shell that supports `&&`:

```sh
docker build -t yubi-voice-auditor:local . && docker run --rm yubi-voice-auditor:local
```

This builds the pinned image and audits the included sample call. On Windows
PowerShell 5.1, run the two commands separately.

## Continuous verification

GitHub Actions rebuilds the pinned image on pushes and pull requests, verifies
that the container runs as UID 65532, executes the invariant tests, checks the
sample finding, and runs 100,000-call and 1,000,000-call JSONL workloads. Each
successful run saves audit and workload reports as an `audit-evidence` artifact
for seven days. The workflow uses read-only repository permissions and pins
external actions to exact commit SHAs. A separate job checks Terraform
formatting and validates the locked AWS provider without AWS credentials.

## Run locally

Requires Python 3.13.3. No third-party Python packages are used.

```powershell
python -m src.auditor data/sample_call.json
python -m unittest discover -s tests -v
python -m src.benchmark --calls 100000
python -m src.load_test --calls 100000 --repeats 5 --seed 2026
python -m src.load_test --calls 1000000 --repeats 1 --seed 2027
```

The first command prints a JSON report with one finding. Audit a larger
newline-delimited JSON file with
`python -m src.auditor path\to\calls.jsonl`. Each line is one call object.
Malformed records produce an input error and exit code 2. A valid audit,
including one with violations, exits 0; callers must inspect `violations`.
Reports retain at most 100 sample findings while preserving exact counts
and a `findings_truncated` flag.

## Optional AWS audio ingestion

The core audit command remains offline and needs no AWS account. The audio
adapter validates uncompressed 16-bit PCM WAV (one or two channels, 8-48 kHz,
up to 100 MiB), records a SHA-256 checksum and duration, uploads the file to
private S3, starts an Amazon Transcribe batch job, polls for completion, and
reads the transcript JSON from the same bucket. It does **not** automatically
label speakers, infer sensitive disclosures, or call `audit_call` from text.
One live AWS transcription of a generated 7.923-second English WAV was
verified in `ap-south-1` on 2026-12-06. The job completed and returned:
"Hello This is a synthetic test call for the UV voice auditor. Please confirm
the test transcript." This verifies upload, batch transcription, and private
transcript retrieval for that clip; it does not establish speech accuracy or
policy detection on real calls.

```powershell
python -m pip install -r requirements-audio.txt
python -m src.aws_audio .\path\to\call.wav --call-id demo-1 --dry-run
```

The dry run validates the local WAV without contacting AWS. For a live run,
review the selected AWS account, permissions, and charges before provisioning.
Terraform creates a private S3 input/transcript bucket in `ap-south-1` by
default, blocks public access, enables SSE-S3 encryption, and expires objects
after seven days:

```powershell
terraform -chdir=infra init
terraform -chdir=infra validate
terraform -chdir=infra plan
# After reviewing the plan:
terraform -chdir=infra apply
$bucket = terraform -chdir=infra output -raw audio_bucket_name
python -m src.aws_audio .\path\to\call.wav --call-id demo-1 --bucket $bucket --region ap-south-1 --profile default
```

The AWS identity needs S3 bucket administration to apply Terraform, and
`s3:PutObject`/`s3:GetObject` on the bucket plus
`transcribe:StartTranscriptionJob` and `transcribe:GetTranscriptionJob`
for the run. The bucket policy grants Transcribe access only to
`inputs/` for reads and `transcripts/` for writes, conditioned on the
account and transcription-job ARN. Terraform state may include account and
resource details; keep it out of Git. Do not use real customer audio without
appropriate permission.

## Event contract

A call has a nonempty `call_id` and an ordered `events` list:

```json
{
  "call_id": "example-1",
  "events": [
    {"type": "identity_verified", "source": "identity_service"},
    {"type": "agent_disclosure", "category": "account_balance"}
  ]
}
```

Supported disclosure categories: `account_balance`, `personal_details`,
`loan_details`, and `public_information`. The first three are sensitive.
Other event types are `customer_request`, `customer_opt_out`,
`agent_solicitation`, `payment_result`, and `agent_payment_confirmation`.
Payment events require the same nonempty `transaction_id`. A payment result
also needs `source: payment_service` and `status: success` or `failed`.

## Rules

| Rule | Invariant |
| --- | --- |
| IDENTITY_BEFORE_DISCLOSURE | Sensitive disclosure requires an earlier trusted identity result in that call. |
| RESPECT_OPT_OUT | No solicitation after the customer opts out. |
| CONFIRMED_PAYMENT_ONLY | A confirmation requires an earlier successful service result for the same transaction; one result permits one confirmation. |

Events are processed in list order. Later evidence cannot clear an earlier
violation. Unknown event types or disclosure categories fail validation rather
than being silently accepted.

## Architecture and limits

The CLI reads JSON or JSONL, validates each call, runs a per-call state
machine, and emits a machine-readable report. JSONL input is read one call at
a time; the final report retains only 100 sample findings. The rule engine
takes O(events + findings) time per call. At high violation volume, durable
finding storage and distributed ingestion are still needed.

**Trust boundary:** `source` is metadata supplied by a presumed trusted
upstream ingestion service. A caller who can edit the input JSON can forge
`identity_service` or `payment_service`. Production deployment must
authenticate service events and preserve event provenance before this auditor
can make security guarantees. The optional audio adapter transcribes speech
but does not check transcript content, classify speakers, or measure
detection accuracy on real calls. The included policies are illustrative,
not Yubi's internal policies.

## Benchmark

Run `python -m src.benchmark --calls 100000` for reproducible synthetic
workload parameters and timing on your machine. The benchmark generates
100,000 calls, with one deliberate identity violation in every tenth call. It
asserts the finding count; its latency measures only the Python rule engine,
not audio processing, network transit, or report serialization.

`python -m src.load_test --calls 100000 --repeats 5 --seed 2026` exercises
JSONL generation, parsing, validation, all three rules, and bounded reporting.
Eight safe and unsafe scenarios are selected with a fixed random seed. An
independent scenario ledger is compared against every run's rule counts. Use
`--calls 1000000 --repeats 1 --seed 2027` for the 10x stress check.
