# IPR RERA Data Expansion Report

**Status:** IMPLEMENTED — LOCAL TESTS PASS; REMOTE MIGRATION/LIVE PAYLOAD NOT VERIFIED  
**Reviewed:** 2026-12-07  
**Provider calls made during this change:** None

## Summary

The existing India Property Register request path and bearer authentication
remain unchanged:

```text
GET https://indiapropertyregister.com/api/v1/rera/project
    ?state=27&reg_no={normalized_registration_number}
Authorization: Bearer {INDIA_PROPERTY_REGISTER_API_KEY}
```

The response is now handled in three layers:

1. **Raw response:** the complete JSON object, including unrecognized root and
   nested fields, is returned and stored as JSONB.
2. **Normalized project:** known identity, promoter, dates, location, land,
   size, inventory, filing and source fields use typed optional models.
3. **Verification findings/history:** checks and retrieval/source freshness
   are separate from source-supplied project data; provider failures are
   recorded as runs when persistence is available.

No response field is treated as an independent government verification merely
because it came through IPR. No legal ownership, title validity, safety,
compliance or risk score is inferred.

## Existing implementation and fields discarded

Before this change the provider mapped only `reg_no`, `name`, `promoter`,
`status`, `registered_on`, `completion_date` and `url`. It discarded the rest
of each successful response, including the project ID, authority/type,
address/location, survey numbers, inventory, `other`, `read_on`, `note`, and
future fields. Supabase stored only the small project model and verification
run metadata; the UI showed only a small overview and checks.

The request URL, state code, bearer authorization header, timeout and
no-retry behavior remain intact. The API key remains backend-only.

## Current IPR documentation review

