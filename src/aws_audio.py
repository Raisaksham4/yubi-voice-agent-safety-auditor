"""Optional WAV ingestion and AWS Transcribe batch adapter.

This produces a transcript, not policy events or a safety verdict.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import time
from typing import Any, Callable
import uuid
import wave


def inspect_wav(path: Path) -> dict[str, Any]:
    if path.suffix.lower() != ".wav" or not path.is_file():
        raise ValueError("input must be an existing .wav file")
    size = path.stat().st_size
    if size == 0 or size > 100 * 1024 * 1024:
        raise ValueError("WAV size must be between 1 byte and 100 MiB")
    try:
        with wave.open(str(path), "rb") as source:
            channels = source.getnchannels()
            sample_width = source.getsampwidth()
            sample_rate = source.getframerate()
            frames = source.getnframes()
            compression = source.getcomptype()
    except (wave.Error, EOFError) as error:
        raise ValueError("invalid WAV file") from error
    if compression != "NONE" or sample_width != 2 or channels not in (1, 2):
        raise ValueError("WAV must be uncompressed 16-bit PCM with one or two channels")
    if not 8000 <= sample_rate <= 48000 or frames == 0:
        raise ValueError("WAV must have audio frames at 8-48 kHz")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return {
        "sha256": digest.hexdigest(),
        "size_bytes": size,
        "duration_seconds": round(frames / sample_rate, 3),
        "sample_rate_hz": sample_rate,
        "channels": channels,
    }


def transcribe_wav(
    path: Path,
    call_id: str,
    bucket: str,
    s3_client: Any,
    transcribe_client: Any,
    *,
    language_code: str = "en-US",
    poll_seconds: float = 5,
    timeout_seconds: float = 600,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    metadata = inspect_wav(path)
    if not call_id or not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", call_id):
        raise ValueError("call_id must contain 1-80 letters, digits, dots, underscores, or hyphens")
    if not bucket or not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket):
        raise ValueError("invalid S3 bucket name")
    if timeout_seconds <= 0 or poll_seconds <= 0:
        raise ValueError("poll and timeout must be positive")
    job_name = f"yubi-{call_id[:50]}-{uuid.uuid4().hex[:12]}"
    key = f"inputs/{job_name}.wav"
    output_key = f"transcripts/{job_name}.json"
    s3_client.upload_file(str(path), bucket, key, ExtraArgs={
        "ContentType": "audio/wav", "ServerSideEncryption": "AES256"
    })
    transcribe_client.start_transcription_job(
        TranscriptionJobName=job_name,
        LanguageCode=language_code,
        MediaFormat="wav",
        Media={"MediaFileUri": f"s3://{bucket}/{key}"},
        OutputBucketName=bucket,
        OutputKey=output_key,
    )
    deadline = time.monotonic() + timeout_seconds
    while True:
        job = transcribe_client.get_transcription_job(
            TranscriptionJobName=job_name
        )["TranscriptionJob"]
        status = job["TranscriptionJobStatus"]
        if status == "COMPLETED":
            response = s3_client.get_object(Bucket=bucket, Key=output_key)
            result = json.load(response["Body"])
            transcripts = result.get("results", {}).get("transcripts", [])
            if not transcripts or not isinstance(transcripts[0].get("transcript"), str):
                raise ValueError("Transcribe returned no transcript text")
            return {
                "call_id": call_id,
                "audio": metadata,
                "s3_input": f"s3://{bucket}/{key}",
                "s3_transcript": f"s3://{bucket}/{output_key}",
                "transcription_job": job_name,
                "language_code": language_code,
                "transcript": transcripts[0]["transcript"],
                "policy_evaluated": False,
            }
        if status == "FAILED":
            raise RuntimeError(f"Transcribe job failed: {job.get('FailureReason', 'unknown reason')}")
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Transcribe job {job_name} did not finish within {timeout_seconds}s")
        sleep(poll_seconds)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate WAV and optionally transcribe with AWS")
    parser.add_argument("wav", type=Path)
    parser.add_argument("--call-id", required=True)
    parser.add_argument("--bucket", help="Terraform output bucket name")
    parser.add_argument("--region", default="ap-south-1")
    parser.add_argument("--profile", default="default")
    parser.add_argument("--language-code", default="en-US")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.dry_run:
            result = {
                "call_id": args.call_id,
                "audio": inspect_wav(args.wav),
                "provider": "aws_transcribe",
                "policy_evaluated": False,
                "upload_started": False,
            }
        else:
            if not args.bucket:
                parser.error("--bucket is required for a live transcription")
            try:
                import boto3
                from botocore.exceptions import BotoCoreError, ClientError
            except ImportError as error:
                raise RuntimeError("Install requirements-audio.txt to use AWS Transcribe") from error
            session = boto3.Session(profile_name=args.profile, region_name=args.region)
            try:
                result = transcribe_wav(
                    args.wav, args.call_id, args.bucket,
                    session.client("s3"), session.client("transcribe"),
                    language_code=args.language_code,
                )
            except (BotoCoreError, ClientError) as error:
                raise RuntimeError(f"AWS request failed: {error}") from error
    except (OSError, ValueError, RuntimeError, TimeoutError) as error:
        print(f"Audio ingestion error: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
