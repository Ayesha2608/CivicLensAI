# Isolated acceptance environment

Use Docker Compose v2.24.4 or newer. Create .env.acceptance from .env.example and set INSTALL_AI and INSTALL_ADMIN to true for integration checks. Leave AI_MODE disabled for the core workflow. For external checks use a separate test provider key and a dedicated LangSmith test project. Use only consented public test evidence. Keep .env.acceptance private.

From the project root:

    docker compose --env-file .env.acceptance -p civiclens-acceptance -f compose.yaml -f compose.acceptance.yaml up -d --build

Open http://localhost:5182. API documentation is on http://localhost:8012/docs. The distinct Compose project creates separate PostgreSQL and evidence volumes. The override forces the API to use the test project's database service and overrides the frontend API URL.

Register new accounts in the isolated instance. Promote one via the normal app.manage set-role command using the same Compose flags. Check an inspection submission and readback, a consented media report and citation, staff approval and work completion, a CrewAI report, and allowlisted trace delivery in the test LangSmith project. For a physical phone use an isolated HTTPS staging instance or HTTPS tunnel with access restricted to the test team. Loopback on the workstation is suitable for a workstation browser and microphone.

Stop the test stack using down with the same project and file flags. Keep test volumes for repeat verification.



## Optional Gemini photo analysis

For the acceptance stack only, add AI_VISION_PROVIDER=gemini,
AI_VISION_MODEL=gemini-3.1-flash-lite and GEMINI_API_KEY to .env.acceptance.
Keep the Groq provider and its text and speech settings. Rebuild the api and web
services with the acceptance Compose flags above. Use non-sensitive test images.

## Optional separate assessment and planning model

Set AI_PLAN_GEMINI_MODEL=gemini-3.8-flash and GEMINI_API_KEY in .env.acceptance.
The API uses the selected Gemini model for evidence evaluation, cited assessment,
action planning and independent review. Groq still handles intake and official
web search. The PDF and Chroma retrieval path is shared. Refresh AI plan reads
stored results without a model call. Keep a completed test plan available for a
demo if a provider becomes unavailable.
