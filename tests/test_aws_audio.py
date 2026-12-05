from pathlib import Path
from tempfile import TemporaryDirectory
import io
import json
from contextlib import redirect_stdout
import unittest
import wave

from src.aws_audio import inspect_wav, main, transcribe_wav


def make_wav(path: Path) -> None:
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(16000)
        output.writeframes(b"\x00\x00" * 1600)


class FakeS3:
    def __init__(self):
        self.upload = None

    def upload_file(self, path, bucket, key, ExtraArgs):
        self.upload = (path, bucket, key, ExtraArgs)

    def get_object(self, Bucket, Key):
        self.output = (Bucket, Key)
        body = {"results": {"transcripts": [{"transcript": "Hello from the agent."}]}}
        return {"Body": io.BytesIO(json.dumps(body).encode("utf-8"))}


class FakeTranscribe:
    def __init__(self, statuses):
        self.statuses = iter(statuses)
        self.start = None

    def start_transcription_job(self, **kwargs):
        self.start = kwargs

    def get_transcription_job(self, **kwargs):
        status = next(self.statuses)
        job = {"TranscriptionJobStatus": status}
        if status == "COMPLETED":
            job["Transcript"] = {"TranscriptFileUri": "https://example.com/result.json"}
        if status == "FAILED":
            job["FailureReason"] = "bad audio"
        return {"TranscriptionJob": job}


class AudioTests(unittest.TestCase):
    def test_valid_wav_metadata(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "sample.wav"
            make_wav(path)
            metadata = inspect_wav(path)
        self.assertEqual(metadata["duration_seconds"], 0.1)
        self.assertEqual(metadata["sample_rate_hz"], 16000)
        self.assertEqual(len(metadata["sha256"]), 64)

    def test_invalid_wav_rejected(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "sample.wav"
            path.write_bytes(b"not audio")
            with self.assertRaises(ValueError):
                inspect_wav(path)

    def test_dry_run_uses_no_aws_client(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "sample.wav"
            make_wav(path)
            output = io.StringIO()
            with redirect_stdout(output):
                code = main([str(path), "--call-id", "dry-1", "--dry-run"])
        self.assertEqual(code, 0)
        result = json.loads(output.getvalue())
        self.assertFalse(result["upload_started"])
        self.assertFalse(result["policy_evaluated"])

    def test_upload_and_transcription(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "sample.wav"
            make_wav(path)
            s3 = FakeS3()
            transcribe = FakeTranscribe(["IN_PROGRESS", "COMPLETED"])
            result = transcribe_wav(path, "call-1", "example-audio-bucket",
                                    s3, transcribe, sleep=lambda _: None)
        self.assertEqual(result["transcript"], "Hello from the agent.")
        self.assertFalse(result["policy_evaluated"])
        self.assertEqual(s3.upload[1], "example-audio-bucket")
        self.assertEqual(s3.upload[3]["ServerSideEncryption"], "AES256")
        self.assertEqual(transcribe.start["MediaFormat"], "wav")
        self.assertEqual(transcribe.start["LanguageCode"], "en-US")
        self.assertEqual(transcribe.start["OutputBucketName"], "example-audio-bucket")
        self.assertEqual(s3.output[1], transcribe.start["OutputKey"])

    def test_failed_job_is_reported(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "sample.wav"
            make_wav(path)
            with self.assertRaisesRegex(RuntimeError, "bad audio"):
                transcribe_wav(path, "call-2", "example-audio-bucket",
                               FakeS3(), FakeTranscribe(["FAILED"]))


if __name__ == "__main__":
    unittest.main()
