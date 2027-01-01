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
| GET | `onboarding/` | `{"missing": {step_id: [str]}}`: what each step still needs; an empty list means the step is complete. |
| PATCH | `onboarding/` | Save onboarding progress (`step` 1 to 9, `completed`). `completed: true` returns `422 onboarding_incomplete` while anything is missing; `details` lists only the incomplete steps. |
| GET, POST | `facts/` | List facts (`status`, `fact_type` filters) or add one. User-added facts are verified immediately. |
| GET, PATCH, DELETE | `facts/{id}/` | Read, edit (edited facts become verified), or delete a fact. |
| POST | `facts/review/` | Bulk `verify` and `reject` lists of fact IDs. Facts whose values fail validation come back in `needs_edit` and stay unverified. |
| GET | `versions/` | Snapshots of the verified fact base, newest first. |
| CRUD | `search-profiles/` | Career-search profiles (target titles, locations, work modes, salary, skills, freshness, limits, eligibility answers). `min_salary` and `preferred_salary` are **annual** amounts in `salary_currency`; postings in another currency, paid hourly, or with no stated period are not compared. |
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

**Onboarding requirements** (`backend/apps/profiles/onboarding.py`):

| Step id | Required |
|---|---|
| `basics` | Full name, headline, location, phone, experience level |
| `resume` | An uploaded resume |
| `extraction` | The latest resume version was extracted successfully |
| `review` | No unverified facts left, and at least one verified skill |
| `preferences` | Target titles, locations, work modes, employment types, experience levels, and required skills on the active search profile (the default one if set) |
| `companies` | Industries on that search profile. Target and excluded companies are optional. |
| `sources`, `privacy`, `finish` | Nothing |

## Resumes: `/api/v1/resumes/`

| Method | Path | Purpose |
|---|---|---|
| GET | `` (root) | List resumes with their latest version. Each resume has `kind` (`uploaded`, or `tailored` for accepted tailored versions of one job) and `job_id` (the job a tailored resume belongs to, else `null`). |
| POST | `upload/` | Multipart `file` (PDF, DOCX, TXT, max 5 MB), optional `resume_id` to add a version. `201` when stored, `200` with `duplicate: true` when the same bytes were uploaded before. Errors: `422` with a file code (`type_mismatch`, `macro_enabled`, `malware_detected`, ...), `403 consent_required`, `413`, `503 scan_unavailable`. |
| GET, PATCH, DELETE | `{id}/` | Resume with all versions; rename or set as master; delete (`?permanent=true` removes files now, otherwise after 30 days). A tailored resume cannot be the master (`409 cannot_be_master`) and does not accept uploads (`409 tailored_resume`). |
| GET | `versions/{id}/` | Version detail including extracted text and the structured extraction result. |
| POST | `versions/{id}/extract/` | Run extraction again. `409 not_extractable` for tailored versions. |
| GET | `versions/{id}/file/` | Download the stored file (attachment): the original upload, or the rendered PDF of a tailored version. |

### Resume tailoring

