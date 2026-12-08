> See [Stage 2 verification](stage-2-verification.md) and [Stage 3 readiness](stage-3-readiness.md) for the latest recorded acceptance checks.

# B4 AI integration: implementation and verification boundaries

The backend contains real HTTP provider adapters, source/citation storage, assessment/media review APIs, and optional LangChain/LangGraph/Chroma execution code. No credentials, model IDs, knowledge documents or AI-generated records are preloaded. `AI_MODE=disabled` remains the default.

**Live verification is pending.** This environment blocked package installation and provider-documentation access. Chroma and LangGraph execution tests are therefore explicitly skipped; HTTP tests exercise protocol handling using isolated test transports, not live model quality. Current Groq/Hugging Face free-tier limits and model availability have not been verified. Do not treat this milestone as proof that an arbitrary model supports JSON output or vision.

## Final setup, when ready

For local Python, install `backend/requirements-ai.txt` rather than only `requirements.txt`. Its AI dependency ranges are provisional; resolve compatible versions, run the optional tests, then lock the verified environment. For Docker set `INSTALL_AI=true` and rebuild the API. Docker itself is still unverified here.

Set these values in the actual runtime environment (Compose reads the root `.env`; local Python does not automatically load it):

- `AI_MODE=live`
- `AI_PROVIDER=groq` or `huggingface`
- `GROQ_API_KEY` or `HF_TOKEN` for the selected provider, kept private
- `AI_CHAT_MODEL` set to a real model currently available to your account with JSON-object support
- Optional `AI_VISION_MODEL`, only when that model supports image input and JSON output
- Optional `AI_SPEECH_MODEL` for Groq audio transcription; the HF speech adapter is not implemented
- `CHROMA_PATH` for local persistent vectors (Docker uses `/data/chroma`)

There are no default model IDs, automatic paid fallbacks or retries. Check model capabilities and account billing/quotas before enabling external processing. Provider origins are fixed in code: Groq OpenAI-compatible endpoints and the Hugging Face chat router. Timeouts/errors are surfaced without returning raw provider response bodies or secrets. `/api/ai/capabilities` reports configuration and missing libraries, not a successful connectivity test.

