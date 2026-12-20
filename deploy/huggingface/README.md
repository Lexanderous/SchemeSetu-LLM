---
title: SchemeSetu
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
license: mit
short_description: Verifiable welfare-scheme eligibility with a neuro-symbolic engine
---

# SchemeSetu on Hugging Face Spaces

This Space runs the SchemeSetu API and web UI from the project's Dockerfile (SQLite storage, port 7860).

Optional Space secrets / variables:

| Name | Purpose |
|---|---|
| `SCHEMESETU_ADMIN_TOKEN` | Protects rule compilation and review endpoints |
| `SCHEMESETU_LLM_BACKEND` | `openai` to enable the LLM rule compiler and LLM explanations |
| `SCHEMESETU_LLM_BASE_URL` | e.g. `https://router.huggingface.co/v1` or a vLLM endpoint |
| `SCHEMESETU_LLM_MODEL` | e.g. `Qwen/Qwen2.5-7B-Instruct` |
| `HF_TOKEN` | Bearer token for the Hugging Face inference router |
| `DATABASE_URL` | A managed PostgreSQL + pgvector instance instead of SQLite |
