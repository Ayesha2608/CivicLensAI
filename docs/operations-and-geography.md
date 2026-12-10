# B3 operations and geography API

All endpoints below require an authenticated staff/admin account. Register a real account and grant the appropriate role using the B2 guide. No data is preloaded.

## Inspections

`POST /api/inspections/batches` accepts an `items` array of 1–50 observations and a required UUID `Idempotency-Key` header. Each observation includes `title`, `findings`, `latitude`, `longitude`, timezone-aware `observed_at`, and `condition` (`needs_attention`, `no_issue_found`, `unable_to_assess`). `category` defaults to `unclassified` and is a human-supplied classification.

Choose one association:

- Leave `incident_id` empty and `create_incident` false to record a standalone inspection.
- Supply `incident_id` and leave `create_incident` false to inspect an existing issue without changing it.
- Set `create_incident` true for a `needs_attention` observation to create a new inspection-sourced incident awaiting review.

Observation times cannot be in the future or lack a timezone. A batch commits all observations and newly requested incidents together; an invalid link rolls the whole transaction back. Repeating the same key and payload for the same staff member returns the existing batch. Different content under that key returns 409. The overall JSON request limit is 64 KiB, even when a batch has fewer than 50 observations.

Use `GET /api/inspections` (optional `incident_id`, `limit`, `offset`) and `GET /api/inspections/{id}` to retrieve actual observations. For linked incidents, attach images/WAV through the existing evidence endpoint. Standalone inspection media and AI vision interpretation are not implemented here.

## Maintenance work orders

`POST /api/incidents/{id}/work-orders` requires `title` and `instructions`. An explicit `assignee_id` selects a registered staff or administrator account. When omitted, CivicLens uses the work specialty (or incident classification), availability, and capacity to choose the eligible person with the fewest open orders. Ties favor the person who has gone longest without an assignment. The order history records the decision. Orders without an eligible assignee remain planned and must be assigned before starting. Only an administrator can create a work order, including from an approved AI plan.

Admins configure staff specialties, availability, and maximum open orders in **Administration → Staff assignment profiles**. The optional `assignment_category` lets a reviewer specify the work specialty when the incident is unclassified. `due_at` is an optional timezone-aware deadline supplied by the operator. Incident status must be `triaged`, `approved`, `assigned`, or `in_progress`.

`GET /api/work-orders` supports `incident_id`, `assignee_id`, `status`, `overdue`, `limit` and `offset`. Overdue means an explicitly supplied deadline is past and the work remains planned/in progress. Records without deadlines are not treated as overdue. `GET /api/work-orders/{id}` includes event history.

`PATCH /api/work-orders/{id}` requires target `status`, a human `note`, and the current `version`. Allowed changes are planned → in_progress/cancelled and in_progress → completed/cancelled. Staff can start or complete their own work orders. Administrators can also cancel or reassign open orders. An optional new `assignee_id` can reassign an open order while retaining the same status. Completed and cancelled orders cannot be reopened. Every event preserves actor, prior/resulting assignee, note and timestamp.

Creating a work order increments the parent incident version to participate in concurrent-close checks. Re-fetch the incident before its next lifecycle update. An incident cannot be resolved/rejected until all its orders are completed/cancelled. Completing work does not automatically resolve the incident; an administrator reviews the outcome and closes it. Legacy incident `assignee` remains a descriptive team label; work-order `assignee_id` is a validated account reference.

## Staff access

Staff see their own work orders, assigned incidents, and reports or inspections they submitted. Administrators retain full access to the incident register, work orders, and administrative intelligence. Staff can refresh the saved AI plan for an assigned incident. Administrators handle plan approval, work assignment, and final incident closure.

On an open assignment, **Record progress** records completed and remaining work in the order history. **Request help from an admin** sends a support or staffing request to the in-app inbox. Administrators can see new requests in **Work reminders** and acknowledge them in **Administration → Staff support requests**.

Bootstrap the first administrator with the operator `set-role` command after they register. An administrator can then create a 24-hour, single-use link in **Administration → Staff invitations**. The link appears when created and should be shared privately by the administrator. CivicLens stores its hash. The recipient sets their own password on the invitation page and can subsequently use **Staff sign in**.

