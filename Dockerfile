# syntax=docker/dockerfile:1.7
# Multi-stage image for the SchemeSetu API.
# Works unchanged on Hugging Face Spaces (Docker SDK, port 7860, uid 1000) and with docker compose.

FROM python:3.12-slim AS builder
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /build
COPY pyproject.toml README.md ./
COPY schemesetu ./schemesetu
RUN pip wheel --wheel-dir /wheels .

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=7860 \
    SCHEMESETU_DATA_DIR=/app/data \
    DATABASE_URL=sqlite:////tmp/schemesetu.db
RUN useradd --create-home --uid 1000 user
WORKDIR /app
COPY --from=builder /wheels /wheels
RUN pip install /wheels/*.whl && rm -rf /wheels
COPY --chown=user:user data ./data
USER user
EXPOSE 7860
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"7860\")}/healthz', timeout=4)"
CMD ["sh", "-c", "uvicorn schemesetu.api.app:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
