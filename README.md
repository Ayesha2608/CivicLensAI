# CivicLens AI

Urban infrastructure operations: citizen reporting, staff inspections, assessment, and maintenance management. This is a local development prototype, not a municipal integration or a chatbot.

The local application now includes the animated landing and authentication, incident reporting and review, inspections, maintenance, nearby geography, knowledge management, AI/media human review, and administrative intelligence screens. See [Stage 2 verification](docs/stage-2-verification.md) and [Stage 3 readiness](docs/stage-3-readiness.md) for tested workflows and remaining deployment checks. There are no seeded application records. AI requires operator configuration and explicit processing consent; unavailable integrations return errors instead of fabricated output.

The backend now requires authentication for incident operations. Register your own account, log in, and authorize requests in `/docs`. Staff privileges require an explicit local operator command. See `docs/authentication-and-evidence.md` for setup, permissions, supported media and retention. No default user or password exists.

B3 adds inspection batches, maintenance work orders, manual classification, proximity queries, duplicate review and real-record analytics. See `docs/operations-and-geography.md` for routes, concurrency rules and the explicit SQLite/PostGIS distinction.

`docs/openapi.json` is a generated API schema snapshot; the running backend exposes interactive documentation at `/docs` and the current schema at `/openapi.json`.

B4 adds real-provider adapter code, knowledge provenance, optional LangGraph/Chroma retrieval and persisted human review. Optional Chroma, LangGraph and CrewAI library checks pass; end-to-end live-provider workflows still require real source material. See `docs/ai-integration.md` before enabling AI; lexical retrieval is explicitly distinguished from semantic embeddings.

## Start with Docker

B5 adds snapshot-based administrative reports, optional CrewAI orchestration, explicit LangSmith metadata export, review-outcome metrics and stale-request recovery. See `docs/administrative-intelligence.md`. See [Stage 3 readiness](docs/stage-3-readiness.md) for deployment and observability configuration.

Copy `.env.example` to `.env`, then run `docker compose up --build api` from this directory. Open API documentation at http://localhost:8001/docs. To start the full application, run `docker compose up --build -d api web` and open http://localhost:5173. Database initialization runs automatically on API startup. Core record operations need no AI credentials. Docker volumes preserve database and evidence files. Docker startup and isolated PostgreSQL/PostGIS acceptance were verified on 6 December 2026.

## Start without Docker

Python 3.11+ and Node 22+ with pnpm 11.25.0 are required (`npm install -g pnpm@11.25.0`).

```sh
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r backend/requirements.txt
cd backend
python -m app.migrate
uvicorn app.main:app --reload --port 8001
```

Frontend development:
```sh
cd frontend
pnpm install --frozen-lockfile
pnpm run dev
```

The API defaults to SQLite for local development; Docker uses PostgreSQL/PostGIS. Shell environment variables override defaults; local Python does not automatically load `.env`. The Vite development server proxies `/api` to port 8001. Run local Uvicorn with `--port 8001` to match it.

## Verify

```sh
cd backend
pytest -q
cd ../frontend
pnpm test
pnpm run build
```

See [Architecture](docs/architecture.md) for system design and [Stage 2 verification](docs/stage-2-verification.md) for test results.

## Try the AI reporting workflow

Open http://localhost:5173 and choose **Report with AI**. Record a voice note, attach a photo, or enter a brief description. Grant processing consent, generate the draft, then correct the facts and confirm the location. Submission saves the report and requests an assessment and action plan. Staff can review citations and limitations, approve or reject the plan, and edit the proposed maintenance checklist before choosing an assignee.

```mermaid
flowchart LR
    A[React voice, photo or text] --> B[FastAPI draft generation]
    B --> C[Citizen confirms facts and location]
    C --> D[LangGraph retrieves and verifies guidance]
    E[Local MiniLM embeddings and Chroma] --> D
    D --> F[Generated action plan and citizen update]
    F --> G[Staff review and work order]
```

The current Pakistan library contains a short NDMA drainage excerpt. Other issues can produce an inspection-only plan when guidance is insufficient. The speech and vision adapters in the local configuration use Groq. Microphone access needs localhost or HTTPS. The source index uses local semantic embeddings by default. After switching retrieval modes, re-index active sources in **Knowledge library**. The first semantic index operation downloads the model into the persistent cache. API docs are at http://localhost:8001/docs. Public deployment and LangSmith configuration are separate handoff items.

### Specialist workflow

The intake stage combines speech transcription, photo interpretation and citizen notes. The draft can ask for missing evidence and revise after an answer. On submission, LangGraph retrieves and validates citations, the planning agent drafts an action checklist and citizen update, and an independent evidence reviewer checks for unsupported claims. CivicLens also compares the confirmed report locally against up to eight active reports within 250 metres from the past 30 days using sentence embeddings. Staff see possible matches for review. The system never merges records automatically or sends other citizens' reports to the generation provider during comparison.

In a two-minute demo, start with a voice clip or photo of an observed drainage issue, answer any clarification, confirm the location, then show the citation, plan review and maintenance draft on the saved incident. Staff remain responsible for dispatch. The current knowledge collection is narrow and semantic match thresholds need pilot validation.