Administrators can revoke pending invitations and remove staff access from an existing staff account. Revocation ends that user's sessions and makes their assignment profile unavailable. Existing work and audit records remain available for reassignment or review.

## Classification and search

Citizens can drop a pin, use a device location they confirm, or enter coordinates. They can also report a street or landmark without a pin. Description-only reports stay visible in the incident register with an unverified location and are excluded from map markers and proximity searches until an administrator verifies a location. Location verification records an audit reason and keeps the original description. Inspection reports still require coordinates.

The pin picker has city shortcuts that move the viewport without selecting an incident location. Set the optional backend-only `GEOAPIFY_API_KEY` to enable explicit street and public-landmark search in Pakistan. The provider receives the search text only when the user requests a lookup. Search results move the map and suggest a pin that the user must confirm. City shortcuts and description-only entry are available without the key.

The workspace assistant displays saved status updates for a citizen's own reports. Staff see their own open, due, overdue and completed work. Administrators also see the shared intake review queue and unacknowledged staff support requests. The assistant refreshes in the visible workspace and uses database records directly.

`PATCH /api/incidents/{id}/classification` requires `category`, `reason`, and current `version`. Allowed categories: `unclassified`, `roads`, `drainage`, `waste`, `lighting`, `other`. This is recorded as a human action with old/new values in the audit table, not an AI assessment.

`GET /api/incidents` adds `category` and literal case-insensitive `q` search over title/description to the existing source/status/pagination filters. Citizens remain restricted to their own records. SQL wildcard characters in `q` are treated literally.

## Geographic queries

`GET /api/geography/nearby` requires latitude/longitude. Optional fields: `radius_m` (1–50,000; default 500), `category`, `status`, `limit` (1–100) and `offset`. It returns distances in metres, matching total before pagination, and records sorted by distance then ID. Zero coordinates, poles and international-date-line proximity are supported.

PostgreSQL code uses the generated PostGIS geography column, `ST_DWithin` for filtering and `ST_Distance` for spheroidal distance. SQLite registers a haversine distance function for local development. Responses expose `distance_method` as `postgis_spheroid` or `spherical_haversine`; the fallback is not identical to a spheroid calculation and does not verify PostGIS execution. PostgreSQL/Docker runtime verification remains outstanding.

## Duplicate suggestions and review

`GET /api/incidents/{id}/duplicate-candidates` uses radius (default 250 m, max 5,000 m), recent creation (`days`, default 30, max 365), and category equality when the source incident is classified. It excludes the source incident and resolved/rejected candidates. An unclassified source searches all categories. Limits/offsets work as in nearby queries.

These are proximity/category suggestions only: no embeddings, language similarity, confidence score or proven duplication is asserted. Previously reviewed pairs may still appear; consult review history. Administrators may review a pair outside the suggestion window using `POST /api/incidents/{id}/duplicate-reviews` with `candidate_id`, `decision` (`confirmed` or `distinct`) and `reason`. Self-links and missing incidents are rejected. `GET` on the same endpoint retrieves paginated review history (array, bounded by limit/offset). Reviews do not merge, delete or change incident status.

## Analytics

`GET /api/analytics/summary` accepts optional timezone-aware `since` and `until`; default window is the last 30 days. Maximum window is 366 days; start must precede end. The window uses incident creation time, inclusive start and exclusive end, normalized to UTC.

When `until` is omitted, the returned upper bound is one microsecond beyond the captured clock tick so a just-created record at that tick is included. Explicit upper bounds remain exclusive.

Returns total records, counts by current status/category/source, and observed daily creation counts. These are current database aggregates, not historical status snapshots, forecasts or AI recommendations. Empty datasets return zero and empty groups. No trends or hotspots are manufactured.

## Remaining boundaries

Work support requests are delivered in the workspace. The app has no external dispatch, email, or SMS integration. Coordinates are validated numerically but are not independently verified against an address. Operational deadlines and inspection findings are user-supplied. PostgreSQL/PostGIS and deployment load testing remain acceptance work.
