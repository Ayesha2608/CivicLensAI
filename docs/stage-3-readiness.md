# CivicLens Stage 3 acceptance and readiness

## A. Desktop browser

| Check | Result | Evidence |
|---|---|---|
| Citizen and staff sign-in and navigation | Passed | Signed in as separate disposable accounts in the existing React build. Citizen navigation exposed the personal register; the staff account exposed the incident register, maintenance, geography, and intelligence. |
| Live text, clarification and confirmation | Passed | Observed disabled controls and a loading status during live draft generation. Answered the question with the drain location, visible leaves, and clear traffic lanes. The revised draft retained those facts. Confirmed the coordinates and opened the saved report. |
| Assessment and staff lifecycle | Passed | Reviewed the displayed NDMA citation and independent reviewer concerns. Approved and assigned generated work, recorded work in progress and completion, then advanced the complaint through approval, assignment, work in progress and resolution. A fresh citizen login showed the resolution note in history. |
| Staff geography and intelligence | Passed | Geography showed one resolved complaint, one marker, and 15 loaded OpenStreetMap tiles. Intelligence showed the resolved status meter. |
| Browser errors | Passed for observed run | The browser reported no error-level console entries at the inspection point. The provider rate limit was visible as a form alert. |
| Browser session expiration | Not tested | Sign-out and re-login passed. For a dedicated expiry check, expire a disposable account session in its isolated database, then request a protected page and confirm the sign-in redirect. |

Browser test data stayed in a disposable SQLite instance using the same backend code and actual Groq/Chroma. The PostgreSQL browser-independent path was covered in Stage 2. DOM observations and map resource counts were captured in the test log.

## B. Mobile viewport and device behavior

| Check | Result | Evidence |
|---|---|---|
| Responsive phone-sized viewport | Passed | At 390 by 844 CSS pixels, the menu opened, the reporting page loaded, and the document fit the available width without horizontal overflow. |
| Public photo and audio file selection | Passed | The public poster filename displayed. The uploaded WAV was decoded and presented a playable preview with controls, a duration of about 13 seconds, and ready state 4. |
| Combined media generation in browser | Blocked | Groq returned a rate limit and the app displayed its retry/manual reporting message. Retry with a fresh attempt after the model quota resets, then inspect the photo analysis and transcript. Stage 2 verified the individual media flows by API. |
| Microphone capture and audible playback | Blocked | The record button was exercised, but neither capture state nor a permission outcome was observable in this browser session. Use a supported browser on localhost or HTTPS, grant microphone permission, record a short test, stop it and play the preview. Repeat with permission denied and verify the fallback. |
| Native mobile camera and on-device recording | Not tested | Use a physical phone on HTTPS and test choosing a photo from its camera and recording from its microphone. |

## C. LangSmith

**Blocked externally.** The running backend reported that neither the key nor project is configured. Local review confirmed the exporter uses a metadata allowlist, empty input/output objects and hides inputs and outputs. The active tracing wrappers are retrieval, evaluation, refinement and drafting. Refinement runs conditionally.

Set these backend environment variables and recreate the API container:

- LANGSMITH_API_KEY and LANGSMITH_PROJECT
- CIVICLENS_LANGSMITH_EXPORT=true
- CIVICLENS_LANGSMITH_STAGES=true

Keep automatic raw tracing disabled. Run a consented synthetic assessment, then inspect the configured project for retrieval, evaluation and drafting, plus refinement when the graph takes that branch. Verify the project, duration and status, empty payload fields, and absence of complaint text, evidence bytes, passages, personal information or secrets.

## D. Backup and restoration

**Passed with disposable data.** A PostgreSQL custom-format dump and a separate uploads/Chroma archive were created from a quiesced fixture. The dump was restored into a second database. The restored app fetched the complaint and evidence link, returned byte-identical evidence and retrieved the existing guidance from the restored Chroma collection. The nonsecret configuration template was captured. Both databases were disposable and removed.

