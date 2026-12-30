# Database Design

Status: Phase 1 and Phase 2 (job discovery) schema. Later phases add application, agent, company, outreach, interview, and integration tables (see [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md)).

## Conventions

- UUID primary keys everywhere, so IDs cannot be enumerated.
- User-owned tables have `owner_id` (FK to `accounts_user`, `ON DELETE CASCADE`), `created_at`, `updated_at`.
- All request-path reads go through `Model.objects.for_user(user)`, which filters by owner and returns nothing for anonymous users.
- Soft deletion (`deleted_at`) on `resumes_resume` and `profiles_verifiedprofessionalfact`; `.alive()` excludes deleted rows. Soft-deleted resumes are purged after 30 days.
- Files live in object storage. Rows store only the key, size, content type, and SHA-256.
- Models are database-agnostic (no Postgres-only field types), so the suite runs on SQLite and production uses PostgreSQL.

## Entity relationships

```mermaid
erDiagram
    USER ||--o{ CONSENT_RECORD : gives
    USER ||--o{ USER_DATA_EXPORT_REQUEST : requests
    USER ||--|| CANDIDATE_PROFILE : has
    USER ||--o{ VERIFIED_PROFESSIONAL_FACT : owns
    USER ||--o{ PROFILE_VERSION : owns
    USER ||--o{ RESUME : uploads
    RESUME ||--o{ RESUME_VERSION : has
    RESUME_VERSION ||--o{ VERIFIED_PROFESSIONAL_FACT : "is source of"
    USER ||--o{ CAREER_SEARCH_PROFILE : defines
    CAREER_SEARCH_PROFILE ||--o{ COMPANY_PREFERENCE : scopes
    USER ||--o{ COMPANY_PREFERENCE : owns
    USER ||--o{ USER_AUTOMATION_PERMISSION : grants
    USER |o--o{ AUDIT_LOG : "acts in"
```

## Tables

| Table | Purpose | Key constraints and indexes |
|---|---|---|
| `accounts_user` | Email login, verification time, `token_version` for revocation | `email` unique |
| `accounts_consentrecord` | Purpose, notice version, granted and withdrawn times | One active (not withdrawn) record per user and purpose |
| `accounts_userdataexportrequest` | Export status and storage key | |
| `profiles_candidateprofile` | Headline, location, phone, experience level and its source, page limit, onboarding progress, current version | One per user |
| `profiles_verifiedprofessionalfact` | One claim: type, status (`unverified`, `verified`, `rejected`), origin, JSON payload, source resume version, source line span, issues | Unique live `(owner, fingerprint)`; index `(owner, status, fact_type)` |
| `profiles_profileversion` | Immutable snapshot of verified facts | Unique `(owner, version)` |
| `resumes_resume` | Title, master flag | One live master per user |
| `resumes_resumeversion` | Original file metadata, scan status, extraction status, attempts, extracted text, structured result | Unique `(resume, version_number)`; index `(owner, sha256)` for duplicate uploads |
| `preferences_careersearchprofile` | One job-search target with all preferences | Unique `(owner, name)`; one default per user |
| `preferences_companypreference` | Target or excluded company, optionally per search profile | Unique `(owner, search_profile, kind, normalized_name)`, plus a service check for the global (`NULL` profile) case |
| `preferences_userautomationpermission` | Scope, granted flag, grant and revoke times | Unique `(owner, scope)` |
| `audit_auditlog` | Append-only events; `actor` is nulled on account deletion, `actor_ref` keeps the bare UUID | Index `(actor, -created_at)`; model refuses update and delete |
| `token_blacklist_*` | simplejwt outstanding and blacklisted refresh tokens | |

## Phase 2: job discovery

### Ownership trade-off

Job listings are owned per user: when two users find the same posting, each gets their own `jobs_joblisting` row with its own source references. The alternative, one shared listing table plus a per-user state table, stores each posting once and refreshes it once. We chose per-user copies because:

- isolation stays the same as every other table (`owner_id` plus `for_user`), with no shared rows whose content one user's import could change for another;
- a user's link import, manual entry, merge, or rejection never affects anyone else;
- the account deletion cascade and the data export need no special cases.

