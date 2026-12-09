# RERA Intelligence Project Setup Report

**Report date:** 2026-12-07  
**Overall status:** PARTIALLY READY — MANUAL ACTION REQUIRED

## A. Repository audit

| Area | Audit result |
|---|---|
| Frontend | Next.js App Router, TypeScript, and Tailwind were present; the home page was still the default starter screen. |
| Backend | FastAPI health code and a draft database-read route existed. The main module imported `app.routes.testdb`, but the actual file was `test_db.py`, so startup was broken. |
| Supabase configuration | A client was constructed eagerly at import time and raised when credentials were absent. Configuration expected `apps/api/.env`. |
| Python setup | `pyproject.toml` initially required Python 3.13+, included Alembic, and used a Supabase 3.0 prerelease dependency. |
| Database schema | No Supabase migration or table definitions existed in the repository. No remote database was inspected or modified. |
| Tests and provider | No backend test suite, provider abstraction, normalized RERA models, or verification service existed. |
| Documentation | The root README and setup report did not exist. The frontend README contained only generic Next.js starter instructions. |
| Secrets and ignore rules | `.gitignore` already ignored `.env` files. Ignored files exist at `apps/api/app/.env` and `apps/web/.env`; their contents were not read or changed. The API configuration reads `apps/api/.env`, not `apps/api/app/.env`. |

## B. Work completed

- `apps/api/app/main.py`: fixed route registration, retained `/health`, configured local CORS, added API exception responses, and mounted the verification API.
- `apps/api/app/core/config.py`, `apps/api/app/core/supabase.py`: added backend-directory Pydantic Settings, lazy Supabase initialization, and clear configuration/persistence errors.
- `apps/api/app/routes/test_db.py`: retained the harmless `rera_projects` read at `GET /test-db`, using the lazy client.
- `apps/api/app/routes/rera.py`: added `POST /api/v1/rera/verify`.
- `apps/api/app/schemas/rera.py`: added request, project, provider, check, evidence, and response schemas.
- `apps/api/app/providers/base.py`, `apps/api/app/providers/mock.py`: added a provider interface and a clearly labelled fictional fixture. It does not claim to be an official record and returns no official evidence.
- `apps/api/app/services/verification.py`: normalizes provider output into a response and persists the project, run, checks, and any provider evidence through Supabase.
- `apps/api/app/tests/test_verification.py`: added focused health, validation, mock provider, service, endpoint, and missing-configuration tests.
- `apps/api/pyproject.toml`, `apps/api/uv.lock`: set Python support to 3.12+, moved to the stable Supabase SDK, constrained HTTPX to a compatible range, removed unused Alembic/SQLAlchemy dependencies, and configured pytest discovery.
- `apps/api/.env.example`, `apps/web/.env.example`: documented the required environment variable names and local frontend API default; these contain no secret values.
- `supabase/migrations/202612070001_initial_schema.sql`: added the initial four-table schema, indexes, constraints, timestamp trigger, RLS enablement, and private-by-default storage bucket inserts.
- `apps/web/app/page.tsx`, `apps/web/app/globals.css`, `apps/web/app/layout.tsx`: replaced the starter screen with a responsive verification form, loading/error states, structured result/check/evidence display, and product metadata.
- `apps/web/README.md`, `README.md`: replaced starter guidance and documented Windows PowerShell setup, API usage, database setup, and mock-data limitations.
- `docs/PROJECT_SETUP_REPORT.md`: this handoff report.

## C. Current architecture

1. The Next.js form sends the registration number and state to FastAPI.
2. FastAPI validates and normalizes input, then calls the provider interface.
3. The current mock provider returns explicitly fictional project data and checks.
4. The verification service writes the project, verification run, and individual checks to Supabase, plus evidence if a provider supplies it.
5. FastAPI returns the structured response only after the writes complete. Missing credentials or database errors produce HTTP 503; they are not reported as successful saves.

The application starts without Supabase configured, so `/health` and Swagger remain available. Database-backed routes require a configured and reachable Supabase project.

## D. Database status

- **Migration tables:** `rera_projects`, `verification_runs`, `verification_checks`, and `verification_evidence`.
- **Schema features:** UUID keys, registration identifiers, state/project/promoter fields, registration and completion dates, provider/mock metadata, run history, individual checks, evidence URL and retrieval/publication timestamps, optional document storage path, timestamps, indexes, foreign keys, and constraints.
- **RLS:** enabled for all four application tables. No permissive public or authenticated-user policies are created. The backend secret key must remain server-side; Supabase secret/service keys can bypass RLS.
- **Storage:** the migration inserts `rera-documents` and `verification-reports` as private when they do not already exist. Existing bucket settings are deliberately left unchanged. Confirm both buckets are private in the dashboard.
- **Execution status:** migration is present locally only. It has not been applied or verified against a Supabase project. No remote schema or bucket changes were made.

## E. Environment configuration

Required variable names only:

- `SUPABASE_URL`
- `SUPABASE_SECRET_KEY`
- `NEXT_PUBLIC_API_BASE_URL`