Official setup references, to verify during online setup: [Groq documentation](https://console.groq.com/docs), [Hugging Face Inference Providers](https://huggingface.co/docs/inference-providers), [LangGraph](https://docs.langchain.com/oss/python/langgraph/overview), and [Chroma](https://docs.trychroma.com/). These links are not a claim that their current limits or interfaces were successfully checked here.

## Real knowledge sources

An administrator submits `POST /api/knowledge/documents` with `title`, `source_url`, `revision`, `jurisdiction` and actual source `text` (100–40,000 characters; overall JSON limit still 64 KiB). The endpoint records the supplied source metadata; it does not fetch URLs or verify document authority. Supply genuine jurisdiction-specific guidelines and an identifiable revision. Do not insert sample policies to make the workflow appear operational.

Text and source revision are immutable. Identical repeat submissions return the existing document; changed content under the same source/revision/jurisdiction returns 409. SQL stores the text hash and exact chunk offsets. Ingestion works without AI libraries and leaves `index_status=pending`.

`POST /api/knowledge/documents/{id}/index` explicitly writes real chunk vectors to Chroma. Failed indexing does not erase the source and can be retried. `GET /api/knowledge/documents` is a bounded metadata list, optionally filtered by jurisdiction. Administrators can deactivate a source with `POST /api/knowledge/documents/{id}/deactivate`; authoritative SQL checks exclude it even if its vector entries remain.

**Find official guidance** in the administrator Knowledge Library uses Groq browser search with the existing backend Groq credentials. It sends only the chosen topic and area. CivicLens fetches the original public HTML or a text-bearing PDF from an approved Pakistani agency, validates redirects, and creates a temporary preview. The administrator reviews the extracted text and approves it in one action. Approval saves an immutable source snapshot and indexes it in Chroma. An indexing failure leaves the source available for retry. Scanned PDFs without a text layer need a separate OCR upload workflow.

Assessments distinguish contextual support, such as a utility's published responsibilities, from applicable technical guidance. Context-only assessments display exact retrieved quotations and source links, leave preliminary priority unassessed, and do not reclassify the incident when approved. A maintenance plan stays limited to inspection and information gathering unless the assessment supports repairs. Staff can review the reference without treating it as site verification.

Citizen draft revisions ask one observable question at a time. The report can be submitted at any point. The revision endpoint reuses existing transcript and image observations, retains answers and explicit unknowns, and limits prompts to three different topics. The citizen's edited fields remain authoritative. A successful revision supersedes its previous draft; a failed revision leaves the last usable draft available to submit or edit.

The initial 512-dimensional embeddings use deterministic lexical feature hashing over actual words. They require no downloaded model or external embedding calls. **This is lexical retrieval, not semantic embeddings.** Chroma searches up to 30 candidate vectors in the exact jurisdiction and returns up to five active, indexed SQL-backed passages. Stale inactive entries can reduce recall; no relevant result is invented. PDF extraction/OCR, multilingual semantic embeddings and automatic source verification remain future upgrades.

## Media processing

Staff call `POST /api/evidence/{id}/analyze` with `allow_external_processing=true` and a UUID `Idempotency-Key`. Only validated active evidence is accepted, and its stored bytes must match the content digest. WAV goes to configured Groq speech transcription; images go to the explicitly configured vision model. Provider/account capability failures are reported honestly.

The call persists a media-analysis record with actual provider output/usage when supplied. Results await human review. `GET /api/evidence/{id}/analyses` retrieves bounded history, and `POST /api/media-analyses/{id}/review` requires `decision` (`approve` or `reject`), `reason`, and the analysis `version`. Withdrawn evidence cannot be read or newly approved through these APIs.

Vision prompts prohibit invented physical measurements, hidden structural conditions or location claims. That instruction does not guarantee correctness: humans must inspect results. Image text is treated as untrusted input. File decoding is still not malware scanning.

## Assessment workflow

Staff call `POST /api/incidents/{id}/assess` with a UUID `Idempotency-Key` and:

- `jurisdiction` matching the intended knowledge scope
- current incident `version`
- `allow_external_processing=true`
- optional `media_ids`, at most five approved analyses belonging to this incident

The combined text budget is 20,000 characters; oversized inputs are rejected, not silently truncated. This operation sends incident text, selected media-derived text and retrieved knowledge passages to the chosen external provider. Do not opt in for data that the deployment is not authorized to transmit.

The optional LangGraph workflow retrieves → evaluates evidence → optionally refines and retrieves again → drafts only if evidence is sufficient. There are at most two retrieval rounds. LangChain Runnable invokes the real HTTP client; Pydantic validates evaluation and draft structure. Empty retrieval terminates without a model call. Insufficient evidence remains `insufficient_evidence`, not a fabricated recommendation.

Draft citations must reference retrieved chunk IDs and exact passages of 20–1,000 characters. Server-side source metadata supplies title, URL, revision, hash and offsets; model-supplied fabricated citations are rejected. Exact quotation is checked, but **semantic support of every recommendation is not automatically proven**. Priority remains preliminary and needs human judgment.

Runs persist separately from incidents. `GET /api/incidents/{id}/assessments` returns bounded history. A draft does not change the incident. `POST /api/assessments/{id}/review` requires `decision`, `reason` and current run `version`. Approval verifies the incident version, active knowledge and approved/active media, then stores the approved assessment/category without advancing lifecycle status. Rejection changes only the run. Concurrent source/incident/review changes are guarded by database version checks.

Retrying an identical idempotency key returns the recorded run instead of silently making another provider call; changed payload under that key returns 409. Provider/integration errors are persisted with sanitized codes. Failed attempts require a new key for a deliberate retry. If the process is terminated mid-call, a run can remain `running`; automatic crash recovery/background queues are not implemented in B4. Do not equate that state with a completed AI operation.

## Privacy, retention and remaining work

Automatic LangSmith tracing stays disabled around this workflow. B5 records allowlisted provider-call metadata locally and offers explicit administrator-triggered LangSmith export; no raw citizen text is exported. CrewAI administrative adapter code operates on aggregate snapshots separately from incident assessment. Keys are excluded from configuration representations and never returned by capability endpoints. See `administrative-intelligence.md` for export controls and manual stale-run recovery added in B5.

Knowledge/source revisions, media-derived text, assessment snapshots and review history persist in SQL. B2 evidence withdrawal removes file bytes and blocks subsequent evidence/media access and new use, but it does not erase historical derived text or previously approved assessment snapshots. A complete derived-data retention/erasure policy and provider-side retention review are outstanding before production use.

Live provider runs, optional-library compatibility, semantic embeddings, actual jurisdictional grounding quality, PostgreSQL/PostGIS and Docker verification remain pending. The included tests prove local contracts and safeguards, not model accuracy, free availability, municipal integration or end-to-end live readiness.
