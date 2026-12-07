# Design and scope

Based on the supplied proposal and the Evaluate Project Strength conversation, read on 2026-12-04.

A modular monolith is the first milestone: React calls FastAPI, which stores incidents, evidence and lifecycle events in SQLAlchemy-backed PostgreSQL. This keeps workflow updates transactional. Separate microservices would add deployment overhead before module boundaries have been validated. A chatbot-first implementation does not satisfy the product requirements.

## Vertical slice

Citizen reporting and infrastructure inspection are separate entry points. Both create incidents awaiting review. Uploads attach actual image/audio bytes to an incident; a manual description is required until real media processing is integrated. No mock assessment is available. Unconfigured AI endpoints return HTTP 503. A human advances reviewed incidents through triaged, assigned, in_progress and resolved. Rejection and reopening are explicit transitions. Every change records a reason, timestamp, and previous/new assignee. Optimistic version checks reject stale updates.

The backend supplies database counts, a filtered register, incident details and evidence metadata. No synthetic incidents are seeded. Frontend work is frozen until backend completion; existing UI text is outdated.

B3 adds standalone/linked inspection observations, atomic batches, maintenance work orders with account-based assignment and event history, auditable manual classification, proximity-only duplicate suggestions/reviews, and UTC-window aggregates. Incident closure is blocked while work remains open. See `operations-and-geography.md`; these are database-backed operational services, not AI simulations.

## Persistence and spatial data

The initial numbered migration creates relational tables and, on PostgreSQL, a generated PostGIS geography point with a GiST index. Latitude/longitude remain portable for SQLite tests. `/api/incidents/geojson` supplies map-ready data. A full Leaflet map, spatial duplicate matching and hotspot computation remain future work. Migrations are explicit and versioned; do not change the first migration after deployment.

## AI interfaces

`app/ai/contracts.py` defines integration boundaries; B4 adds concrete provider clients, provenance models, workflow nodes and review APIs under `app/ai/`. The former mock implementation is removed. AI stays disabled by default; live operation requires configured credentials/models, actual knowledge and optional runtime libraries. Groq/Hugging Face HTTP adapter code is present, but live calls, free-tier availability and LangGraph/Chroma execution are not yet verified. Retrieval initially uses explicitly labelled lexical hashing, not semantic embeddings. See `ai-integration.md` for exact boundaries.

The implemented optional LangGraph flow validates, retrieves, evaluates evidence, optionally refines (maximum two retrieval attempts), drafts and requires human review. Runtime acceptance remains pending. Missing evidence produces uncertainty, not invented citations. Chroma documents retain source identifiers, jurisdiction, revision and chunk offsets; the current lexical hashing representation is explicit. B5 CrewAI adapter code consumes aggregate database snapshots independently of report ingestion. LangSmith exports contain only allowlisted provider metadata and require explicit administrator opt-in; automatic raw-content tracing stays disabled.

## Prototype limits and next milestones

Local-only prototype: B2 implements real registration/login, expiring and revocable hashed sessions, citizen ownership restrictions, staff-only operations, bounded authentication attempts, decoded image/PCM WAV validation, private authenticated downloads, deduplication and explicit administrator retention cleanup. There is no default account or invented retention policy. See `authentication-and-evidence.md` for configuration and limitations. Malware scanning, account recovery, production object storage, background queues and municipal dispatch remain unimplemented. Bind local ports only. Role-aware frontend workflows are implemented; authorization is enforced by the backend. See [Stage 2 verification](stage-2-verification.md) and [Stage 3 readiness](stage-3-readiness.md) for scope and verification.

Next: final backend setup and actual runtime/provider/PostgreSQL acceptance using `final-backend-setup.md`, followed by frontend milestones. Semantic embeddings/duplicate suggestions, jurisdiction-specific source curation, model-quality evaluation, production object storage and media scanning remain outstanding. CrewAI reports and explicit LangSmith metadata exports have implementation and local contract tests; neither is live-verified. Proposed accuracy targets are not achieved metrics.