Reviewed the current [IPR API documentation](https://indiapropertyregister.com/api/docs)
and [OpenAPI document](https://indiapropertyregister.com/api/v1/openapi.json).
The docs specify:

- Single project: `GET /api/v1/rera/project` with required `state=27` and
  `reg_no`.
- Project list: `GET /api/v1/rera/projects`, with state/district/city/village/
  pincode filters and pagination. The application continues using the single
  project endpoint for a submitted registration number; it does not make an
  extra list request.
- The single-project description covers promoter, address, survey numbers,
  dates, area, unit inventory where published, promoter court cases and the
  rest of the filing.
- The documented abridged single-project response illustrates `id`, `reg_no`,
  `name`, `address`, `survey_numbers`, `unit_inventory`, `court_cases`,
  `other`, `read_on`, `url` and `note`. Each inventory example includes
  `kind`, `type`, `units`, `booked`, `amin` and `amax`.
- The documented Maharashtra list example illustrates `id`, `reg_no`, `name`,
  `promoter`, `status`, `registered_on`, `completion_date`, `units`,
  `locality`, `district`, `state`, `town`, `village` and `url`.

The single-project docs are abbreviated and do not guarantee that every listed
field is populated for every project or state. The user-provided field
requirements are mapped when returned; absent/null fields remain absent/null
in normalized data and the original response is retained.

### Live response evidence

No live IPR response was captured or requested by the agent for this change.
Therefore **no field is claimed here as observed in an actual Maharashtra
response**. The project owner reports that the existing integration is
successfully fetching project details, but no credentials or captured
responses were inspected. The tests use clearly synthetic fixtures based on
the documented field shape and are not represented as real provider responses.

### Documented fields versus actual Maharashtra availability

| Field group | Documentation evidence | Actual Maharashtra record observed in this change |
|---|---|---|
| ID, registration number, project name, address, survey numbers | Shown in the abridged single-project response. | Not observed; no live response was requested. |
| Promoter, status, registered/completion dates, locality, units, district/state, town/village | Shown in the Maharashtra project-list example; detail endpoint describes promoter and dates. | Not observed; cannot classify any of these as missing in actual records. |
| Start/revised completion, authority/type, pincode, area, unit inventory | Requested by the task; some related detail (dates/area/inventory) is described by IPR, but the reviewed abridged single-project example does not enumerate every key. | Not observed; availability on real Maharashtra records is unknown. |
| `other`, `read_on`, URL and note | `other`, `read_on`, URL and note are illustrated in the single-project example. | Not observed; availability and contents for an actual Maharashtra registration are unknown. |

## Newly supported normalized fields

| Group | Normalized representation |
|---|---|
| Project identity | `provider_project_id`, `rera_number`, `project_name`, `authority`, `project_type`, `registration_status` |
| Promoter | `promoter_name`; all additional promoter/file values in `other` and raw payload |
| Dates | `registration_date`, `start_date`, `completion_date`, `revised_completion_date` |
| Location | `address`, `locality`, `pincode`, typed `district` and `state_metadata`, typed `town`, flexible `village` |
| Land | `survey_numbers` as flexible JSON, preserving original representation |
| Statistics/inventory/cases | `units`, `area_sqm`, typed `unit_inventory` and `court_cases` entries with extra fields retained |
| Filing/source | flexible `other`, `source.read_on`, `source.url`, `source.note`, calculated `data_age_seconds` |
| Full fidelity | `raw_provider_response` retains all response keys, values, nulls and nesting, including unknown future root fields |

Known nested district/state/town and inventory models allow extra keys; village,
survey numbers and `other` use flexible JSON values. Provider response status,
retrieval time, source read time, freshness age, source URL, raw payload and
provider errors are retained separately in verification runs.

## Supabase migration

Added [202612070002_expand_ipr_rera_project_data.sql](../supabase/migrations/202612070002_expand_ipr_rera_project_data.sql).
It is additive apart from replacing the old single-column uniqueness rule with
the requested state-scoped identity:

- Adds `state_lgd` and generated `normalized_rera_number`; existing project rows
  are backfilled to Maharashtra LGD 27.
- Replaces uniqueness on registration number alone with a unique index on
  `(state_lgd, normalized_rera_number)`.
- Adds provider project ID, authority/type, location, dates, counts/area,
  survey numbers, inventory, court cases, town/village/district/state metadata,
  `other_data`, source URL/read timestamp/note and complete raw-response JSONB
  to projects.
- Adds source status, retrieval/freshness, provider error and raw-response
  columns to runs. `project_id` becomes nullable so provider failures can be
  recorded without inventing a project row.
- Keeps each verification run as an immutable record; repeated success updates
  the current project by the composite identity and appends a run.
- Adds indexes for project identity, provider project ID, source-read time,
  district JSON and verification history.

The migration has **not** been run against the user's Supabase project.
Review/apply it after the initial migration and confirm the generated-column
conflict target works with the deployed PostgREST version before production use.

Follow-up verification found that this migration initially omitted the
normalized project's `address` column even though the service writes it. The
additive fix is [202612070003_add_ipr_project_address.sql](../supabase/migrations/202612070003_add_ipr_project_address.sql).
The API now identifies a missing column from standard PostgREST/PostgreSQL error
messages where possible and recommends that follow-up migration for `address`.

## Frontend improvements

The result view now separates:

- Project overview and promoter.
- Registration dates.
- Location and land information.
- Project statistics and unit inventory.
- IPR-linked promoter court records, shown without legal conclusions.
- Expandable additional filing, nested unknown data and technical raw JSON.
- Provider/source metadata, source read/retrieval timestamps and data age.
- Verification findings and recent verification history.

Optional values are not fabricated. Missing values use “Not available in
source”; empty land/additional filing sections are omitted. An empty inventory
is explicitly identified as unavailable. External source links require HTTPS.
Provider data is labeled as provider-supplied and not independently verified;
the official MahaRERA search remains a separate confirmation link.

## Tests and results

- Backend: **19 tests passed**; Ruff lint passed.
- Frontend component tests: **2 passed**, covering missing optional data and
  readable display of unknown additional filing fields.
- Frontend ESLint and TypeScript checks passed.
- Production build passed.
- Tests cover documented-shape mapping, nested district/state and unknown
  nested fields, partial/null data, missing completion/inventory, raw response
  persistence, composite upsert behavior, appended verification history and
  provider-error history.
- All provider HTTP responses and Supabase operations in tests are mocked.
  No paid API request or live Supabase operation was performed.

## Sanitized documented-shape example

This is an illustrative schema excerpt based on the published API documentation,
**not a captured real API response**:

```json
{
  "id": "<provider project id>",
  "reg_no": "<registration number>",
  "name": "<project name>",
  "promoter": "<as supplied>",
  "status": "<as supplied>",
  "registered_on": "<date or null>",
  "start_date": "<date or null>",
  "completion_date": "<date or null>",
  "revised_completion": "<date or null>",
  "address": "<as supplied or null>",
  "locality": "<as supplied or null>",
  "pincode": "<as supplied or null>",
  "district": {"lgd": "<LGD code>", "name": "<district name>"},
  "state": {"lgd": 27, "name": "Maharashtra"},
  "town": {
    "code": "<town code>",
    "name": "<town name>",
    "basis": "<placement basis>",
    "url": "<provider URL>"
  },
  "village": null,
  "survey_numbers": "<original source representation>",
  "units": null,
  "area_sqm": null,
  "unit_inventory": [
    {
      "kind": "<unit kind>",
      "type": "<unit type>",
      "units": "<count>",
      "booked": "<count>",
      "amin": "<area lower bound>",
      "amax": "<area upper bound>",
      "<unknown future key>": "<preserved>"
    }
  ],
  "other": {"<all nested filing keys>": "<preserved>"},
  "read_on": "<source read date>",
  "url": "<source record URL>",
  "note": "<source note>",
  "<unknown future root key>": "<preserved>"
}
```

## Remaining limitations

1. Live Maharashtra response contents and field coverage remain unverified in
   this work. The normalized model supports the requested keys, but this report
   cannot state which are populated in actual records.
2. The schema migration must be applied and tested against the configured
   Supabase/PostgREST deployment.
3. The IPR API documents prepaid billing; successful calls may be charged.
   The integration still performs one lookup per verification and no retries.
4. The project-list endpoint is documented but not used by the single-number
   verification workflow.
5. Unknown response values are available in raw technical JSON and persisted
   JSONB. Only known normalized fields receive the tailored primary UI
   presentation.
6. IPR is an independent provider; its output is not equivalent to direct
   official MahaRERA confirmation.
