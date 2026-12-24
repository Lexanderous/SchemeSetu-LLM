# What 2.0 does, and what it does not

"Done" means built, connected to the interface and covered by a test or a recorded browser run.

| Area | Status | Notes |
|---|---|---|
| Rule engine, proofs, certificates, adaptive questions | Done | Unchanged from version 1. Certificates are now signed |
| Scheme catalogue: 26 entries, 23 open, with sources and check dates | Done | 11 entries are flagged for a human check because official pages could not be read or sources conflict |
| State schemes | Partial | The structure covers all States and Union Territories. Only West Bengal has entries |
| Personalised recommendations with categories, filters and reasons | Done | |
| Assistant with cited clauses, follow-up questions and refusals | Done | Quotes clauses by default. Written answers need a language model server |
| Hybrid search with bge-m3 and cross-encoder reranking | Done | Off by default because the models are a 1.1 GB download |
| Knowledge sources: PDF, HTML, text, tables, scans, official pages | Done | Drafts until a reviewer publishes them |
| Conflict and outdated-source notes | Done | Conflicts are found between numeric eligibility limits, not in amounts paid or in wording |
| Document reading in English, Hindi and Bengali | Done | Tamil and Telugu text is recognised, but fields must be typed in |
| Expiry reminders, retention, encryption, deletion | Done | Reminders appear in the app. There is no e-mail or SMS |
| Application tracking: 8 statuses, timeline, notes, checklist | Done | Kept by the person. Nothing is read from or sent to a government system, and the pages say so |
| Explanation page: proof as a bridge, simple and technical view, personal overview | Done | |
| Interface in English, Hindi, Bengali, Tamil and Telugu | Partial | Translations have not been reviewed by native speakers. Scheme texts and the admin console are in English |
| Accounts, roles, rate limits, export, deletion | Partial | No e-mail delivery, so no password reset or address verification |
| Editorial workflow: draft, review, approve, history | Done | A revision cannot be approved by the person who wrote it, unless there is no second reviewer |
| Admin console: usage, knowledge base, retrieval lab, benchmarks, access | Done | Counts come from real use |
| Benchmarks for search, answers, eligibility, documents, recommendations, rule compiler | Done | Small, author-made datasets. See `reports/BENCHMARKS.md` |
| Browser demo running the complete application | Done | No photo OCR, no language model, no page fetching |
| External security audit, load test | Not done | |
| Test with real applicants or welfare officers | Not done | |
