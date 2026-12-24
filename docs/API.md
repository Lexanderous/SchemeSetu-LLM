# API

The interactive description is served at `/docs`, and the OpenAPI file is [`openapi.json`](openapi.json)
(`schemesetu openapi` rewrites it). All paths start with `/api/v1`.

**Signing in.** `POST /auth/guest` or `POST /auth/login` sets a session cookie. Calls that change something need the header
`X-SchemeSetu: 1`. Admin calls accept `X-API-Key` with `SCHEMESETU_ADMIN_TOKEN` instead.

| Area | Calls |
|---|---|
| Account | `POST /auth/guest`, `/auth/register`, `/auth/login`, `/auth/logout`; `GET PATCH DELETE /me`; `GET /me/export` |
| Profile | `GET PUT /profile` (facts, what is missing, the next best question) |
| Schemes | `GET /catalog` (search and filters), `/catalog/{id}`, `/catalog/meta` |
| Eligibility | `POST /eligibility`, `/certificates/verify` |
| Recommendations | `GET /recommendations` for the saved profile, `POST /recommendations` for facts in the request |
| Assistant | `GET POST /conversations`, `GET DELETE /conversations/{id}`, `POST /conversations/{id}/messages` (JSON, or server-sent events with `Accept: text/event-stream`) |
| Documents | `GET POST /documents`, `GET DELETE /documents/{id}`, `GET /documents/{id}/preview`, `POST /documents/{id}/confirm` |
| Applications | `GET POST /applications`, `GET PATCH DELETE /applications/{id}`, notes, checklist; `GET POST /reminders`, `PATCH DELETE /reminders/{id}` |
| Dashboard | `GET /dashboard` |
| Admin | `/admin/overview`, `/admin/schemes`, `/admin/revisions`, `/admin/sources`, `/admin/reindex`, `/admin/retrieval-test`, `/admin/benchmarks`, `/admin/users`, `/admin/security-events` |
| Version 1, unchanged | `/ontology`, `/schemes`, `/search`, `/interview`, `/extract`, `/review` |

`/extract` and `/review` need a reviewer since 2.0. In version 1 they were open when no admin token was set.

## Example

```bash
curl -s localhost:8000/api/v1/eligibility -H 'Content-Type: application/json' -H 'X-SchemeSetu: 1' -d '{"profile": {"age": 67, "gender": "female", "marital_status": "widowed", "is_bpl": true}, "schemes": ["ignwps"]}'
```

Each result has a `verdict` (`eligible`, `not_eligible` or `needs_more_info`), an `explanation`, the proof `trace` with a
quoted clause at every leaf, and a `certificate`.
