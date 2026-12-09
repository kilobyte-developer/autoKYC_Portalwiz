# KYC & Document OCR — Documentation

This document describes the KYC (Know Your Customer) console and its
document OCR pipeline: what it does, how it is set up, how it works
internally, and how to operate and troubleshoot it. It is independent of
this repository's RERA project-verification feature, which has its own
tables, storage buckets, and API routes and is not covered here.

## 1. What this feature does

The KYC console lets an administrator:

- Create and manage user profiles (`individual`, `business`, `agent`,
  `promoter`, `other`).
- Record and withdraw explicit consent per document type (`aadhaar`, `pan`,
  `photo`) before any upload or verification action is allowed.
- Upload Aadhaar, PAN, or photo documents (image or PDF) for a user.
- Automatically run OCR on uploaded Aadhaar/PAN documents to extract
  structured fields (name, date of birth, PAN number, etc.), with sensitive
  numbers (Aadhaar number, PAN number) masked before anything is stored.
- Review, correct, and approve OCR results.
- Search across a user's documents by extracted text.
- View a full audit/history trail of consent, upload, verification, and
  review actions.
- Preview a document briefly via a short-lived signed URL.

OCR runs entirely locally using Tesseract OCR. No uploaded document or
extracted text is ever sent to an external OCR, AI, or cloud vision service.

## 2. Architecture

```
Next.js admin console (apps/web)
  -> FastAPI backend (apps/api)
       -> Supabase Postgres (kyc_* and document_ocr_* tables)
       -> Supabase Storage (private "kyc-documents" bucket)
       -> OCR worker process (separate long-running process)
            -> local Tesseract OCR binary
```

- **Frontend** (`apps/web`): Next.js admin console. No direct Supabase
  access — everything goes through the FastAPI backend.
- **Backend API** (`apps/api`): FastAPI service exposing the KYC/OCR
  endpoints (see section 5). Validates uploads, writes to Supabase, and
  enqueues OCR jobs.
- **Database**: Supabase Postgres. Schema is defined in
  `supabase/migrations/202612090001_kyc_ocr_consolidated.sql`.
- **Storage**: a single private Supabase Storage bucket, `kyc-documents`
  (50MB limit; accepts `image/jpeg`, `image/png`, `image/webp`,
  `application/pdf`). Files are stored at
  `{user_id}/{document_type}/{document_id}.{ext}`.
- **OCR worker**: a separate Python process
  (`apps/api/app/services/ocr/worker.py`) that polls a job queue table,
  downloads the document from storage, runs it through Tesseract, and
  writes the result back. It must be running continuously, alongside the
  API, for OCR to happen — uploading a document does not run OCR inline.

### Data model

| Table | Purpose |
|---|---|
| `kyc_users` | One row per applicant/customer. |
| `kyc_cases` | One row per user, aggregating overall/aadhaar/pan/photo status. Kept in sync automatically via database triggers. |
| `kyc_documents` | One row per uploaded file: type, storage location, upload/OCR status, expiry. |
| `kyc_verification_attempts` | History of verification attempts per document type. |
| `kyc_consents` | Consent given/withdrawn history per user and document type. |
| `kyc_audit_logs` | Administrator action audit trail. |
| `document_ocr_jobs` | OCR job queue: one row per document, claimed and retried by the worker (up to 3 attempts). |
| `document_ocr_results` | OCR output: redacted extracted text, structured fields, confidence scores, review status. Includes a full-text search index. |

All KYC/OCR tables have Row Level Security enabled with no client-facing
policies — only the backend, using the Supabase service-role/secret key,
can read or write them. Access control is enforced in the FastAPI layer
(admin session + consent checks), not via Postgres RLS policies.

## 3. Setup

### Prerequisites

