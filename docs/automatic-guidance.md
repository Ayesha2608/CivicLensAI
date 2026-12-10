# Automatic guidance and PDF fallback

Set CIVICLENS_AUTOMATIC_GUIDANCE=true on the backend to enable live search
before the assessment reads the indexed library. The search sends a category
and jurisdiction to the configured Groq search model, not the report or its
attachments. Only official allowlisted HTTPS sources can be fetched. The
assessment checks relevance and verifies exact quotations against stored,
versioned text. Automatic imports require an existing admin account as the
installation's steward and have a distinct audit action.

When live search times out, returns no source, or returns evidence that does
not support an assessment, CivicLens opens relevant PDFs in GUIDANCE_PDF_DIR.
It downloads uncached curated originals on demand and uses the persistent
cache for future reads. Page numbers are PDF viewer page numbers. The index
stores the publisher, source link, page and revision. An inactive snapshot
stays inactive. Missing or unusable guidance retains the inspection-only path.

For production, set GUIDANCE_PDF_DIR to a writable directory on the backend's
persistent volume. Run python -m app.ai.automatic_guidance from the backend
environment to prefill the directory on a connected host before enabling the
feature. This reports any failed downloads. The application can read the same
cached PDFs without contacting their publishers during an assessment.

The initial catalog covers NHA pavement and bridge inspection, NDMA flooding
context, Islamabad solid waste collection, and NEECA street lighting product
references. Islamabad waste applies to Islamabad. The lighting catalog gives
product context, not repair advice, and the NHA documents do not establish
municipal asset ownership. Expand the catalog by adding official PDFs with
publisher, verified pages, category and jurisdiction. Coverage varies by issue
and locality.

When no applicable local or national guidance supports an assessment, the
workflow can evaluate indexed PDFs from another jurisdiction. It labels
transferable inspection practices as general references and retains the source
jurisdiction on each citation. Those references cannot establish incident
priority or authorize repairs. Local rules, service commitments, deadlines, and
agency ownership require independently applicable evidence.
