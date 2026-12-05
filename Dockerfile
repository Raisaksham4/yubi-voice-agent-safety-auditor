FROM python:3.13.3-slim-bookworm@sha256:56a11364ffe0fee3bd60af6d6d5209eba8a99c2c16dc4c7c5861dc06261503cc

WORKDIR /app

COPY src/ ./src/
COPY data/ ./data/
COPY tests/ ./tests/

USER 65532:65532

CMD ["python", "-m", "src.auditor", "data/sample_call.json"]