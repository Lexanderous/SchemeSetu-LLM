# Installing and deploying

## On your computer

You need Python 3.11 or newer, Node.js 22 and, to read photos and scans, Tesseract.

```bash
sudo apt install tesseract-ocr tesseract-ocr-hin tesseract-ocr-ben
```

```bash
make install web
```

```bash
schemesetu serve --port 8000
```

Open http://localhost:8000. The API description is at http://localhost:8000/docs. The first start creates the database and
fills it with the scheme catalogue.

To open the admin console, make yourself an administrator. The command asks for a password:

```bash
schemesetu create-admin you@example.org
```

## With Docker

The image contains the interface, the API, Tesseract with five languages and the libraries for the search models.

```bash
docker run -p 7860:7860 -v schemesetu:/data ghcr.io/lexanderous/schemesetu-llm:latest
```

With PostgreSQL and pgvector:

```bash
cp .env.example .env
```

```bash
docker compose up --build
```

## Better search in Indian languages

This downloads bge-m3 and its reranker (about 1.1 GB, checked by hash). They run on the CPU.

```bash
make models
```

Then set `SCHEMESETU_EMBEDDER=bge-m3` and `SCHEMESETU_RERANKER=bge-reranker-v2-m3` and restart. The new index is built in the
background while the old search keeps answering. In Docker:

```bash
docker compose run --rm api schemesetu models pull
```

## A language model

Any OpenAI-compatible server works. With a GPU, the compose file can start vLLM with Qwen2.5-7B-Instruct:

```bash
SCHEMESETU_LLM_BACKEND=openai docker compose --profile gpu up --build
```

Without a GPU, llama.cpp with the 4-bit weights works too, at roughly half a minute per answer.

## Settings

Every setting is an environment variable, listed with its default in [`.env.example`](../.env.example). These matter most:

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | SQLite file | PostgreSQL needs the pgvector extension |
| `SCHEMESETU_SECRET_KEY` | created in the storage folder | Encrypts personal data and signs certificates. Set it in production |
| `SCHEMESETU_ADMIN_EMAIL`, `SCHEMESETU_ADMIN_PASSWORD` | empty | First administrator, created at start-up |
| `SCHEMESETU_ADMIN_TOKEN` | empty | Script access to the admin API with an `X-API-Key` header |
| `SCHEMESETU_STORAGE_DIR` | `./storage` | Encrypted uploads |
| `SCHEMESETU_EMBEDDER`, `SCHEMESETU_RERANKER` | `lsa`, `lexical` | Search models |
| `SCHEMESETU_OCR_LANGUAGES` | `eng+hin+ben` | Tesseract languages |
| `SCHEMESETU_LLM_BACKEND`, `_BASE_URL`, `_MODEL`, `_API_KEY` | `none` | Language model |
| `SCHEMESETU_TRUST_PROXY` | `false` | Read the visitor's address from the proxy |

## Database upgrades

Migrations run at start-up. To run them separately:

```bash
schemesetu db upgrade
```

A version 1 database is recognised and upgraded in place. Back it up first.

## The free browser demo

`make demo` builds the interface and packs the Python application for [Pyodide](https://pyodide.org), then serves it at
http://localhost:8200. Any static host can serve the folder. Photo OCR, language models and page fetching are off in the
demo, and its data disappears with the tab.

Two workflows publish it on every push to `main`:

- **GitHub Pages**, once Pages is enabled (Settings, Pages, Source: GitHub Actions).
- **Hugging Face Spaces**, once the repository secret `HF_TOKEN` holds a token with write permission. Optional variables:
  `HF_SPACE` for another Space name, and `HF_SPACE_SDK=docker` for the full server, which needs a paid Hugging Face plan.

## Releases

Raise `version` in `pyproject.toml` and `schemesetu/__init__.py`, add `docs/releases/v<version>.md`, and push to `main`. The
Release workflow runs the tests, creates the tag and release with the benchmark reports, demo and source attached, and
publishes `ghcr.io/lexanderous/schemesetu-llm:v<version>`.

## Monitoring

`/healthz` (alive), `/readyz` (database and rules loaded) and `/metrics` (Prometheus). `SCHEMESETU_LOG_JSON=true` writes one
JSON object per line with a request id that is also returned in `X-Request-ID`.
