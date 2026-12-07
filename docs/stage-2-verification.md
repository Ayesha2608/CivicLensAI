# CivicLens Stage 2 verification

Citizen entry points are manual and AI-assisted reporting, evidence upload and complaint tracking. Staff use the incident register, AI assessment and plan review, maintenance, geography and intelligence pages. Stage 2 used the existing FastAPI routes with real Groq inference, real PostgreSQL/PostGIS, and local MiniLM and Chroma in disposable test storage. No test complaint was added to the normal application database.

| Feature | Result | Evidence |
|---|---|---|
| Text reporting | Pass | Live API workflow registered and authenticated a citizen, drafted a drainage report, confirmed supplied coordinates, and saved the incident. |
| Image reporting | Pass | Initial generation was rate limited. A separate live API run uploaded a public NDMA poster, interpreted it as reference material, generated and confirmed a draft, and downloaded byte-identical evidence. |
| Voice reporting | Pass | Live API audio draft transcribed public NASA speech with the expected spoken term. A separate voice-only run confirmed the complaint and downloaded byte-identical audio. Browser microphone recording remains untested. |
| AI complaint generation | Pass | Groq returned validated structured drafts from text, audio, and image inputs. |
| Follow-up and revision | Pass | Live generation returned at least one clarification prompt, and a new request with clarification retained the confirmed visible leaves. |
| RAG and citations | Pass | Chroma retrieved the NDMA passage. The live assessment classified the case as drainage, returned preliminary medium priority, and cited an exact passage from page 9. This verifies the citation, not whether medium is an appropriate engineering rating. |
| Duplicate detection | Pass | Matching nearby synthetic complaint was returned to staff using local semantic similarity and PostGIS proximity. Another citizen's record was inaccessible. |
| Maintenance planning | Pass | Live planner returned a validated eight-item checklist and a draft update. Staff created a linked work order. |
| AI reviewer | Pass | Live reviewer accepted the workflow plan and separately flagged a deliberately unsupported completion/cost claim. Deterministic focused tests verified that an unsuccessful revision blocks approval and a successful revision still requires staff action. The live happy path needed no revision. |
| Staff workflow | Pass | Role gates, filtered register, approval, linked work assignment, work progress, and complaint resolution exercised through the API. |
| Citizen tracking | Pass | Citizen saw resolved status after staff changes. Forbidden approval and cross-owner access were refused. |
| Map and analytics | Pass | PostgreSQL-backed GeoJSON and filtered resolution totals returned saved records. This covers data endpoints, with browser rendering pending. |
| LangSmith | Blocked | The live environment did not have configured metadata export. Set the backend LangSmith key and project, enable export and stage tracing, run an assessment, then inspect the project for stage spans and confirm that raw inputs and outputs are absent. |

The primary database check found one evidence reference, two linked AI runs, six lifecycle events, one linked work order, and three work events. Test databases were dropped after the runs.

## Defect and fix

A reviewer rejection previously blocked approval but triggered no revision. The planner now gets at most one revision using structured feedback and the original assessment. The revised plan is independently reviewed. Persistent rejection or a failed revision leaves the flagged plan available to staff and keeps approval blocked. This adds no new agent or database migration.

## Test boundaries

Live external tests used the current provider configuration and public verification media. Automated tests of failure/revision sequences use deterministic provider responses to exercise both branches. No manual browser/device test was performed during this stage. To close browser acceptance, sign in to an isolated test environment as a citizen, use Record voice and verify the playback preview, submit a photo-supported complaint, answer the clarification prompt, confirm the location, then approve and resolve as staff and inspect the map and citizen history. No cloud deployment was initiated.


The first full backend run caught a weekly analytics date parser regression under a fixed clock. The parser now uses the standard date type independently of the injected clock. The final run passed 113 backend tests with one PostGIS test skipped. The skipped test passed separately on a disposable PostGIS database. All 24 frontend tests and the production build passed. The rebuilt local API returned healthy with live AI mode through the web proxy.
