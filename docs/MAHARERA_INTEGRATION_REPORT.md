# MahaRERA Integration Report

**Status:** PARTIALLY READY — LIVE PROVIDER ACCESS REQUIRED  
**Scope:** Public-source review and safe provider-selection implementation  
**Live provider calls:** None. No credentials were used, and no paid request was made.
**Provider choice:** India Property Register was authorized for this project;
no API key was provided to the agent or used in a request.

## Summary

The official MahaRERA site provides a public project search interface, but the
official materials reviewed did not document a public API for automated
registration lookup. The application therefore defaults to manual official
lookup and returns an explicit unavailable response rather than presenting
fictional data as a real record.

An optional India Property Register adapter is implemented against its
documented Maharashtra project endpoint. It is not enabled by default and has
not been tested against a live record. It is an independent commercial source,
not MahaRERA; its result must not be described as official verification.

No evidence currently supports claiming that a real MahaRERA registration was
verified end to end.

## Source review

| Source | Publicly documented capability | Limitations and decision |
|---|---|---|
| [Official MahaRERA project search](https://www.maharera.maharashtra.gov.in/projects-search-result) | Search by project name or registration number, with filters and links to project details and documents. The official site advises users to verify with the concerned department. | No documented public API was found in the reviewed official pages. The search interface is linked for manual confirmation; no undocumented endpoint or scraping is used. A browser search attempt was inconclusive and is not treated as a registration result. |
| [India Property Register API docs](https://indiapropertyregister.com/api/docs) and [OpenAPI spec](https://indiapropertyregister.com/api/v1/openapi.json) | Documents `GET /api/v1/rera/project?state=27&reg_no=...`, bearer-key authentication, and a response containing registration number, name, promoter, status, dates, source URL, and `read_on` metadata. | Independent provider, not an official source; its documentation disclaims guaranteed accuracy, completeness, and currentness. Published pricing is ₹0.40 per HTTP 200 response; documentation says 404 and other errors are not billed. The optional adapter is implemented but has not been live-tested. |
| [Surepass](https://surepass.io/) | Marketing material advertises RERA verification and Maharashtra coverage. | Public materials reviewed did not provide a complete request/response contract, pricing, or source-provenance method. Access is sales/API-key gated. Not integrated. |
| [Emver RERA docs](https://app.emver.io/docs/rera-verification) | Documents a sandbox `POST /api/sandbox/v1/rera-verification`, bearer authentication, request fields, and response fields for registration, promoter, validity, and status. | Public docs do not confirm Maharashtra support. Production access uses separate enablement and contracted billing; sandbox output is not evidence of live source access. Not integrated. |
| [ReraData](https://reradata.com/) | Marketing material claims Maharashtra RERA coverage and offers structured datasets/custom API feeds. | Detailed production schema, pricing, and source-validation process were not public in the material reviewed. Claims are not independently verified. Not integrated. |

## Code changes

- `RERA_PROVIDER=manual` is the default. It returns HTTP 503 with the official
  search link and does not create a project/run or return a mock response.
- `RERA_PROVIDER=india_property_register` selects the documented provider
  adapter, requiring a server-side `INDIA_PROPERTY_REGISTER_API_KEY`.
- A provider response is rejected before persistence if its registration
  number does not match the normalized request.
- Provider not-found results return HTTP 404 with a caveat: absence from an
  independent provider does not prove absence from MahaRERA.
- Provider timeouts, refused requests, malformed responses, and configuration
  failures remain explicit errors. The adapter has a bounded timeout and does
  not retry, avoiding duplicate billable calls.
- The result UI labels non-mock data as third-party data and links to the
  official register for a separate manual confirmation.
- Selecting `RERA_PROVIDER=mock` explicitly enables mock data outside
  production. It is rejected when `APP_ENV=production`.

No database migration was necessary: provider errors are not persisted, and
successful results use the existing project, run, check, and evidence tables.
No live Supabase project was accessed or changed.

## Configuration and cost warning

The optional adapter is not enabled by default. To use it, an operator must
review the provider's current terms and billing, obtain an API key, then set
`RERA_PROVIDER=india_property_register` and
`INDIA_PROPERTY_REGISTER_API_KEY` in the server-only `apps/api/.env`.

Each successful HTTP 200 call may incur ₹0.40 according to the provider's
published documentation. The adapter does not retry, but a user-submitted
verification request can still incur that charge. Do not enable it without
authorization from the account owner.

## Verification performed

- Automated tests use mocked HTTP responses only; they do not call a live
  provider or incur charges.
- Tests cover manual/default mode, mock gating, provider response mapping,
  provider not-found semantics, and registration-number mismatch before writes.
- No live provider response, official record comparison, API credential, paid
  request, or Supabase persistence was tested.
- The official search UI attempt was inconclusive, so no registration number
  from that attempt is reported as valid or invalid.

## Required before claiming live verification

1. Review the provider's current licensing, billing, and data-retention terms.
2. Set `RERA_PROVIDER=india_property_register` and configure
   `INDIA_PROPERTY_REGISTER_API_KEY` in `apps/api/.env`; do not share the key in
   source control or chat.
3. Use an independently confirmed MahaRERA registration number and compare the
   provider response and source link against the official record.
4. Record the provider's returned fields and retrieval timestamp, then test
   Supabase persistence only after the migration and credentials are confirmed.
5. If official-only verification is required, obtain written MahaRERA guidance
   or an authorized documented integration; do not automate the public UI or
   undocumented endpoints.
