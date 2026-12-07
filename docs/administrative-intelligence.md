> See [Stage 2 verification](stage-2-verification.md) and [Stage 3 readiness](stage-3-readiness.md) for the latest recorded acceptance checks.

# Administrative intelligence and observability

## Reports from recorded data

`POST /api/administration/reports` accepts timezone-aware `since` and `until`, `allow_external_processing: true`, and a UUID `Idempotency-Key`. Staff/admin only. The window is start-inclusive and end-exclusive, at most 366 days. Counts cover records created in that window; statuses are their current values at capture, **not reconstructed historical statuses**. Inspections use creation time, not observation time. Scope is all records; jurisdiction filtering is not yet implemented for administrative reports.

The SQL snapshot counts incidents, inspections and work orders in one statement. It contains no descriptions, coordinates, account identifiers, images or voice content. The snapshot and its hash are retained with the report. No records means `insufficient_data` with no generated text and no provider request. Counts remain available in the snapshot even when AI generation fails.

With live AI configured and `requirements-admin.txt` installed, a CrewAI analyst and reviewer operate sequentially through the existing Groq/Hugging Face adapter. No tools, code execution, delegation, memory or external search are enabled. The shared adapter permits at most four provider calls, bounds input size, and retains existing transport timeouts. Report generation is synchronous and may take several minutes.

Each finding must name an actual snapshot metric and reproduce its integer value exactly. Prose is instructed to be qualitative English; validation rejects numeric characters, percentage signs and common English number/ordinal words in every prose field. This is a conservative lexical guard, **not a proof of semantic grounding**: unsupported qualitative claims or disguised quantities still require human review. Invalid output fails rather than being silently repaired or replaced with sample text.

`GET /reports` and `GET /reports/{id}` expose persisted results. `POST /reports/{id}/review` accepts `decision`, `reason` and the current `version`. Approval/rejection is version-guarded and audited. Approval acknowledges that historical snapshot; it does not claim the counts are still current and never changes incident classifications, assignments or work orders. A new report requires a new idempotency key. The same key replays its original success, failure or running state; different parameters return 409.

## Provider metadata and LangSmith

Provider chat/vision and transcription calls record local duration, success/failure, provider and returned token counts. Raw prompts, outputs, credentials, model identifiers, location, incident/user IDs and error bodies are excluded. These metadata records are separate from business results; recording failures produce a sanitized warning and do not retry paid/provider operations. Vision uses the chat operation label. No model accuracy or spend is inferred from token counts.

Administrators can inspect `GET /api/administration/traces`. Export is **off by default**. Set `CIVICLENS_LANGSMITH_EXPORT=true`, `LANGSMITH_API_KEY` and `LANGSMITH_PROJECT` locally, then explicitly call `POST /api/administration/traces/{id}/export` with external-processing consent. The LangSmith client uses a fixed US API origin, empty inputs/outputs, hidden inputs/outputs and allowlisted metadata. Regional endpoints are not yet configurable. Automatic LangChain/LangGraph/CrewAI tracing stays disabled even when export is configured. CrewAI anonymous telemetry is also disabled before import.

Export uses a stable UUID and records successful delivery locally. A timeout after remote acceptance can leave local delivery uncertain; inspect the remote UUID before retrying. Concurrent export attempts may conflict. This is an explicit export API, not a durable exactly-once delivery queue. Application records and approved results are unaffected by export failure. Metadata retention is not yet automated.

`GET /api/administration/evaluation` reports actual assessment/media/report states and the approval fraction among reviewed assessments. It returns null accuracy: approval is not an accuracy benchmark, and no real labeled evaluation dataset has been supplied.

## Recovery and readiness

`POST /api/administration/recover-stale` is administrator-only. Send a `reason`; `apply` defaults to false. It previews up to 100 running records per kind older than 15 minutes. With `apply: true`, version-guarded updates mark eligible assessment, media and report runs failed with `interrupted_or_expired` and audit the decision. It never calls a provider. A fresh attempt must use a new key and consent. A late worker cannot overwrite a recovered record because of optimistic versions. This is manual recovery, not an automatic job scheduler.

`GET /api/administration/readiness` checks database connectivity, migration version and optional package presence. Package presence does not prove imports or services work. It never asserts deployment or live-provider acceptance.

## Implementation sources

The CrewAI adapter follows the documented [custom BaseLLM interface](https://docs.crewai.com/en/learn/custom-llm) and [sequential crew configuration](https://docs.crewai.com/en/concepts/crews). Metadata export uses the official [LangSmith Client.create_run API](https://reference.langchain.com/python/langsmith/client/Client/create_run) with [Client privacy options](https://reference.langchain.com/python/langsmith/client/Client). Documentation was accessible during B5; that is not evidence of local library compatibility or live service success.