For an application backup, schedule a write pause by stopping the API during a maintenance window. Keep PostgreSQL running. Dump it with pg_dump in custom format. Copy the private uploads and Chroma directories from the same point in time, using a read-only mount of the data volume. Save an allowlisted configuration manifest with the app version, schema version, embedding model/mode, database version and data paths. Use .env.example as a template and keep actual secrets in the secret store. Hash the artifacts, encrypt the set, and resume the API after the set has been captured. Keep encrypted daily recovery sets for 14 days and weekly sets for eight weeks, subject to your retention policy. Keep a separate copy away from the service.

For recovery, verify hashes and restore with pg_restore --exit-on-error into a new compatible PostgreSQL database with PostGIS available. Extract trusted archives to a new isolated disk, retain the same embedding configuration and set its paths on a separate API instance. Check authenticated complaints, evidence byte integrity, role protections and actual retrieval before redirecting traffic. Do a restore drill monthly and before the demo. The rehearsal verified the procedure using test data, with a production backup schedule and measured recovery time still pending.

## E. Deployment readiness

**Plan prepared. External deployment not tested.** Proposed setup is a Render Static Site, one Render Docker web service, and managed Render PostgreSQL with PostGIS. Create PostGIS using the managed database operator before startup, and use the provider-supported encrypted database connection settings. A paid persistent disk is required for the backend storage in this design. Use one backend service instance with a single Uvicorn process and a writable runtime disk at /data. Set UPLOAD_DIR, CHROMA_PATH and CHROMA_EMBEDDING_CACHE to subdirectories there. Confirm the container service user can write to the mounted disk.

Build the static frontend using pnpm install --frozen-lockfile and pnpm build in frontend, and publish dist. Set VITE_API_BASE_URL to the HTTPS backend URL ending in /api. Set CIVICLENS_ALLOWED_ORIGINS on the backend to the exact frontend HTTPS origin. Configure Groq keys only on the backend. Build the backend with INSTALL_ADMIN=true to include the AI dependencies. Bind the backend to the assigned PORT and use /api/health as the readiness probe. Verify database reachability, disk persistence after restart, live AI quota, role access and responsive browser behavior with a disposable report before announcing a demo. Avoid running an empty local Chroma collection against an already-indexed database without restoring or reindexing the knowledge.

### Production database guard

Railway automatically requires PostgreSQL when it supplies `RAILWAY_SERVICE_ID`. On other production hosts set `CIVICLENS_REQUIRE_POSTGRES=true` in the backend. Supply either a PostgreSQL `DATABASE_URL` or `POSTGRES_HOST`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, and `POSTGRES_DB`. `POSTGRES_PORT` defaults to 5432. Railway services in the same environment should use the PostGIS private hostname and the database service's password reference. `DATABASE_URL` takes precedence. Startup stops on missing or unusable PostgreSQL configuration, and `/api/health` reports 503 if connectivity is lost. Use the authenticated Administration readiness screen to check the database type and schema version.

Provider references
- https://render.com/docs/static-sites
- https://render.com/docs/disks
- https://render.com/docs/postgresql-extensions

## F. Security and operations

**Passed for reviewed controls.** Reviewed hashed expiring sessions, backend role and ownership checks, decoded media validation and size limits, UUID-based private evidence paths, no-store on evidence downloads, proxy/body limits, provider timeouts, disabled redirects, AI throttles, explicit CORS, pool health checks and structured provider failures. The browser displayed the provider rate-limit alert. Stage 2 supplied negative role and ownership tests. A public security audit, hosted proxy configuration, traffic/load behavior and in-browser token expiration remain unverified.

## Files changed

- docs/stage-3-readiness.md records browser acceptance, operational checks, recovery and deployment steps.
- The copy in the current task outputs is the handoff. Disposable test harnesses, fixtures and rehearsal archives are in the task work folder. Application source and normal user data were preserved.
