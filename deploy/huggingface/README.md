---
title: SchemeSetu
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
license: mit
short_description: Find welfare schemes you can claim, and why
---

# SchemeSetu on Hugging Face Spaces

This Space runs the SchemeSetu API and web UI from the project's Dockerfile (SQLite storage, port 7860).

Optional Space secrets / variables:

| Name | Purpose |
|---|---|
| `SCHEMESETU_SECRET_KEY` | Encrypts personal data and signs certificates. Set it, or stored data is lost when the Space restarts |
| `SCHEMESETU_ADMIN_EMAIL`, `SCHEMESETU_ADMIN_PASSWORD` | First administrator |
| `SCHEMESETU_LLM_BACKEND` | `openai` to let a language model write answers and compile rules |
| `SCHEMESETU_LLM_BASE_URL` | e.g. `https://router.huggingface.co/v1` or a vLLM endpoint |
| `SCHEMESETU_LLM_MODEL` | e.g. `Qwen/Qwen2.5-7B-Instruct` |
| `HF_TOKEN` | Bearer token for the Hugging Face inference router |
| `DATABASE_URL` | A managed PostgreSQL + pgvector instance instead of SQLite |
