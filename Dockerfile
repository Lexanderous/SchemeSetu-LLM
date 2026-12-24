# syntax=docker/dockerfile:1.7
# Multi-stage image: web interface (Node), Python wheels, then a slim runtime with text recognition.
# Works unchanged on Hugging Face Spaces (Docker SDK, port 7860, uid 1000) and with docker compose.

FROM node:22-slim AS web
WORKDIR /src/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web ./
RUN npm run build

FROM python:3.12-slim AS builder
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /build
COPY pyproject.toml README.md ./
COPY schemesetu ./schemesetu
COPY --from=web /src/schemesetu/api/static ./schemesetu/api/static
RUN pip wheel --wheel-dir /wheels ".[models]"

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=7860 \
    SCHEMESETU_DATA_DIR=/app/data \
    SCHEMESETU_STORAGE_DIR=/data/storage \
    SCHEMESETU_MODEL_DIR=/data/models \
    DATABASE_URL=sqlite:////data/schemesetu.db
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-hin tesseract-ocr-ben tesseract-ocr-tam tesseract-ocr-tel \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --create-home --uid 1000 user \
 && mkdir -p /data && chown user:user /data
WORKDIR /app
COPY --from=builder /wheels /wheels
RUN pip install /wheels/*.whl && rm -rf /wheels
COPY --chown=user:user data ./data
COPY --chown=user:user reports/*.json ./reports/
USER user
VOLUME /data
EXPOSE 7860
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"7860\")}/healthz', timeout=4)"
# Behind a reverse proxy set FORWARDED_ALLOW_IPS to its address, so rate limits see the visitor and cookies are marked secure.
CMD ["sh", "-c", "exec uvicorn schemesetu.api.app:app --host 0.0.0.0 --port ${PORT} --proxy-headers"]