All endpoints are under `/api/v1/resumes/`, need authentication, and are owner-scoped (another user's ids return `404`). How documents are built and checked is described in [resume-processing.md](resume-processing.md).

| Method | Path | Purpose |
|---|---|---|
| GET | `document/` | The master document built from verified facts: `{"document": ResumeDocument, "layout": Layout, "profile_version": int, "verified_facts": int}`. `422 no_verified_facts` when nothing is verified. |
| GET | `document/export/?format=pdf\|docx` | The master document as an attachment (`application/pdf` or `application/vnd.openxmlformats-officedocument.wordprocessingml.document`), file name `<Name>-resume.pdf` / `.docx`. `format` defaults to `pdf`; other values give `400`. |
| POST | `tailor/` | Body `{"job_id": uuid, "page_limit"?: 1-4, "page_size"?: "A4"\|"LETTER", "force"?: bool}`. `202` GenerationDetail (already `completed` when Celery runs eagerly, otherwise `pending` until the worker on queue `agents` finishes). `200` with the existing generation when a `completed` one has the same job, profile version, and options and `force` is not true. Errors: `403 email_not_verified`, `404` job, `422 no_verified_facts`. Throttle scope `resume_tailor` (60/hour). |
| GET | `generations/?job_id=&status=&accepted=` | Paginated GenerationSummary, newest first. `status` is one of `pending, running, completed, failed, blocked`; `accepted` is `true` or `false`. |
| GET, DELETE | `generations/{id}/` | GenerationDetail; delete (`204`). Deleting never removes a saved tailored version. |
| POST | `generations/{id}/changes/{change_id}/revert/` | Turn one change off: the document is rebuilt from the master plus the remaining changes, then keywords, gates, and layout are recomputed. Returns GenerationDetail. `409 not_revertible`, `409 not_completed`. Reverting a change after acceptance clears `accepted_at` (the saved version is kept). |
| POST | `generations/{id}/changes/{change_id}/restore/` | Turn a reverted change back on. Same response and errors. |
| POST | `generations/{id}/accept/` | Re-run the gates against the current verified facts, then save the rendered PDF as a new `ResumeVersion` (`kind: tailored`) under the job's tailored resume ("{company} – {title}"; later accepts add versions to it). Returns GenerationDetail with `saved_version_id`. Idempotent. `409 quality_blocked` when a blocking gate fails (`details.gates` lists them), `409 not_completed` while pending, running, or failed. |
| GET | `generations/{id}/export/?format=pdf\|docx` | The tailored document as an attachment. |

Tailor, accept, revert, restore, and export requests are written to the audit log.

**ResumeDocument:**

```json
{
  "page_size": "A4|LETTER",
  "contact": {"name": "str|null", "email": "str|null", "phone": "str|null", "location": "str|null", "links": [{"kind": "github", "url": "https://..."}]},
  "summary": {"text": "...", "fact_ids": ["uuid"], "source": "original|rephrased"},
  "sections": [{
    "key": "skills|experience|internships|projects|education|certifications|achievements",
    "title": "Skills",
    "items": [{
      "id": "fact uuid, or skills:<category>", "fact_id": "uuid|null", "heading": "Backend Intern",
      "subheading": "Example Corp, Pune|null", "meta": "Jan 2026 – Jun 2026|null", "url": "https://...|null",
      "bullets": [{"id": "<fact_id>:b0", "text": "...", "fact_id": "uuid", "source": "original|rephrased", "original_text": "str|null"}],
      "tags": ["Java"]
    }]
  }]
}
```

`summary` is `null` without a verified summary. The skills section has one item per category (`heading` is the label such as "Languages", `tags` the skill names, no bullets, `fact_id` null). A bullet id is `<fact_id>:b<index>`, where `index` is the bullet's position in the verified fact, so ids stay stable when bullets move. `original_text` is set only on rephrased bullets.

**Layout:** `{"page_count": int, "page_limit": int, "font_size_pt": number, "margin_in": number, "fits": bool}`. Body text is never below 10 pt and margins never below 0.5 in.

**Change:** `{"id", "order": int, "type": "section_reordered|item_reordered|item_removed|bullet_removed|bullet_reordered|bullet_rephrased|skills_reordered|summary_rephrased", "section": str|null, "target_id": str|null, "before": str|null, "after": str|null, "reason": str, "fact_ids": [uuid], "source": "llm|deterministic", "reverted": bool, "revertible": bool}`. `before`/`after` are human-readable: comma-separated skills, newline-separated bullets or project names, `" > "`-separated section titles, or the bullet text. `summary_rephrased` is reserved; the summary is never rewritten.

**KeywordCoverage:** `{"keywords": [{"keyword", "importance": "required|preferred", "in_profile": bool, "in_original": bool, "in_tailored": bool}], "required_coverage": {"original": 0-1, "tailored": 0-1}, "preferred_coverage": {"original", "tailored"}, "gaps": [str], "stuffing": {"max_repeats": int, "passed": bool}}`. Coverage is `1.0` when the job names no keywords of that importance. `gaps` are job keywords that are not in the verified profile; they are never added to a document.

**Quality:** `{"passed": bool, "gates": [{"key", "label", "passed": bool, "severity": "block|warn|info", "findings": [str]}]}` with the nine gates `factual_accuracy`, `skills_authenticity`, `experience_consistency`, `date_consistency`, `keyword_relevance`, `grammar`, `ats_readability`, `page_count`, `professional_formatting`. `passed` is false when any `block` gate failed.

**GenerationDetail:**

```json
{
  "id": "uuid", "status": "pending|running|completed|failed|blocked",
  "job": {"id": "uuid", "title": "...", "company_name": "..."},
  "profile_version": 12, "options": {"page_limit": 1, "page_size": "A4"},
  "decision": "reuse_original|tailored|null", "decision_reason": "...",
  "document": "ResumeDocument|null", "original_document": "ResumeDocument|null",
  "changes": ["Change"], "keyword_coverage": "KeywordCoverage|null", "quality": "Quality|null",
  "layout": "Layout|null", "original_layout": "Layout|null",
  "provider": {"name": "mock", "model": "mock-deterministic-v1", "is_mock": true},
  "rephrasing_source": "llm|none", "accepted_at": "ISO 8601|null", "saved_version_id": "uuid|null",
  "workflow_id": "uuid|null", "error": {"code": "...", "message": "..."},
  "created_at": "ISO 8601", "completed_at": "ISO 8601|null"
}
```

- `status: blocked` means the document was computed but a blocking gate failed; it cannot be accepted until the cause is fixed (for example by reverting a change or verifying a fact) and a revert or restore recomputes it.
- `job` is `null` when the job was deleted. `error` is `null` unless `status` is `failed`.
- `rephrasing_source` is `llm` only when a real model's rewrite passed the validator and was applied. With the mock provider it is always `none`.
- `page_limit` defaults to the profile's `resume_page_limit`, else 1 for `fresher`, `early_career`, or an unset experience level and 2 otherwise. `page_size` defaults to `RESUME_DEFAULT_PAGE_SIZE` (A4).

**GenerationSummary:** `{"id", "status", "job", "decision", "quality_passed": bool|null, "page_count": int|null, "changes_count": int (changes not reverted), "accepted_at", "created_at"}`.

## Jobs: `/api/v1/jobs/`

Job data is owned per user: each user has their own copy of every listing, and another user's IDs return `404`. Sources and their terms are documented in [integrations.md](integrations.md).

| Method | Path | Purpose |
|---|---|---|
| GET | `` (root) | Paginated listings. Filters below. |
| GET | `{id}/` | Listing detail. |
| GET | `{id}/match/` | The latest fit estimate (MatchReport, see the Agent section) for the user's default search profile, else the newest for any profile. `404 no_match` when no workflow has evaluated the job. |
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

**List filters:** `q` (title, company, or skills contain), `company` (contains), `location` (contains), `work_mode` (comma-separated: `remote,hybrid,onsite,unknown`), `source` (listing has a reference from this source key), `freshness_days` (posted at most N UTC calendar days ago; listings with an unknown posting date are excluded when this is set), `status` and `user_state` (comma-separated), `include_rejected` (default `false`; also implied by `user_state=rejected`), `min_score` (0-100; only listings whose latest match has at least this score), `ordering` (`-first_discovered_at` default, `-posted_at` with unknown dates last, `-match_score` with unevaluated listings last, `title`), `page`, `page_size` (max 100). Unknown filter values return `400` (`invalid_filter` or `validation_error`).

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
  "excluded_company": false, "has_probable_duplicates": false,
  "match": {"score": 72, "category": "good", "computed_at": "ISO 8601"},
  "created_at": "ISO 8601"
}
```

- `match` is the latest fit estimate for the user's default search profile, else the newest for any profile; `null` until an agent workflow has evaluated the listing.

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
- Board sources (`greenhouse`, `lever`) search the user's board subscriptions; without any they are `skipped` with `error_code: "no_board_subscriptions"`. Results are filtered locally: every word of one keyword must be in the title (after expanding abbreviations such as "Sr"), a stated location must match one of the locations (`"Remote"` also matches remote jobs; a job with no location text is kept), and a stated posting date must be at most `freshness_days` calendar days old (UTC; unknown dates are kept). When the profile has countries but no locations, the run's `query` also has `countries` and a job is dropped only if its location names another country.
- Per source, `fetched` counts jobs the source returned, `new` the listings created, and `duplicates` the jobs that matched an existing listing. In `totals`, `updated` counts jobs seen again through the same source reference and `duplicates` counts jobs merged into a listing from another source.
- A source that fails is `failed` with a classified `error_code` (`source_unavailable`, `rate_limited`, `not_found`, `invalid_response`, `internal_error`); the other sources still run and the run ends `completed_with_errors`. When only some boards of a source fail, the source is `completed` with `error_code: "partial_failure"`. The run is `failed` only when every attempted source failed.

## Agent: `/api/v1/agent/`

All endpoints need authentication and are owner-scoped: another user's ids return `404`. Starting work (`chat/`, `tasks/{id}/retry/`) also needs a verified email (`403 email_not_verified`). Text fields are plain text.

| Method | Path | Purpose |
|---|---|---|
| POST | `chat/` | Body `{"message": str (1-4000), "conversation_id"?: uuid, "search_profile_id"?: uuid}`. `202` `{"conversation_id", "user_message": Message, "assistant_message": Message, "workflow": WorkflowSummary}`; the assistant message states the interpretation and the plan. `200` with `"workflow": null` when the message names no role and there is no search profile with target titles (the assistant asks which roles). `404` for another user's conversation or search profile. Throttle scope `agent_chat` (60/hour). |
| GET | `conversations/` | Paginated `{"id", "title", "last_message_at", "created_at"}`, newest first. |
| GET | `conversations/{id}/` | `{"id", "title", "messages": [Message], "created_at"}`. |
| GET | `workflows/` | Paginated WorkflowSummary, newest first. |
| GET | `workflows/{id}/` | WorkflowDetail. |
| POST | `workflows/{id}/cancel/` | Request cancellation; pending steps are cancelled, running steps stop at their next checkpoint, completed results are kept. Returns WorkflowDetail. Idempotent; a finished workflow is returned unchanged. |
| POST | `tasks/{id}/retry/` | Retry a `failed` task: it and the steps downstream of it run again. Returns WorkflowDetail. `409 task_not_failed`, `409 workflow_cancelled`. |
| GET | `workflows/{id}/events/?after=<int>` | `{"events": [Event], "next_after": int, "workflow_status": str}`, at most 200 events after `after` (default 0). Polling fallback for the stream. |
| GET | `workflows/{id}/stream/` | `text/event-stream`. Frames `id: <sequence>\nevent: <type>\ndata: <json Event>\n\n`, starting with `retry: 3000`. Resumes after the `Last-Event-ID` header or `?after=`. Heartbeat comment (`: heartbeat`) every 15 s. Closes when the workflow is terminal and every event was sent. Under WSGI one response lasts at most 55 s (`AGENT_SSE_WSGI_MAX_SECONDS`); reconnect with `Last-Event-ID`. Needs the `Authorization: Bearer` header, so use `fetch` streaming rather than `EventSource`. |
| GET | `activity/` | `{"workflows_running": int, "agents": [{"name", "title", "kind", "status": "idle\|running\|waiting\|failed", "current_task": Task\|null, "last_completed_at", "success_rate_7d": float\|null, "runs_7d": int}], "recent_tasks": [Task]}` (30 most recently updated). |
| GET | `agents/` | `[{"name", "title", "description", "kind": "deterministic\|llm\|hybrid", "permissions": [str], "timeout_s", "max_attempts", "enabled": bool, "available": bool}]`. Agents that are not built yet are listed with `enabled: false` and `available: false`. |
| GET, PUT | `settings/` | `{"enabled_agents": [str], "enabled_sources": [str], "max_jobs_per_run" (1-200), "min_match_score" (0-100), "max_shortlist" (1-50), "llm_explanations_enabled": bool, "daily_token_budget" (0-10,000,000), "concurrency" (1-8), "max_tailored_resumes" (0-10, default 3; 0 turns tailoring off), "max_applications_per_workflow" (0-10, default 3; 0 turns application preparation off)}`. PUT takes the full object; `max_tailored_resumes` and `max_applications_per_workflow` may be omitted (they then keep their values). `enabled_sources: []` means every available source. Only `job_matching`, `resume_tailoring`, `application_preparation`, and `cover_letter` can be removed from `enabled_agents` (`400 agent_required` otherwise); agents that are not built yet cannot be added (`400 agent_not_available`); unknown sources give `400 unknown_source`. `llm_explanations_enabled: false` also turns off AI rephrasing of resume bullets. |
| GET | `usage/?days=7` | `{"provider": {"name", "model_fast", "model_standard", "is_mock", "configured"}, "totals": {"input_tokens", "output_tokens", "estimated_cost_usd": str}, "by_agent": [{"agent_name", "calls", "input_tokens", "output_tokens", "estimated_cost_usd"}], "by_day": [{"date", "input_tokens", "output_tokens", "estimated_cost_usd"}], "today_tokens": int, "daily_token_budget": int}`. `days` 1-90. |

**Message:** `{"id", "role": "user|assistant|system", "content", "workflow_id": uuid|null, "created_at"}`.

**WorkflowSummary:**

```json
{
  "id": "uuid", "title": "Job search: Backend Developer",
  "status": "planning|running|completed|completed_with_errors|failed|cancelled",
  "user_message": "...", "intent": "SearchIntent|null", "intent_source": "llm|rules|null",
  "stages": [{"key": "understanding_request", "label": "Understanding request", "status": "pending|running|completed|failed|skipped"}],
  "progress": {"completed": 9, "total": 9},
  "provider": {"name": "mock", "model": "mock-deterministic-v1", "is_mock": true},
  "cost": {"input_tokens": 4685, "output_tokens": 702, "estimated_cost_usd": "0.000000"},
  "created_at": "ISO 8601", "started_at": "ISO 8601|null", "completed_at": "ISO 8601|null"
}
```

- Stages, in order: `understanding_request` (Understanding request), `loading_profile` (Loading candidate profile), `searching_jobs` (Searching jobs), `removing_duplicates` (Removing duplicates), `evaluating_matches` (Evaluating matches), `customizing_resumes` (Customizing resumes; `skipped` unless the request asks for tailored resumes), `quality_checks` (Running quality checks), `compiling_report` (Compiling results), `later_steps` (Applications, outreach, interviews; holds only requested outreach and interview steps, which are not built yet, and is `skipped`). Application preparation and cover letters run in `customizing_resumes`; application checks and the approval queue run in `quality_checks`. A stage is `failed` when any of its tasks failed, `completed` when its tasks finished and at least one completed.
- `intent_source` is `llm` only when a real model produced the intent; the mock provider and the fallback are `rules`.
- `progress` counts completed and skipped tasks, excluding `later_steps` placeholders.
- `completed_with_errors`: the report was produced but a step failed (for example one source). `failed`: no report.

**WorkflowDetail** = WorkflowSummary + `{"tasks": [Task], "report": Report|null, "error": {"code", "message"}|null, "conversation_id"}`.

**SearchIntent:** `{"roles", "alternative_roles", "locations", "work_modes" (remote|hybrid|onsite), "experience_levels" (fresher|early_career|mid_level|senior), "max_years_experience", "freshness_days", "target_count", "company_include", "company_exclude", "skip_applied": bool, "required_skills", "preferred_skills", "outcomes" (discover|match|tailor_resumes|prepare_applications|find_contacts|draft_outreach|interview_prep), "notes"}`; list fields are string lists, the others integers or null. Locations use "Remote (India)" for remote roles in India and "Remote" for remote anywhere. `tailor_resumes` is detected from requests such as "prepare the most suitable resume" or "tailor/customize/optimize my resume", and is implied by `prepare_applications` (which adds the application tasks).

**Task:**

```json
{
  "id": "uuid", "key": "discover:mock", "agent_name": "job_discovery", "agent_title": "Job discovery",
  "title": "Search Demo data (fictional jobs)", "stage": "searching_jobs",
  "status": "pending|running|completed|failed|retry_scheduled|blocked|awaiting_approval|cancelled|skipped",
  "depends_on": ["uuid"], "attempt": 1, "max_attempts": 3,
  "started_at": "ISO 8601|null", "completed_at": "ISO 8601|null", "duration_ms": 60,
  "summary": "Demo data (fictional jobs): 10 fetched, 3 new, 3 matched the search.",
  "output_preview": {"fetched": 10, "new": 3, "listing_ids_count": 3},
  "error": {"code": "source_unavailable", "message": "...", "retryable": true},
  "llm": {"provider": "mock", "model": "mock-deterministic-v1", "is_mock": true, "input_tokens": 0, "output_tokens": 0}
}
```

`output_preview` is at most 2 KB; `error` and `llm` are `null` when not applicable. The task statuses `blocked` and `awaiting_approval` are not used; approval is a status of the application.

**Event:** `{"sequence": int, "type": "workflow.status|task.status|task.progress|workflow.report|message", "task_id": uuid|null, "agent_name": str|null, "payload": object, "created_at"}`. `sequence` increases by one per workflow. Payloads: `workflow.status` `{"status", ...}`; `task.status` `{"task_id", "key", "title", "stage", "status", "attempt", "summary", "error", "task": Task, "next_retry_at"?}` (`task` is the full Task object at that moment, including tasks created when matching is expanded into batches); `task.progress` `{"task_id", "message"}`; `workflow.report` `{"headline", "stats"}`; `message` `{"message_id", "role", "content", "conversation_id"}`.

**MatchReport** (`GET /jobs/{id}/match/` and inside reports):

```json
{
  "job_id": "uuid", "score": 70, "category": "strong|good|partial|poor|eligibility_unclear",
  "components": [{"key": "required_skills", "label": "Required skills", "weight": 30, "score": 57, "evidence": ["Matched 4 of 7 required skills."]}],
  "matched_skills": ["Java"], "missing_required_skills": ["Kafka"], "missing_preferred_skills": [],
  "experience": {"required_min_years": 2, "required_max_years": null, "candidate_years": null, "fit": "meets|below|above|unknown", "detail": "..."},
  "location": {"fit": true, "detail": "..."}, "salary": {"fit": null, "detail": "..."},
  "eligibility_concerns": [], "reasons_for": ["..."], "reasons_against": ["..."],
  "confidence": "high|medium|low", "explanation": "...", "explanation_source": "llm|deterministic",
  "cited_fact_ids": ["uuid"], "profile_version": 3, "computed_at": "ISO 8601",
  "disclaimer": "Fit estimate based on your verified profile. Not a prediction of interview or hiring outcomes."
}
```

Component keys and weights: `required_skills` 30, `responsibilities` 20, `experience` 20, `projects` 10, `location` 10, `optional_skills` 10. Categories: strong ≥ 80, good 65-79, partial 45-64, poor < 45; `eligibility_unclear` when the job states work-authorization, sponsorship, clearance, or citizenship requirements that the search profile does not answer. A skill the job asks for that is not verified is listed as missing, never as matched. `explanation_source` is `llm` only when a real model's explanation passed the claim filter.

**Report:**

```json
{
  "headline": "...", "overview": "...", "narrative_source": "llm|deterministic",
  "interpretation": {"roles": [], "locations": [], "work_modes": [], "experience": "fresher, up to 2 years|null", "freshness_days": null, "target_count": 30, "skills": [], "notes": []},
  "stats": {"sources_searched": 1, "sources_failed": 0, "jobs_fetched": 10, "new_jobs": 3, "duplicates_removed": 0, "filtered_out": 1, "evaluated": 2, "shortlisted": 2},
  "top_matches": [{"job_id", "title", "company_name", "location_text", "work_mode", "apply_url", "posted_at", "freshness_status", "score", "category", "matched_skills", "missing_required_skills", "reasons_for", "reasons_against", "explanation", "explanation_source", "confidence"}],
  "other_evaluated": [{"job_id", "title", "company_name", "score", "category", "primary_reason"}],
  "filtered_out": [{"job_id", "title", "company_name", "reason"}],
  "skill_gaps": [{"skill": "Kafka", "jobs_requiring": 1}],
  "sources": [{"key": "mock", "name": "...", "status": "completed|failed|skipped|cancelled", "fetched": 10, "new": 3, "error_code": null, "error_message": null}],
  "qa": {"passed": true, "checks": [{"name": "verified_facts_only", "passed": true, "detail": "..."}]},
  "recommendations": ["..."], "limitations": ["..."],
  "skipped_outcomes": [{"outcome": "draft_outreach"}],
  "applications": [{"application_id", "job_id", "title", "company_name", "readiness", "blockers": [str]}],
  "documents": [{"job_id", "title", "company_name", "generation_id", "decision": "reuse_original|tailored", "quality_passed": true, "page_count": 1, "changes_count": 4, "gaps": ["Kafka"]}],
  "next_steps": [{"title": "Review your shortlisted jobs", "href": "/jobs?ordering=-match_score"}, {"title": "Review tailored resumes", "href": "/resumes?tab=tailored"}],
  "cost": {"input_tokens": 0, "output_tokens": 0, "estimated_cost_usd": "0.000000"},
  "generated_at": "ISO 8601"
}
```

- `jobs_fetched` counts what sources returned; `new_jobs` the listings created; `duplicates_removed` listings seen through several sources plus probable duplicates set aside; `filtered_out` the prefilter's removals (each with a reason).
- The shortlist is the highest scores at or above `min_match_score`, at most `min(max_shortlist, target_count)`. `qa.passed` is set by the QA step and cannot be overridden.
- `documents` lists the tailored resume drafts (empty unless the request asked for tailoring): one per selected job, best match first, at most `max_tailored_resumes`. Each `generation_id` opens in `GET /resumes/generations/{id}/`. When tailoring ran, QA adds `documents_verified_facts_only` (every fact id in every draft is currently verified, and the factual-accuracy and skills-authenticity gates pass on a fresh re-run) and `documents_quality_gates` (every draft passes its blocking gates). The "Review tailored resumes" next step appears when `documents` is not empty.
- `limitations` always states that scores are fit estimates, and states when the mock provider was used, when the budget ran out, when AI explanations were discarded by the claim filter, when a step failed, and when a request could not be honored . The report states that nothing was submitted; "skip applied" requests remove jobs you already applied to (listed in `filtered_out`).

## Applications: `/api/v1/applications/`

Bearer auth, verified email, owner-scoped (other users' ids give `404`). CareerPilot has no endpoint that submits anything to an employer.

`status`: `shortlisted`, `preparing`, `prepared`, `awaiting_approval`, `approved`, `submission_in_progress`, `submission_unconfirmed`, `submitted`, `application_received`, `assessment`, `interview_scheduled`, `interview_completed`, `offer_received`, `rejected`, `withdrawn`, `failed`. `withdrawn` and `rejected` are final.

| Method | Path | Notes |
|---|---|---|
| GET | `""` | Paginated summaries. Filters: `status` (comma list), `q` (company or role), `location`, `source`, `min_score`, `created_after`, `page`, `page_size`. |
| GET | `metrics/` | `{"counts": {status: int}, "total": int}` |
| POST | `""` | `{"job_id"}`: `201`, or `200` with the existing active application. `409 already_applied`, `409 job_closed`. |
| GET, PATCH, DELETE | `{id}/` | PATCH: `user_notes`, `next_followup_at`. DELETE: `409 cannot_delete` once a submission was recorded. |
| POST | `{id}/prepare/` | `{"tone"?, "length"?}`. May return `status: preparing`; poll the detail. Ends any approval. |
| POST | `{id}/answers/` | `{"answers": [{"question_id", "text", "confirm"}]}` |
| POST, DELETE | `{id}/questions/`, `{id}/questions/{qid}/` | Add or remove a question you saw on the employer's form. Added questions have keys starting `user_`; only those can be removed. |
| POST | `{id}/cover-letter/` | `{"text"}` or `{"regenerate": true, "tone"?, "length"?}` |
| GET | `{id}/cover-letter/export/?format=pdf\|docx` | Attachment |
| POST | `{id}/approve/` | `{"checksum"}` (the detail's `review_checksum`). `409 review_changed`, `409 quality_blocked`, `422 missing_answers`. |
| POST | `{id}/revoke-approval/`, `{id}/reject/`, `{id}/withdraw/` | `reject` means you decided not to apply; both end in `withdrawn`. |
| POST | `{id}/mark-submitted/` | `{"confirmation_reference"?, "already_submitted"?}`. See [Reporting a submission](#reporting-a-submission). |
| POST | `{id}/confirm-separate/` | `{}`: the possible duplicates shown are different vacancies. Strong matches stay. |
| POST | `{id}/status/` | `{"status", "note"?}` for employer stages and `rejected`; `submitted` only from `submission_unconfirmed` with the reference in `note`. `409 invalid_transition`. |
| POST | `{id}/relink/` | `{"job_id"}`: link another listing the server verifies is the same job. Only before submission. Ends any approval. `409 listing_mismatch`, `409 duplicate_application`, `409 invalid_transition`. |

The detail adds `questions`, `documents`, `cover_letter`, `quality` (checks with `block` or `warn` severity), `approvals`, `history`, `submission_attempts`, `missing_fields`, `blockers`, `warnings`, `review_checksum`, and `allowed_actions`. `readiness` is `not_prepared`, `needs_input`, `blocked`, or `ready_for_review`. Each item of `quality.checks` has `document`: `resume`, `cover_letter`, `answers`, `job`, or `application`.

The detail also has:

- `listing`: `{"state": "open|stale|closed|unavailable", "job_id", "last_verified_at", "posted_at", "message", "candidates": [{"job_id", "title", "company_name", "location_text", "apply_url"}]}`. `open` means a source recently confirmed the listing; one that was never confirmed (for example a manual entry) is `stale`. `unavailable` means the linked listing was removed or merged. `candidates` are shown only for an unavailable, unsubmitted application. When any can be verified, only those are returned and `allowed_actions` contains `relink`.
- `approval_state`: `{"status": "none|active|expired|revoked|invalidated|used", "approved_at", "expires_at", "reason"}`.
- `preparation`: `{"stale", "attempts", "last_error"}`. A preparation whose worker stopped is restarted by a scheduled task, or when the application is read, at most `APPLICATION_PREPARATION_MAX_ATTEMPTS` times (default 3); then the status is `failed`.

The detail also has `duplicate`: `{"level": "none|possible|strong", "message", "matches": [{"application_id", "job_title", "company_name", "location_text", "status", "reason"}]}`, and each item of `submission_attempts` has `retrospective`. `allowed_actions` may contain `confirm_separate` (an undismissed possible duplicate is shown) and `report_past_submission` (no active approval now, approved before, not submitted or withdrawn).

### Duplicates

- `strong`: the same job record, the same canonical URL (tracking parameters removed, from any source), or the same ATS provider and requisition id. A submitted strong match gives `409 already_applied`. An active one is returned by `POST ""` with `200` instead of creating a second application.
- `possible`: the same company and title; the location may match, differ, or be missing. It never blocks. Two different ATS ids with different URLs are at most possible, as is anything without an ATS id or URL.

Applications are never merged.

### Approval validity

An approval allows a future submission. It ends (`expired` or `invalidated`, with a readable `approval_state.reason`, history, and audit) when it expires, when the resume, letter, or answers change, or when a blocking job rule of the quality checks applies: the listing is closed, removed, or rejected by you; a strong duplicate was submitted; or a hard preference is violated, including posting age on today's date. The application returns to `awaiting_approval` or `prepared`. This is checked when the application is read or used, and every 5 minutes by a scheduled task.

Warnings do not end an approval: a stale listing, one not verified in 7 days, a location that is not stated, an unconfirmed duplicate, or a possible duplicate. Soft preferences never block. A posting without a date is "not stated"; discovery and verification times never count as publication.

Which preferences apply to an existing application: your latest saved ones (the search profile of the run that created it, otherwise the default), overlaid with only the values stated in the request that created it (locations, work modes, experience levels, freshness, required and preferred skills, excluded companies). Excluded companies from both are combined.

### Reporting a submission

- With a usable approval: `submitted` with a reference, otherwise `submission_unconfirmed`.
- Without one (expired, invalidated, revoked, or the job closed): `already_submitted: true` records a submission you already made against the approval you had, as `retrospective`. Closed jobs, posting age, and duplicates show as warnings and do not block it. Without the flag, or if the application was never approved: `409 approval_required`. Withdrawn: `409 invalid_transition`.
- Repeating a report creates no new attempt. A reference turns `submission_unconfirmed` into `submitted`; a confirmed submission never changes, and a different reference gives `409 invalid_transition`.

`409 conflict` on any endpoint means the data changed at the same time; reload and retry.

A listing is verified as the same job when it has the same ATS job id, or the same canonical URL with the same company and title. Merging two listings you confirmed as duplicates moves unsubmitted applications to the kept one. A newly found verified copy of a removed listing is linked automatically. Both end any approval.

## Dashboard and health

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/dashboard/summary/` | Counts, next actions, recent activity. `pipeline.jobs_discovered` is tracked: `{"value": <listings not rejected>, "tracked": true}`. `pipeline.relevant_opportunities` (listings not rejected whose latest match is at least `min_match_score`) and `pipeline.shortlisted` (distinct existing, non-rejected jobs in any workflow report's shortlist) are tracked; `recent_activity` includes workflow starts and completions and "Search report ready" items. Metrics that are not recorded yet return `{"value": null, "tracked": false}` (`upcoming_follow_ups`). `applications_prepared`, `awaiting_approval`, `submitted`, and `interviews` are counted from application rows. `resumes` is `{"count": <uploaded resumes>, "latest_extraction_status", "tailored": <saved tailored versions>}`; "Tailored resume saved" appears in `recent_activity`. Next action `run_job_search` appears when the user has a search profile but no listings. |
| GET | `/api/v1/health/live/` | Process is up. No auth. |
| GET | `/api/v1/health/ready/` | Database, cache, object storage, task queue, AI provider status. `503` when a required dependency fails. `ai_provider` is `ok` with `provider`, `model_fast`, `model_standard` when an LLM is configured (no network call is made), otherwise `not_configured` (the mock provider is in use); it never makes the service degraded. |
