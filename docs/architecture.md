# System architecture

CivicLens is a modular FastAPI application with a React frontend. The [root README](../README.md) shows the production services and the main data flow.

## Incidents, inspections, and work

Residents and staff have separate entry points for citizen reports and field inspections. The API enforces role and record access on each request. PostgreSQL stores incidents, evidence metadata, review decisions, work orders, and lifecycle events. PostGIS supports nearby report searches and map views. Staff can confirm or dismiss a duplicate relationship. Each original report retains its own record and evidence.

Administrators can create work orders after reviewing an incident. When automatic assignment is selected, CivicLens considers available staff qualified for the category and their open workload. Orders with no eligible assignee remain unassigned.

## AI services

- **Intake:** Text, transcribed speech, and photo observations feed an editable report draft. The confirmed location takes precedence in drafting.
- **Retrieval and planning:** LangGraph coordinates assessment, planning, and independent review. Official source discovery and curated PDF fallback can feed the Chroma index, which supports local MiniLM embeddings. The workflow verifies citations and can produce an inspection-focused plan when applicable sources are insufficient.
- **Evidence review:** Staff can review missing, conflicting, or omitted details and nearby duplicate suggestions alongside the original evidence.
- **Administrative reporting:** CrewAI receives aggregate activity snapshots. Staff review generated reports before using them.
- **Observability:** Administrators can export allowlisted operation metadata to LangSmith. The export does not include raw inputs or outputs.

## Operational boundaries

External AI processing requires consent. Source coverage and provider availability affect generated results. Administrators authorize work, and staff update the status of their assignments. Evidence files require authenticated access and need persistent storage when deployed.

- [Authentication and evidence](authentication-and-evidence.md)
- [AI integration](ai-integration.md)
- [Automatic guidance](automatic-guidance.md)
- [Administrative intelligence](administrative-intelligence.md)
- [Operations and geography](operations-and-geography.md)
- [Isolated acceptance environment](acceptance-environment.md)
