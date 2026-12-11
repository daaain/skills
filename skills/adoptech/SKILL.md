---
name: adoptech
description: Query and update an organisation's compliance data in the Adoptech portal through its REST API. Use when asked about compliance frameworks (ISO 27001, Cyber Essentials, data privacy), controls, checks, tests, overdue compliance tasks, the risk register, actions, policies and who has read them, documents, the vendor or supplier register, or people in Adoptech. Also use to create or update actions and risks, approve risks, or submit manual test results with evidence. Needs ADOPTECH_API_KEY.
metadata:
  version: 0.1.0
---

# Adoptech API

Read and update your organisation's compliance data in the [Adoptech](https://adoptech.co.uk) portal:
frameworks, controls, checks, tests, risks, actions, policies, documents, vendors and people.

## Setup

| Variable | Required | Default |
|----------|----------|---------|
| `ADOPTECH_API_KEY` | Yes | – (a company admin creates one in the Adoptech Portal) |
| `ADOPTECH_API_URL` | No | `https://api.portal.adoptech.co.uk/v1` |

Check the key first. It shows the organisation it reaches, its scopes and its expiry:

```bash
python3 scripts/adoptech.py get /me
```

- **Never print, log or echo the key.** Refer to it only as `$ADOPTECH_API_KEY`.
- If a call returns 403, the key lacks that endpoint's scope. Tell the user which scope is missing
  rather than retrying.

## Using the client

`scripts/adoptech.py` (Python 3 standard library only) adds auth, follows pagination, retries on 429
and trims output. Paths are relative to this skill's folder.

```bash
# List with filters (query params as key=value)
python3 scripts/adoptech.py get /checks overdue=true

# Every page, only the fields you need (dot paths reach into nested objects)
python3 scripts/adoptech.py get /tests --all --fields id,name,status,owner.name,next_run_after

# One record
python3 scripts/adoptech.py get /risks/<risk_id>

# Writes take a JSON body: inline, @file.json, or - for stdin
python3 scripts/adoptech.py post /actions --data '{"title": "Rotate AWS keys", "due_date": "2027-01-31"}'
python3 scripts/adoptech.py patch /actions/<action_id> --data '{"status": "completed"}'
python3 scripts/adoptech.py delete /actions/<action_id>
```

- Output is JSON on stdout. Use `--compact` for one line per response.
- **Always use `--fields` on large lists.** Tests and checks run to hundreds of records.
- On an HTTP error it prints `{"status": ..., "body": {"error": ...}}` to stderr and exits 1.
- A `POST` without an `idempotency_key` gets a fresh UUID one, printed to stderr. Reuse it to retry safely.
- Test results need multipart uploads: use the curl example in `references/endpoints.md`.

## Data model

```
Framework ──< Control ──< Check ──< Test ──> latest_result
                 │          (control_ids)  (check_ids)
                 └──< Action >── Risk ──> RiskCategory
Policy ──< PolicyReadRequest ──> Person
Document,  Vendor (supplier register)
```

- **Frameworks** (e.g. ISO 27001:2022, Cyber Essentials) group **controls**. Controls carry `framework_ids`.
- **Checks** are recurring compliance tasks under controls (`control_ids`, `due_date`, `recurring`).
- **Tests** prove checks, either `manual` (a person submits a result) or `automatic` (an integration such as
  AWS, GitHub or Google Workspace).
- **Actions** are to-dos, linked to controls and risks.
- **People** ids are what every `owner_id` filter and field takes. Find one with `get /people --all --fields id,name,email`.
- **"Vendor" means two things.** In `/me`, `vendor` is *your own organisation*. `/vendors` is your
  register of *third-party suppliers*.
- **Policies** are separate from **documents**. `/documents/{id}` returns 404 for a policy id.
  Both return metadata only, never file contents.

Full field lists and enums: `references/endpoints.md`. Complete schemas: the public OpenAPI spec at
<https://api.portal.adoptech.co.uk/docs/v1/swagger.json> (fetch it when you need a schema the reference doesn't cover, or to check for new endpoints).

## Common questions

| Question | Call |
|----------|------|
| How compliant are we? | `get /frameworks --fields name,progress.controls.progress,progress.checks.progress,progress.tests.progress` |
| What's overdue? | `get /checks overdue=true --all` · `get /tests overdue=true --all` · `get /actions status=pending --all` (check `overdue`) |
| What's failing? | `get /tests status=failed --all --fields id,name,source,owner.name,latest_result.comment` |
| What does Alice own? | Find her id in `/people`, then pass `owner_id=<id>` to controls, checks, tests, actions, risks, policies |
| Who hasn't read the policy? | Find the live policy id with `get /policies live=true`, then `get /policies/<id>/read_requests status=outstanding --all` |
| Which policies need review? | `get /policies --all --fields id,name,next_review_date,review_overdue` and filter `review_overdue` |
| Which suppliers are due a review? | `get /vendors review_before=<YYYY-MM-DD> --all` |
| What's in the risk register? | `get /risks --all --fields reference,name,status,category.name,residual.score,owner.name` |

When summarising for a person, lead with the numbers, then name owners and due dates for anything overdue or failing.

## Writes

Writes change live compliance records and act **as the API key's creator**, as if they had done it in the
portal. Before any write:

1. **Confirm with the user**, naming the record and the change.
2. Look up ids first (`/people`, `/risk_categories`, `/controls`) rather than guessing them.
3. Send only the fields that change. `PATCH` leaves the rest alone.

Side effects to warn about:

- **Any change to an approved risk sends it back to `review_pending`.** This includes linking it to an action.
- `control_ids` / `risk_ids` on `PATCH /actions/{id}` **replace** the existing links. Send the full list.
- `DELETE /risks/{id}` is permanent.
- **Test results cannot be deleted** and stay in the audit trail. Only manual tests accept them.

Endpoint details and payloads: `references/endpoints.md` → Write endpoints.

## Behaviour observed on the live API

Tested against the live API in December 2026: every read endpoint, plus the writes marked
**Live-tested** in `references/endpoints.md`. Where it differs from the spec:

- **`per_page` above 100 is silently clamped to 100**, not rejected.
- **Unknown query parameters are ignored.** `GET /tests?source=mdm` returns every test, so filter
  client-side on fields the spec doesn't list as filters.
- **Booleans are lenient.** `false`, `0` and empty mean false; anything else (`yes`, `TRUE`) means true.
- **An id of the wrong type in a filter gives 400** (`"framework_id is not a valid id"`), not the 404 the
  spec describes. Ids are short opaque strings, specific to each resource type.
- A path id of the wrong type gives 404.
- A `page` past the end returns empty `data` with 200.
- No rate-limit headers are sent. The limit is 60 requests a minute per key, so prefer `--all`
  (100 per page) over many small calls.
