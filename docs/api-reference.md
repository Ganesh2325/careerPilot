# API Reference (v1)

The OpenAPI 3 schema is generated from the code and served at `/api/v1/schema/`; interactive docs are at `/api/v1/docs/`. This page summarizes the endpoints and the conventions they share.

## Conventions

- **Authentication:** `Authorization: Bearer <access token>`. Access tokens last 10 minutes. The refresh token is an `HttpOnly` cookie (`cp_refresh`, path `/api/v1/auth/`) and is never in a response body.
- **CSRF:** `POST /auth/refresh/` and `POST /auth/logout/` use the cookie, so they also require the header `X-CSRF-Protection: 1`.
- **Errors:** every error body is `{"error": {"code": "...", "message": "...", "details": ...}}`. Clients should branch on `code`.
- **Pagination:** list endpoints that can grow return `{"count", "next", "previous", "results"}`; `page` and `page_size` (max 100) query parameters.
- **Ownership:** every object belongs to one user. Requests for another user's object return `404`, never `403`, so IDs cannot be probed.
- **Request IDs:** send `X-Request-ID` to correlate logs; the response always includes one.

## Auth: `/api/v1/auth/`

| Method | Path | Purpose | Notes |
|---|---|---|---|
| POST | `register/` | Create account | Body: `email`, `password`, `full_name`, `consents` (must include `terms_and_privacy` and `resume_processing`). Always `202`, including for existing emails. |
| POST | `verify-email/` | Confirm email | Body: `uid`, `token` from the emailed link. Single use. |
| POST | `verify-email/resend/` | Send a new link | Authenticated. |
| POST | `login/` | Sign in | Returns `access` and `user`; sets the refresh cookie. Generic `401` on failure. |
| POST | `refresh/` | New access token | Rotates the refresh cookie. Reusing a rotated token revokes all sessions. |
| POST | `logout/` | Sign out this browser | Blacklists the refresh token. |
| POST | `logout-all/` | Sign out everywhere | Revokes every access and refresh token. |
| POST | `password-reset/` | Email a reset link | Always `202`. |
| POST | `password-reset/confirm/` | Set new password | Body: `uid`, `token`, `new_password`. Revokes all tokens. |
| GET, PATCH | `me/` | Current user | Only `full_name` is writable. |

## Account and privacy: `/api/v1/account/`

| Method | Path | Purpose |
|---|---|---|
| GET, POST | `consents/` | List consent records; grant or withdraw (`purpose`, `granted`). `terms_and_privacy` cannot be withdrawn without deleting the account. |
| GET, POST | `exports/` | List or request a full JSON export of the user's data. |
| GET | `exports/{id}/download/` | Download a completed export. |
| POST | `delete/` | Delete the account and all data. Body: `password`. |
| GET | `audit-log/` | The user's own security and data events. |

## Profile: `/api/v1/profile/`

| Method | Path | Purpose |
|---|---|---|
| GET, PATCH | `` (root) | Candidate profile: headline, location, phone, experience level, resume page limit. Setting `experience_level` marks it as user-set so later extractions do not overwrite it. |
| PATCH | `onboarding/` | Save onboarding progress (`step` 1 to 9, `completed`). |
| GET, POST | `facts/` | List facts (`status`, `fact_type` filters) or add one. User-added facts are verified immediately. |
| GET, PATCH, DELETE | `facts/{id}/` | Read, edit (edited facts become verified), or delete a fact. |
| POST | `facts/review/` | Bulk `verify` and `reject` lists of fact IDs. Facts whose values fail validation come back in `needs_edit` and stay unverified. |
| GET | `versions/` | Snapshots of the verified fact base, newest first. |
| CRUD | `search-profiles/` | Career-search profiles (target titles, locations, work modes, salary, skills, freshness, limits, eligibility answers). |
| GET, POST, DELETE | `companies/` | Target and excluded companies (`kind`, `name`, optional `search_profile`). |
| GET, PUT | `automation-permissions/` | Per-scope automation permissions, all off by default. `auto_submit` cannot be granted. |
| POST | `automation-permissions/disable-all/` | Revoke every automation permission at once. |

Fact types and their payloads:

| `fact_type` | Payload fields |
|---|---|
| `contact_name`, `contact_phone` | `value` |
| `contact_email` | `value` (email) |
| `link` | `kind` (`linkedin`, `github`, `portfolio`, `other`), `url` (http or https) |
| `summary`, `achievement` | `text` |
| `skill` | `name`, `category` |
| `experience` | `title`, `organization`, `location`, `start`, `end` (`YYYY` or `YYYY-MM`), `is_current`, `is_internship`, `bullets` |
| `project` | `name`, `technologies`, `bullets`, `url`, `start`, `end` |
| `education` | `institution`, `degree`, `start`, `end`, `grade`, `details` |
| `certification` | `name`, `issuer`, `date` |