The backend reads `apps/api/.env`; the frontend reads its Next.js environment configuration and defaults to `http://localhost:8000` to keep the administrator cookie same-site with the default `http://localhost:3000` frontend. Existing ignored `.env` file contents were not inspected, copied, or altered.

## F. API endpoints

### `GET /health`

Returns process health and does not require Supabase.

### `GET /test-db`

Performs a one-row `id` read from `rera_projects`. Returns `connected: true` when available; returns HTTP 503 with a clear message if configuration or database access fails.

### `POST /api/v1/rera/verify`

Request:

```json
{
  "rera_number": "P52100012345",
  "state": "Maharashtra"
}
```

The sample number is mock input only and is not asserted to belong to a real project. Invalid input returns HTTP 422. Missing Supabase configuration or persistence failure returns HTTP 503.

Successful responses contain:

```json
{
  "verification_run_id": "UUID",
  "status": "mock_data",
  "project": {
    "rera_number": "P52100012345",
    "state": "Maharashtra",
    "project_name": "Sample fictional residential project",
    "promoter_name": "Example Promoter (fictional)",
    "registration_date": "2024-01-15",
    "completion_date": "2027-12-31",
    "registration_status": "fictional"
  },
  "provider": {
    "name": "mock-fixture",
    "is_mock": true,
    "source_description": "Fictional test data only; this is not a government record or official source."
  },
  "checks": [
    {
      "check_name": "registration_number_format",
      "passed": true,
      "details": "Input matches the accepted registration-number format."
    },
    {
      "check_name": "official_record_verified",
      "passed": false,
      "details": "A mock provider cannot verify an official RERA record."
    }
  ],
  "evidence": [],
  "verified_at": "UTC timestamp",
  "saved": true
}
```

The project name, promoter, dates, and status above are fictional fixture values. The response explicitly indicates mock data and does not represent official verification.

## G. Test results

Final validation results:

| Command | Result |
|---|---|
| `uv lock --check` | Passed |
| `uv run pytest -q` | Passed — 7 tests |
| `uv run ruff check .` | Passed |
| `npm run lint` | Passed |
| `npx tsc --noEmit` | Passed |
| `npm run build` | Passed. Next.js emitted a warning about an unrelated parent-directory `pnpm-lock.yaml`; the production build completed successfully. |

Tests use a fake Supabase client and do not require a live project.

## H. Manual actions required

### Configure and start the backend (Windows PowerShell)

From the repository root:

```powershell
cd apps\api
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
uv sync
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Enter the Supabase URL and server-only secret in the local `apps/api/.env`. Do not paste credentials into source files, frontend configuration, logs, or this report. If the existing `apps/api/app/.env` is where credentials were previously entered, transfer them to the expected backend `.env` yourself; that existing file was left untouched.

To enable the administrator console, also configure `KYC_ADMIN_EMAIL`,
`KYC_ADMIN_PASSWORD`, and a random `KYC_SESSION_SECRET` in this server-only
file. The frontend default uses `http://localhost:8000` so its
`SameSite=Strict` session cookie is same-site with the default frontend origin.

### Apply and verify Supabase setup

1. Open the intended Supabase project and navigate to **SQL Editor**.
2. Review and run `supabase/migrations/202612070001_initial_schema.sql`.
3. Review and run `supabase/migrations/202612090001_kyc_ocr_consolidated.sql` to enable the KYC console and OCR pipeline.
4. Confirm all tables exist and RLS is enabled on each; the migrations create no public or authenticated-user policies.
5. Confirm the RERA buckets and private `kyc-documents` bucket exist.
6. Start the API and check `http://127.0.0.1:8000/health`, `/docs`, and `/test-db`. Submit a test verification only after the database check succeeds.

### Start the frontend (second PowerShell window)

From the repository root:

```powershell
cd apps\web
if (-not (Test-Path .env.local)) { Copy-Item .env.example .env.local }
npm ci
npm run dev
```

Open `http://localhost:3000`. The complete local setup is also documented in the root `README.md`.

## I. Remaining work

1. Apply both migrations to the intended Supabase project, verify RLS and private buckets, and configure local backend credentials.
2. Run live database smoke tests after manual setup; automated tests intentionally do not contact Supabase.
3. Configure a deployment schedule to invoke `POST /api/v1/admin/kyc/cleanup-expired`; expired objects are denied signed access but remain in private storage until cleanup runs.
4. The implemented KYC authentication is a temporary single-admin account, not a multi-user identity system. Use distributed rate limiting and a full identity provider before broader production deployment.
5. Aadhaar verification remains on hold; PAN verification remains provider-not-configured until an authorized integration and credentials are available. Do not scrape or bypass CAPTCHA, authentication, or anti-bot controls.
6. Implement document processing and LLM assistance only in later phases.

## J. Current project status

**PARTIALLY READY — MANUAL ACTION REQUIRED**

The RERA and protected KYC code, migrations, docs, and automated tests are present locally. Supabase provisioning, migration execution, administrator configuration, and live database checks remain manual and unverified.

## K. Next recommended development task

Apply and verify both Supabase migrations and private buckets, configure the local backend and administrator environment, schedule expired-document cleanup, and run live `/test-db`, RERA, and KYC smoke tests.
