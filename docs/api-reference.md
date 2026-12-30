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

## Dashboard and health

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/dashboard/summary/` | Counts, next actions, recent activity. Pipeline metrics that are not recorded yet return `{"value": null, "tracked": false, "available_in_phase": n}`. |
| GET | `/api/v1/health/live/` | Process is up. No auth. |
| GET | `/api/v1/health/ready/` | Database, cache, object storage, task queue, AI provider status. `503` when a required dependency fails. |