## Resumes: `/api/v1/resumes/`

| Method | Path | Purpose |
|---|---|---|
| GET | `` (root) | List resumes with their latest version. |
| POST | `upload/` | Multipart `file` (PDF, DOCX, TXT, max 5 MB), optional `resume_id` to add a version. `201` when stored, `200` with `duplicate: true` when the same bytes were uploaded before. Errors: `422` with a file code (`type_mismatch`, `macro_enabled`, `malware_detected`, ...), `403 consent_required`, `413`, `503 scan_unavailable`. |
| GET, PATCH, DELETE | `{id}/` | Resume with all versions; rename or set as master; delete (`?permanent=true` removes files now, otherwise after 30 days). |
| GET | `versions/{id}/` | Version detail including extracted text and the structured extraction result. |
| POST | `versions/{id}/extract/` | Run extraction again. |
| GET | `versions/{id}/file/` | Download the original file (attachment). |

## Jobs: `/api/v1/jobs/`

Job data is owned per user: each user has their own copy of every listing, and another user's IDs return `404`. Sources and their terms are documented in [integrations.md](integrations.md).

| Method | Path | Purpose |
|---|---|---|
| GET | `` (root) | Paginated listings. Filters below. |
| GET | `{id}/` | Listing detail. |
| POST | `{id}/save/`, `{id}/unsave/` | Save or unsave. Returns detail. |
| POST | `{id}/reject/` | Reject; body `{"reason"?: str}` (max 500). Rejected jobs are hidden from the list by default and are not resurfaced by later searches. Returns detail. |
| POST | `{id}/restore/` | Undo a rejection. Returns detail. |
| POST | `{id}/verify/` | Ask the source whether the job is still open. Open: `status=active`. Gone: `status=closed`. Source unreachable: status unchanged. Returns detail. |
| POST | `{id}/duplicates/resolve/` | Body `{"other_id": uuid, "decision": "duplicate" \| "not_duplicate"}`. `duplicate` merges the other listing into this one (all source references kept, the other listing deleted). `400 not_a_probable_duplicate` when the pair was never flagged. Returns detail. |
| POST | `manual/` | Body `{"title", "company_name", "location_text"?, "work_mode"?, "description_text", "apply_url"?, "posted_at"?}`. `201` with detail. `apply_url` must be http or https; `posted_at` cannot be in the future. |
| POST | `import-url/` | Body `{"url"}`. `201` with detail and `"duplicate": false`; `200` with `"duplicate": true` when the link matches a stored listing (same canonical URL or ATS job id; nothing is fetched). Errors: `400 unsafe_url` (`details.reason` gives the URL-safety code), `422 no_job_found`, `502 source_unavailable`. Throttle scope `jobs_import` (60/hour). |
| GET | `sources/` | Every known source: `key`, `name`, `source_type`, `permission_status`, `access_method`, `docs_url`, `terms_url`, `terms_reviewed_at`, `rate_limit_per_minute`, `requires_board_token`, `available`, `is_mock`. Not paginated. |
| GET, POST | `board-subscriptions/` | Paginated list, or add a public ATS board: `{"source_key", "board_token", "company_name"?}`. `board_token` must match `^[A-Za-z0-9_.-]{1,100}$`. Errors: `400 invalid_source` (source not enabled or does not use board tokens), `409 duplicate_subscription`. Item: `{"id", "source_key", "board_token", "company_name", "created_at"}`. |
| DELETE | `board-subscriptions/{id}/` | Remove a board. `204`. |
| POST | `search/` | Start a search run. Body `{"search_profile_id"?, "keywords"?: [str], "locations"?: [str], "freshness_days"?: 1-365, "sources"?: [str]}`. `202` with the run. Requires a verified email (`403 email_not_verified`). Errors: `400 unknown_source`, `400 source_not_searchable`, `404` for another user's search profile. Throttle scope `jobs_search` (30/hour). |
| GET | `search-runs/`, `search-runs/{id}/` | Paginated runs, newest first, and one run. |

**List filters:** `q` (title, company, or skills contain), `company` (contains), `location` (contains), `work_mode` (comma-separated: `remote,hybrid,onsite,unknown`), `source` (listing has a reference from this source key), `freshness_days` (posted within N days; listings with an unknown posting date are excluded when this is set), `status` and `user_state` (comma-separated), `include_rejected` (default `false`; also implied by `user_state=rejected`), `ordering` (`-first_discovered_at` default, `-posted_at` with unknown dates last, `title`), `page`, `page_size` (max 100). Unknown filter values return `400` (`invalid_filter` or `validation_error`).

