# RERA Intelligence

A Maharashtra RERA project verification app. The workflow accepts a registration
number and returns structured project details, provider metadata, checks,
evidence, and a verification-run ID when an enabled provider returns a matching
record.

> **Source notice:** The default mode does not perform an automatic lookup. The
> official MahaRERA website exposes a public search interface, but no documented
> public API was found in the reviewed official materials. The app does not
> scrape undocumented endpoints or silently substitute mock data.

## Architecture

```text
Next.js form
  -> FastAPI POST /api/v1/rera/verify
  -> explicitly selected provider (manual lookup by default)
  -> normalized Pydantic response
  -> Supabase REST client writes project, run, checks, and any evidence
```

The API validates and normalizes input, calls only the explicitly selected
provider, checks that the returned registration number exactly matches the
request, then persists the result. Provider errors, mismatches, and missing
configuration are errors, never successful mock responses.

## Requirements

- Python 3.12 or newer
- [uv](https://docs.astral.sh/uv/)
- Node.js and npm
- A Supabase project for database-backed verification

## Start the backend (Windows PowerShell)

From the repository root:

```powershell
cd apps\api
uv sync
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Set the required Supabase variables in `apps/api/.env`. Provider settings and
their costs are described below. Keep all provider and Supabase keys server-side
and out of source control. The API reads `.env` from the `apps/api` directory.

- Health: <http://127.0.0.1:8000/health>
- Swagger UI: <http://127.0.0.1:8000/docs>
- Database read check: `GET http://127.0.0.1:8000/test-db`

## Start the frontend (a second PowerShell window)

From the repository root:

```powershell
cd apps\web
npm ci
if (-not (Test-Path .env.local)) { Copy-Item .env.example .env.local }
npm run dev
```

Open <http://localhost:3000>. `NEXT_PUBLIC_API_BASE_URL` defaults to
`http://localhost:8000`.

## Supabase setup

1. In the Supabase Dashboard, open the target project and its **SQL Editor**.
2. Review and run [`supabase/migrations/202612070001_initial_schema.sql`](./supabase/migrations/202612070001_initial_schema.sql).
3. Run [`supabase/migrations/202612070002_expand_ipr_rera_project_data.sql`](./supabase/migrations/202612070002_expand_ipr_rera_project_data.sql)
   after the initial schema to add provider fields and state-scoped identity.
4. Run [`supabase/migrations/202612070003_add_ipr_project_address.sql`](./supabase/migrations/202612070003_add_ipr_project_address.sql)
   to add the project address field required by the API.
5. Confirm the four tables exist and Row Level Security is enabled. The
   migration creates no public or authenticated-user access policies.
6. Confirm `rera-documents` and `verification-reports` exist and are private.
   The migration creates them as private when absent; it intentionally leaves
   existing bucket settings unchanged.
7. Add the project URL and server-only secret key to `apps/api/.env`.
8. To enable the protected KYC console and OCR pipeline, also run
   [`supabase/migrations/202612090001_kyc_ocr_consolidated.sql`](./supabase/migrations/202612090001_kyc_ocr_consolidated.sql).
   It creates the KYC records, verification history, audit logs, OCR job
   queue and OCR results tables (RLS-enabled, no client policies) and a
   private `kyc-documents` bucket.

The migration files are not proof that they have been run. The expansion
migrations are required by the verification writes; if a column is missing, the
API returns its name when Supabase supplies it, along with a migration hint and
error code. Apply the specified migration in the target project's SQL Editor,
then retry. No remote Supabase project is accessed by the local setup or
automated tests.

## API

`POST /api/v1/rera/verify`

Request:

```json
{
  "rera_number": "P52100012345",
  "state": "Maharashtra"
}
```

The number is an example fixture input, not a claim about a real project.
Invalid input returns HTTP 422. With the default `RERA_PROVIDER=manual`, the
endpoint returns HTTP 503 with the official MahaRERA search link; it does not
claim a record was verified. An enabled third-party provider may return a
matching record, but its result is not an official government confirmation.
Provider not-found responses return HTTP 404 and do not establish that no
official record exists.

Successful responses contain `verification_run_id`, `status`, `project`,
`provider`, `checks`, `evidence`, `verified_at`, `saved`, and
`official_source_url`. Every provider result must match the requested
registration number before persistence.

## Provider access and costs

Backend settings (in `apps/api/.env`):

- `APP_ENV`: `development`, `test`, or `production` (default:
  `development`).
- `RERA_PROVIDER`: `manual` (default), `india_property_register`, or `mock`.
- Selecting `RERA_PROVIDER=mock` explicitly enables fictional test data in
  development/test environments. It is rejected when `APP_ENV=production`;
  production deployments should set `APP_ENV=production`.
- `INDIA_PROPERTY_REGISTER_API_KEY`: required only when that provider is
  selected. Keep it server-side.
- `RERA_PROVIDER_TIMEOUT_SECONDS`: request timeout from 0 to 30 seconds;
  default is 8. The provider adapter does not retry, avoiding duplicate calls.
- `SUPABASE_URL` and `SUPABASE_SECRET_KEY`.

To fetch real third-party project data, configure these values locally:

```dotenv
APP_ENV=development
RERA_PROVIDER=india_property_register
INDIA_PROPERTY_REGISTER_API_KEY=your_server_side_api_key
```

Replace the placeholder with your key in `apps/api/.env`; do not commit it or
send it in chat. Restart the API after changing the provider or key. Each
successful lookup can incur the provider's published ₹0.40 charge.

The India Property Register endpoint is documented as
`GET /api/v1/rera/project?state=27&reg_no=...`. Its public documentation says a
successful HTTP 200 call costs ₹0.40; errors such as 404 are not billed. The
service is independent, not an official MahaRERA source, and its own terms warn
that records may be incomplete or out of date. Selecting it can make billable
requests; no API key or live request was used for this implementation. Review
its current terms and billing before opting in.

The official site remains the source for manual confirmation:
[MahaRERA project search](https://www.maharera.maharashtra.gov.in/projects-search-result).
The UI opens this link separately, as the site's hyperlink guidance requests.

## Protected users and KYC console

The admin console is available at <http://localhost:3000/login>. Configure the
temporary single-administrator account in `apps/api/.env`:

```dotenv
KYC_ADMIN_EMAIL=admin@example.com
KYC_ADMIN_PASSWORD=use-a-unique-password-of-at-least-12-characters
KYC_SESSION_SECRET=generate-at-least-32-random-characters
```

Generate a session secret with
`python -c "import secrets; print(secrets.token_urlsafe(32))"`.
The server issues an expiring HttpOnly, SameSite=Strict cookie. These values
must remain server-side; do not put them in the frontend environment or source
control. The login limiter is process-local, so production deployments should
also use gateway-level or distributed rate limiting. This is a single
administrator access layer, not a multi-user identity system.

The protected console supports profile management, consent history, private PAN
and photo uploads, short-lived signed document access, photo review, and
verification/audit history. An administrator must attest that the user
explicitly provided each consent before recording it. Uploaded files have a
configured maximum TTL of 24 hours. The API exposes
`POST /api/v1/admin/kyc/cleanup-expired` to remove expired objects and record
cleanup history; schedule this endpoint in the deployment environment. Until
that schedule is configured, access to expired documents is blocked but storage
objects may remain beyond their expiry timestamp. Withdrawing consent removes
the OCR text, fields, and review corrections immediately and blocks signed
access; the private source file remains under the existing retention schedule
unless an administrator deletes it. No storage paths or public document URLs
are returned.

Aadhaar OCR is available only after explicit consent. Aadhaar verification
remains on hold; the PAN adapter deliberately returns `provider_not_configured`
until an authorized provider, documentation, and credentials are supplied.
Photo checks are administrator review only. Neither OCR nor PAN format
validation can produce a verified result.

### Local document OCR

OCR runs in a separate worker process and uses local Tesseract only. It does
not send uploaded documents to an external OCR or AI service. Install
[Tesseract OCR](https://github.com/tesseract-ocr/tesseract) on the API host,
including English language data; Hindi data is used automatically when
installed. Set `TESSERACT_CMD` in `apps/api/.env` only if `tesseract` is not on
the system `PATH`. The upload API can accept images and PAN PDFs; PDF pages
are rasterized locally. PDFs are limited to 10 pages, and images/pages to 25
megapixels.

After applying the OCR migration and configuring Tesseract, start the durable
worker in a separate terminal from `apps\api`:

```powershell
uv run python -m app.services.ocr.worker
```

Keep the worker running alongside FastAPI. It claims queued database jobs,
retries transient failures up to three times, and marks interrupted jobs for
retry when the worker restarts. Deployments should supervise this process
(for example with the platform's process manager). Without the OCR migration
or worker, database setup fails or uploads remain visibly queued; the
application never presents an unavailable OCR result as completed.

OCR text and extracted PAN values are masked before database persistence.
Aadhaar numbers and virtual IDs are fully masked; no full Aadhaar number or
unredacted OCR text is persisted. Source documents are private and access
expires within 24 hours; physical deletion depends on the scheduled cleanup.
Review corrections are stored
separately from machine extraction and do not update the user's profile or
verify identity. The current administrator-only console exposes OCR and
private file access; no end-user auth system exists in this repository. Ensure
the project's legal, consent, retention, and UIDAI compliance requirements are
met before processing real Aadhaar documents.

An image uploaded under PAN/photo that OCR classifies as Aadhaar is immediately
removed from private storage because the corresponding Aadhaar consent was
not recorded. Its OCR text, identifier, and fields are not persisted.

Other endpoints:

- `GET /health` — process health; does not require Supabase.
- `GET /test-db` — harmless one-row read from `rera_projects`; requires
  configured and reachable Supabase.

## Tests and checks

Run from the repository root:

```powershell
cd apps\api
uv run pytest -q
uv run ruff check .
cd ..\web
npm test
npm run lint
npx tsc --noEmit
npm run build
```

Tests use a fake Supabase client and do not require a live project.

## Current scope

The IPR response is retained as raw JSON and mapped into known project fields;
provider-supplied values are not independent official verification. Apply and
verify both database migrations in the Supabase Dashboard before relying on
persistence. The expansion test suite uses documented response shapes and
mocked HTTP/database clients; it does not make billable provider calls.

The database migrations and private storage buckets are prepared locally, but
must be applied/verified in the Supabase Dashboard. Live provider access has
not been enabled or tested. The temporary KYC administrator and optional
provider integrations require local server-side configuration.