The cost is duplicated storage and duplicated fetches of the same board when several users subscribe to it. That is acceptable at current scale; per-source rate limits are global, so providers do not see more traffic than the limit. If storage or fetch volume becomes a problem, a shared `job_posting` cache keyed by `(source_key, external_id)` can sit behind the per-user rows without changing the API.

### Entity relationships

```mermaid
erDiagram
    USER ||--o{ JOB_BOARD_SUBSCRIPTION : adds
    USER ||--o{ JOB_LISTING : owns
    JOB_LISTING ||--|{ JOB_SOURCE_REFERENCE : "seen at"
    JOB_LISTING ||--o{ JOB_DEDUPLICATION_RECORD : "listing"
    JOB_LISTING |o--o{ JOB_DEDUPLICATION_RECORD : "other_listing (nullable)"
    USER ||--o{ JOB_SEARCH_RUN : starts
    CAREER_SEARCH_PROFILE |o--o{ JOB_SEARCH_RUN : "query from (SET NULL)"
```

### Tables

| Table | Purpose | Key constraints and indexes |
|---|---|---|
| `jobs_jobboardsubscription` | A public ATS board (`source_key`, `board_token`, display `company_name`) the user wants searched | Unique `(owner, source_key, board_token)` |
| `jobs_joblisting` | One canonical job for one user: title, company and `company_key` (normalized), location, `work_mode`, employment type, experience and salary fields (null unless the posting states them), `skills` (JSON) and a lowercase `skills_text` copy for search, `description_text` (plain text only) and its SHA-256, `apply_url`, `source_url`, `canonical_url`, `ats_job_key` (`provider:job_id`), `primary_source_key`, `posted_at` (nullable, never the discovery time), `first_discovered_at`, `last_verified_at`, `last_accessed_at`, `last_access_error`, `last_reposted_at`, `status` (`active`, `stale`, `closed`, `unknown`), `user_state` (`discovered`, `saved`, `rejected`), save and reject times, rejection reason | Indexes `(owner, user_state)`, `(owner, posted_at)`, `(owner, company_key)`, `canonical_url`, `ats_job_key` |
| `jobs_jobsourcereference` | Provenance: one row per place a listing was seen (`source_key`, `external_id`, `source_url`, `fetched_at`, `payload_hash`). Several rows per listing after merges | Unique `(owner, source_key, external_id)`; FK to listing `ON DELETE CASCADE` |
| `jobs_jobdeduplicationrecord` | Why two listings are or may be the same job: `kind` (`exact`, `probable`), `score`, `reasons` (JSON), `decision` (`auto_merged`, `pending`, `duplicate`, `not_duplicate`). `other_listing` is null for `auto_merged` (the second copy was never created) and after a confirmed merge (the other listing is deleted) | Unique `(listing, other_listing)`; `listing` cascades, `other_listing` is `SET NULL` |
| `jobs_jobsearchrun` | One search: `query` (JSON), `status` (`pending`, `running`, `completed`, `completed_with_errors`, `failed`), per-source results (JSON list with code and message for failures), totals, start and completion times | FK to search profile `SET NULL` |

### Deduplication

1. **Exact (merged automatically):** same `(source_key, external_id)`; else same `canonical_url` (lowercase scheme and host, no `www.`, no fragment, tracking parameters such as `utm_*`, `gh_src`, `lever-source`, `gclid` removed, remaining query sorted, no trailing slash); else same `ats_job_key` (Greenhouse, Lever, and Ashby job ids parsed from their URLs, including `?gh_jid=`). The new source reference is attached to the existing listing and an `auto_merged` record is written.
2. **Probable (never merged automatically):** same normalized company (legal suffixes removed) and normalized title (abbreviations expanded, "(Remote)" removed), and either the same normalized location with description similarity ≥ 0.8 or similarity ≥ 0.9 (Jaccard over word 3-grams). A `pending` record is written; the user resolves it.
3. Repost: an exact match whose source states a later posting date sets `last_reposted_at`; `posted_at` keeps the first date.

## Fact fingerprints

`fingerprint = sha256(type + normalized payload)`; for skills only the normalized name counts. It makes re-extraction idempotent and keeps rejected claims from reappearing when the same resume is uploaded again.