**Listing (list and detail):**

```json
{
  "id": "uuid", "title": "Java Backend Engineer", "company_name": "Northwind Demo Labs",
  "location_text": "Bengaluru, India", "work_mode": "remote|hybrid|onsite|unknown", "employment_type": "Full-time",
  "experience": {"min_years": 2, "max_years": null, "text": "2+ years of backend experience"},
  "salary": {"min": 1200000, "max": 1800000, "currency": "INR", "period": "year|month|hour|null", "text": "₹12 - 18 LPA"},
  "skills": ["Java", "Spring Boot"],
  "source": {"key": "mock", "name": "Demo data (fictional jobs)", "is_mock": true},
  "sources_count": 1, "apply_url": "https://...", "source_url": "https://...",
  "posted_at": "ISO 8601 or null", "first_discovered_at": "ISO 8601", "last_verified_at": "ISO 8601 or null",
  "freshness": {"status": "new|recent|older|unknown_posting_date", "age_days": 1, "is_stale": false},
  "status": "active|stale|closed|unknown", "user_state": "discovered|saved|rejected",
  "excluded_company": false, "has_probable_duplicates": false, "created_at": "ISO 8601"
}
```

- `salary` is `null` unless the posting states an amount; `period` is `null` when the posting does not say per year, month, or hour. `experience` fields are `null` when not stated.
- `posted_at` is only what the source states. It is never filled with the discovery time.
- `freshness.status`: `new` up to 3 days old, `recent` up to 14, then `older`; `unknown_posting_date` when `posted_at` is null. `is_stale` is true when the last successful verification is more than 7 days old.
- `excluded_company` is true when the company matches one of the user's excluded companies (`/profile/companies/`, any search profile), compared after normalization (case, punctuation, and legal suffixes such as Inc or Pvt Ltd are ignored).
- `source` is the source that first produced the listing; `sources_count` counts all references.

Detail adds `description_text` (plain text), `rejection_reason`, `source_references: [{"source_key", "source_name", "external_id", "source_url", "fetched_at"}]`, and `probable_duplicates: [{"id", "title", "company_name", "score", "reasons": [str]}]` (pending pairs only).

**Search run:**

```json
{
  "id": "uuid", "status": "pending|running|completed|completed_with_errors|failed",
  "query": {"search_profile_id": "uuid|null", "keywords": [], "locations": [], "freshness_days": null, "sources": null},
  "sources": [{"key": "greenhouse", "status": "completed|failed|skipped", "fetched": 2, "new": 2, "duplicates": 0,
               "error_code": null, "error_message": null}],
  "totals": {"fetched": 12, "new": 12, "updated": 0, "duplicates": 0},
  "started_at": "ISO 8601|null", "completed_at": "ISO 8601|null", "created_at": "ISO 8601"
}
```

- Query building: explicit `keywords`/`locations`/`freshness_days` win; otherwise the search profile's `target_titles` + `alternative_titles`, `locations`, and `posting_freshness_days`. With no body at all, the user's default active search profile is used. `sources` defaults to every enabled searchable source.
- Board sources (`greenhouse`, `lever`) search the user's board subscriptions; without any they are `skipped` with `error_code: "no_board_subscriptions"`. Results are filtered locally: every word of one keyword must be in the title (after expanding abbreviations such as "Sr"), the location must contain one of the locations (`"Remote"` also matches remote jobs), and the posting date must be within `freshness_days` (unknown dates are excluded).
- Per source, `fetched` counts jobs the source returned, `new` the listings created, and `duplicates` the jobs that matched an existing listing. In `totals`, `updated` counts jobs seen again through the same source reference and `duplicates` counts jobs merged into a listing from another source.
- A source that fails is `failed` with a classified `error_code` (`source_unavailable`, `rate_limited`, `not_found`, `invalid_response`, `internal_error`); the other sources still run and the run ends `completed_with_errors`. When only some boards of a source fail, the source is `completed` with `error_code: "partial_failure"`. The run is `failed` only when every attempted source failed.

## Dashboard and health

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/dashboard/summary/` | Counts, next actions, recent activity. `pipeline.jobs_discovered` is tracked from Phase 2: `{"value": <listings not rejected>, "tracked": true, "available_in_phase": 2}`. Metrics that are not recorded yet return `{"value": null, "tracked": false, "available_in_phase": n}`. Next action `run_job_search` appears when the user has a search profile but no listings. |
| GET | `/api/v1/health/live/` | Process is up. No auth. |
| GET | `/api/v1/health/ready/` | Database, cache, object storage, task queue, AI provider status. `503` when a required dependency fails. |
