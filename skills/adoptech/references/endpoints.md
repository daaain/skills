# Adoptech API endpoint reference

Condensed from Adoptech's public OpenAPI spec (<https://api.portal.adoptech.co.uk/docs/v1/swagger.json>). Consult it for full response schemas.

All list endpoints take `page` (from 1) and `per_page` (1–100, default 50) and return
`{"data": [...], "meta": {"page", "per_page", "total_pages", "total_entries"}}`.
Single-record endpoints return `{"data": {...}}`. `/me` is unwrapped.

## Read endpoints

| Endpoint | Scope | Filters | Notes |
|----------|-------|---------|-------|
| `GET /me` | `basic:read` | – | Key name, scopes, expiry, and your organisation (`vendor`) |
| `GET /people` | `people:read` | `status` (created, invited, active, deleted), `employment_status` (pending, current, leaving, left) | Leavers and deleted people hidden unless asked for |
| `GET /frameworks` · `/frameworks/{id}` | `compliance:read` | – | Progress for controls, checks and tests (`progress` is 0–1) |
| `GET /controls` | `compliance:read` | `framework_id`, `status`, `owner_id`, `applicable` | Ordered by next review date, latest first |
| `GET /checks` | `compliance:read` | `framework_id`, `control_id`, `status`, `owner_id`, `overdue`, `applicable` | Ordered by name, Z to A. Has `control_ids`, `due_date`, `recurring` |
| `GET /tests` · `/tests/{id}` | `compliance:read` | `framework_id`, `check_id`, `status`, `kind` (manual, automatic), `owner_id`, `overdue`, `applicable` | Has `check_ids`, `frequency`, `next_run_after`, `latest_result` |
| `GET /actions` · `/actions/{id}` | `actions:read` | `status` (pending, completed), `owner_id`, `control_id`, `risk_id` | Soonest due first |
| `GET /risks` · `/risks/{id}` | `risks:read` | `status` (review_pending, approved), `owner_id`, `category_id` | `inherent`/`residual` ratings: likelihood × consequence = score |
| `GET /risk_categories` | `risks:read` | – | Adoptech's plus your `custom` ones |
| `GET /policies` · `/policies/{id}` | `policies:read` | `status`, `live`, `history`, `archived`, `owner_id` | A policy can appear twice (live + pending version) |
| `GET /policies/{policy_id}/read_requests` | `policies:read` | `status` (outstanding, current, expired) | Only for a live, unarchived version. Ordered by email |
| `GET /documents` · `/documents/{id}` | `documents:read` | `document_type`, `status`, `live`, `history`, `archived`, `owner_id` | Non-policy documents. Metadata only, no file contents |
| `GET /vendors` · `/vendors/{id}` | `vendors:read` | `status` (active, inactive), `owner_id`, `category_id`, `review_before`, `review_after` (YYYY-MM-DD, inclusive) | Your third-party supplier register |

Compliance `status` values for controls, checks and tests: `pending`, `compliant`, `failed`.

Policy and document `status`: `approval` (awaiting approval), `attestation` (people asked to read it),
`complete` (published), `rejected`. `archived=true` needs `history=true` or you get 422.

Policy read request `status` in responses: `requested`, `overdue`, `current`, `expired`.
The `outstanding` filter returns `requested` plus `overdue`.

## Write endpoints

> From the spec, except where marked **Live-tested**. So far `PATCH /risks/{id}` and `POST /actions` have been tested.

All writes act **as the person who created the API key**, exactly as if they had done it in the portal.

### Actions (`actions:write`)

- `POST /actions`: required `title`, `due_date` (YYYY-MM-DD, today or later). Optional `description`,
  `owner_id`, `status` (pending by default, or completed), `control_ids`, `risk_ids`, `idempotency_key`.
  Linking a risk sends that risk back to `review_pending`.
  **Live-tested (Dec 2026):** creates the action and returns it in `data` with `id`, `status`,
  `overdue`, `owner` and `risk_ids`/`control_ids` as ids.
- `PATCH /actions/{id}`: send only the fields to change. `control_ids` and `risk_ids` **replace** the
  existing links when sent.
- `DELETE /actions/{id}`: 204 on success.

### Risks (`risks:write`)

- `POST /risks`: required `name`, `category_id`. Optional `description`, `reference`, `owner_id`,
  `inherent` and `residual` (`{likelihood: 1-5, consequence: 1-5, comment}`), `treatment_strategy`
  (modify, share, avoid, retain), `treatment_explanation`, `information_security_properties`
  (confidentiality, integrity, availability), `idempotency_key`.
  Name and reference must be unique in the register (422 otherwise).
- `PATCH /risks/{id}`: only sent fields change, including within `inherent`/`residual`.
  **Any real change sends an approved risk back to `review_pending`.**
  **Live-tested (Dec 2026):** succeeds and returns the full updated risk in `data`. `score` is worked out
  by the server from likelihood × consequence, so don't send it. Filling an empty `review_pending` risk
  leaves it pending. Read it back with `GET` to confirm the write.
- `POST /risks/{id}/approve`: approves as the key's creator. Already-approved risks are unchanged.
- `DELETE /risks/{id}`: **permanent**.

### Test results (`compliance:write`)

- `POST /tests/{test_id}/results`: `multipart/form-data`, manual tests only (automatic gives 422).
  Fields: `outcome` (pass, fail; required), `comment`, `evidence` (up to 10 files, 25 MB each),
  `source` (submitting system, max 100 chars), `idempotency_key`, `next_run_after` (ISO 8601 date-time;
  defaults to the test's frequency). **No endpoint deletes a result.**

```bash
curl -sS -X POST "${ADOPTECH_API_URL:-https://api.portal.adoptech.co.uk/v1}/tests/$TEST_ID/results" \
  -H "Authorization: Bearer $ADOPTECH_API_KEY" \
  --form-string outcome=pass \
  --form-string comment="Quarterly access review completed" \
  --form-string source=claude-code \
  --form-string idempotency_key="$(uuidgen)" \
  -F evidence=@access-review.pdf
```

### Idempotency

- Same `idempotency_key` + same fields: the original record, status 200 instead of 201.
- Same key + different fields: 409.
- A write that loses a race with a concurrent identical write: 409, safe to retry.

## Errors

Body is `{"error": "message", "details": {...}}` (`details` optional).

| Status | Meaning |
|--------|---------|
| 400 | Bad page, filter value, date or id format; missing body field |
| 401 | No key, or invalid, revoked or expired key. Body: `{"error": "Unauthorized"}` |
| 403 | Key lacks the scope the endpoint needs |
| 404 | Unknown id, another organisation's record, or wrong resource type |
| 409 | Idempotency key reused with different fields, or a lost write race |
| 413 | Evidence file over 25 MB |
| 422 | Valid shape but rejected: past due date, duplicate risk name, `archived` without `history` |
| 429 | Over 60 requests a minute for this key |
