# CivicLens AI

CivicLens AI helps residents report infrastructure issues and gives staff an evidence-based starting point for inspection and maintenance. A resident can describe an issue, record a voice note, or attach a photo. CivicLens drafts the report, finds applicable guidance, and proposes next steps. Administrators authorize work. Staff carry out their assigned tasks and record progress.

[Live application](https://civic-lens-ai-chi.vercel.app/) · [API documentation](https://capable-art-production-32b4cfcc.up.railway.app/docs) · [OpenAPI schema](https://capable-art-production-32b4cfcc.up.railway.app/openapi.json) · [Backend status](https://capable-art-production-32b4cfcc.up.railway.app/api/health)

## What you can do

| Role | Workflow |
| --- | --- |
| Resident | Report a problem using text, voice, or a photo. Review the draft, confirm where it happened, submit evidence, and follow the report's status. |
| Staff | See assigned work, read incident evidence and AI plans, record inspections and progress, update work status, and request support. |
| Administrator | Review evidence and AI plans, assign work, close incidents, handle support requests, manage staff and guidance, and generate administrative reports. |

## How the AI works

1. **Draft the report.** With consent, CivicLens combines notes, speech transcription, and photo observations. The resident can confirm the location and correct facts before submitting.
2. **Find and verify guidance.** When automatic guidance is enabled, the workflow searches official sources and falls back to curated PDFs and indexed guidance. It validates citations against source text and records the applicable area. When applicable guidance is insufficient, the plan focuses on inspection and information gathering.
3. **Generate a plan and review evidence.** LangGraph coordinates assessment, action planning, and independent review. The review flags missing or conflicting evidence and suggests possible duplicates for administrators. Nearby matching combines location and text similarity.
4. **Authorize work.** Administrators approve plans and create work orders. They can choose an assignee or let CivicLens select an eligible specialist based on availability and workload.

CrewAI builds administrative reports from a saved activity snapshot. LangSmith supports administrator-triggered export of allowlisted operation metadata. The metadata-only export excludes report content, prompts, and responses.

## Architecture

```mermaid
flowchart LR
    UI["React and TypeScript<br/>Vercel"] --> API["FastAPI<br/>Railway"]
    API --> DB["PostgreSQL and PostGIS"]
    API --> Media["Private evidence storage"]
    API --> Models["Text, speech, and vision providers"]
    API --> Graph["LangGraph and LangChain Core"]
    Graph --> Guidance["Official web search and curated PDFs"]
    Graph --> Index["Chroma and local MiniLM embeddings"]
    Graph --> Models
    API --> Crew["CrewAI administrative reports"]
    Crew --> Models
    API --> Trace["Opt-in LangSmith metadata export"]
```

The web app uses React, TypeScript, Vite, Tailwind CSS, GSAP, and Leaflet. The API uses Python 3.11, FastAPI, Pydantic, SQLAlchemy, and Uvicorn. Docker Compose runs the web app, API, and PostGIS together for local development.

## Run locally

Install Docker with Compose v2, then run these commands from the repository root. On Windows PowerShell, use `Copy-Item .env.example .env` for the first command.

```sh
cp .env.example .env
docker compose up --build -d api web
```

- Open the web app at `http://localhost:5173` and the API docs at `http://localhost:8001/docs`.
- Create a citizen account in the web app. To set up the first administrator, register that account, then run the command below with its actual username. Sign in through the team login afterward. Administrators can invite staff through the app.
- AI starts disabled with the example configuration. For live use, set `AI_MODE=live`, `INSTALL_AI=true`, and your provider credentials and model names in `.env`. Set `INSTALL_ADMIN=true` for CrewAI administrative reporting and LangSmith export. Rebuild the API after changing build options. Keep credentials in the API environment. [AI configuration](docs/ai-integration.md) · [Administrative intelligence](docs/administrative-intelligence.md)

```sh
docker compose exec api python -m app.manage set-role YOUR_USERNAME admin --reason "Initial administrator"
```

For development without Docker, use Python 3.11+ and Node 22+ with pnpm 11.25.0. Start the API and frontend in separate terminals. The API defaults to SQLite in this mode.

```sh
python -m venv .venv
# Activate the virtual environment before installing dependencies.
python -m pip install -r backend/requirements.txt
cd backend
python -m app.migrate
python -m uvicorn app.main:app --reload --port 8001
```

```sh
cd frontend
pnpm install --frozen-lockfile
pnpm dev
```

## Tests and demo

```sh
# Backend (with backend dependencies installed)
cd backend
python -m pytest -q
```

```sh
# Frontend (from the repository root)
cd frontend
pnpm test
pnpm build
```

Use the separate Compose project for integration testing with PostgreSQL or live providers. Its database and evidence volumes are isolated. [Acceptance environment](docs/acceptance-environment.md)

For a two-minute walkthrough, show a voice-and-photo report, confirm its location, then open the saved incident as staff to show its cited plan and evidence review. Finish with a work-order draft or an administrative report from recorded activity.

## Deployment and operations

- **Web:** Deploy `frontend/` to Vercel. Set `VITE_API_BASE_URL` to the public API base URL ending in `/api`.
- **API:** Deploy `backend/` to Railway using its Dockerfile. Configure PostgreSQL with PostGIS, set the allowed frontend origin, and mount persistent storage under `/data` for evidence and local caches.
- **Guidance:** Enable `CIVICLENS_AUTOMATIC_GUIDANCE` on the API to use official web search and the curated PDF fallback. Source coverage varies by issue and location. [Guidance setup](docs/automatic-guidance.md)
- **Access and privacy:** The API enforces roles and protects attachments. External AI processing requires consent. [Authentication and evidence](docs/authentication-and-evidence.md)

## Repository layout

| Path | Contents |
| --- | --- |
| `backend/app/` | API, data models, operations, AI workflows, and administration |
| `backend/tests/` | Backend tests, including optional PostGIS and AI runtime checks |
| `frontend/` | Web app, frontend tests, and web container |
| `docs/` | Configuration, verification, and operational guides |
| `compose.yaml`, `compose.acceptance.yaml` | Local development and isolated acceptance environments |