- Python 3.12+ and [uv](https://docs.astral.sh/uv/)
- Node.js and npm
- A Supabase project
- [Tesseract OCR](https://github.com/tesseract-ocr/tesseract) installed
  locally, with English language data (Hindi data is picked up
  automatically if installed)

### Database

1. Open the Supabase project's SQL Editor.
2. Run `supabase/migrations/202612070001_initial_schema.sql` (RERA schema —
   required even if only using KYC, as both features share the same
   project).
3. Run `supabase/migrations/202612090001_kyc_ocr_consolidated.sql`. This
   creates every `kyc_*` / `document_ocr_*` table and the private
   `kyc-documents` storage bucket.
4. Confirm both buckets (`rera-documents`, `verification-reports`) and
   `kyc-documents` exist and are private, and that RLS is enabled on all
   tables.

Re-running `202612090001_kyc_ocr_consolidated.sql` is safe to do again later
(e.g. after a schema change) but will **drop and recreate** all KYC/OCR
tables, deleting any existing KYC data. It never touches RERA data.

### Backend configuration (`apps/api/.env`)

```dotenv
SUPABASE_URL=https://<project>.supabase.co
SUPABASE_SECRET_KEY=<service-role / secret key>

KYC_ADMIN_EMAIL=admin@example.com
KYC_ADMIN_PASSWORD=<strong password, 12+ chars>
KYC_SESSION_SECRET=<32+ random characters, e.g. via `python -c "import secrets; print(secrets.token_urlsafe(32))"`>

TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe
```

Notes:
- `SUPABASE_SECRET_KEY` must be the service-role/secret key, not the
  anon/publishable key — it needs full read/write access to storage and
  tables with no client policies.
- Only set `TESSERACT_CMD` if `tesseract` is not already on the system
  `PATH`. **Do not wrap the value in double quotes** — `.env` parsing treats
  `\t` inside double quotes as a tab-character escape, which silently
  corrupts a Windows path like `...\tesseract.exe`. Leave it unquoted.
- Other tunables: `KYC_DOCUMENT_RETENTION_HOURS` (default 24, max 24),
  `KYC_MAX_UPLOAD_BYTES`, `KYC_STORAGE_BUCKET` (default `kyc-documents`).

### Running it

Three processes run independently and must all be up for the full flow to
work:

```powershell
# 1. Backend API
cd apps\api
uv sync
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# 2. OCR worker (separate terminal — required for OCR to actually run)
cd apps\api
uv run python -m app.services.ocr.worker

# 3. Frontend (separate terminal)
cd apps\web
npm ci
npm run dev
```

- Admin console: <http://localhost:3000/login>
- API health check: <http://127.0.0.1:8000/health>
- API docs (Swagger): <http://127.0.0.1:8000/docs>

The OCR worker caches configuration at startup, so it must be restarted
whenever `apps/api/.env` changes.

## 4. Using the console

1. Log in at `/login` with the configured admin credentials.
2. Create or open a user.
3. Under **Consent & verification**, tick the attestation checkbox and
   click **Record consent** for the document type you intend to upload
   (`aadhaar`, `pan`, or `photo`). The file upload control for that type
   stays disabled until consent is recorded — this is intentional, not a
   bug.
4. Under **Documents**, choose a file for the consented type. On success,
   the document is uploaded and an OCR job is queued automatically.
5. The document's status will move through `queued` → `processing` →
   `completed` (or `failed`) as the worker processes it; the page polls for
   updates automatically.
6. Once completed, extracted fields and redacted text are shown for review.
   An administrator can correct fields and mark the result reviewed.
7. Uploaded files expire (become inaccessible) after
   `KYC_DOCUMENT_RETENTION_HOURS` (default 24h). Physical deletion of
   expired files requires periodically calling
   `POST /api/v1/admin/kyc/cleanup-expired` — this is not scheduled
   automatically and should be wired into a deployment's job scheduler.

## 5. API reference (KYC/OCR)

All endpoints below require an authenticated admin session except
`POST /api/v1/auth/login`.

| Method & path | Purpose |
|---|---|
| `POST /api/v1/auth/login` | Admin login, issues session cookie. |
| `GET /api/v1/users` | List users. |
| `POST /api/v1/users` | Create a user. |
| `GET /api/v1/users/{id}` | Get a user. |
| `PATCH /api/v1/users/{id}` | Update a user. |
| `GET /api/v1/users/{id}/kyc` | Full KYC overview: case status, consents, documents. |
| `POST /api/v1/users/{id}/consents` | Record or withdraw consent for a document type. |
| `POST /api/v1/users/{id}/documents/{type}` | Upload a document (`type` = `aadhaar`/`pan`/`photo`). Requires active consent for that type. Queues an OCR job automatically. |
| `GET /api/v1/users/{id}/documents/search` | Full-text search over a user's OCR'd document text. |
| `GET /api/v1/users/{id}/documents/{document_id}/ocr` | Fetch OCR result/status for a document. |
| `POST /api/v1/users/{id}/documents/{document_id}/ocr/retry` | Retry OCR for a document. |
| `PATCH /api/v1/users/{id}/documents/{document_id}/ocr/review` | Save reviewed/corrected fields. |
| `DELETE /api/v1/users/{id}/documents/{document_id}` | Delete a document (storage + OCR data). |
| `POST /api/v1/users/{id}/verify/{type}` | Record a verification attempt/outcome. |
| `POST /api/v1/users/{id}/photo-review` | Manual photo review decision. |
| `GET /api/v1/users/{id}/documents/{document_id}/signed-url` | Short-lived (60s) signed URL to preview a document. |
| `GET /api/v1/users/{id}/history` | Audit/history log for a user. |
| `POST /api/v1/admin/kyc/cleanup-expired` | Purge expired documents/storage objects. Intended to be scheduled. |

## 6. Security and compliance notes

- No real Aadhaar/PAN number is ever persisted — Aadhaar numbers, Aadhaar
  VIDs, and PAN numbers are masked before being written to the database,
  and raw OCR text is redacted the same way.
- Aadhaar and PAN verification against an official government API is **not
  implemented** — these document types currently only go through local OCR
  extraction plus administrator manual review. Photo checks are
  administrator review only. Neither OCR nor PAN format validation
  constitutes a verified identity result.
- An image uploaded under a non-Aadhaar type (e.g. `pan` or `photo`) that
  OCR classifies as an Aadhaar card is automatically deleted from storage,
  since Aadhaar consent was not recorded for it.
- Withdrawing consent immediately deletes the associated OCR text, fields,
  and review data, and blocks further signed access to the source file; the
  source file itself remains subject to the normal retention/cleanup
  schedule.
- This is a single-administrator access layer (one shared login), not a
  multi-user identity or authorization system. Production deployments
  should add gateway-level or distributed rate limiting on top of the
  process-local login limiter.

## 7. Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| File upload control is greyed out / clicking it does nothing | No active consent recorded for that document type yet | Tick the attestation checkbox and click **Record consent** for that type first. |
| Upload returns `404` | The `user_id` in the URL no longer exists (e.g. after the KYC tables were reset) | Navigate to the current user list and open a user that currently exists; don't use a stale/bookmarked user URL. |
| Upload intermittently returns `503` with a database error | A tight timing check on the document's expiry window can be sensitive to clock differences between the API host and the database | Confirm you're on the current schema (`202612090001_kyc_ocr_consolidated.sql`), which allows a small tolerance for this. |
| Upload succeeds but OCR never completes, or always fails | The OCR worker process isn't running, or Tesseract isn't installed/reachable | Confirm `uv run python -m app.services.ocr.worker` is running in its own terminal. Check `document_ocr_jobs.last_error` for the specific error (e.g. `TesseractNotFoundError`). |
| OCR fails with `TesseractNotFoundError` even though Tesseract is installed | `TESSERACT_CMD` in `apps/api/.env` is wrapped in double quotes, which can corrupt a Windows path (`\t` is read as a tab character) | Set `TESSERACT_CMD` without surrounding quotes, restart the worker. |
| A document is stuck permanently at `ocr_status = failed` | The job already used its 3 retry attempts before the underlying issue (e.g. Tesseract path) was fixed | Call `POST /api/v1/users/{id}/documents/{document_id}/ocr/retry`, or re-upload the document. |
