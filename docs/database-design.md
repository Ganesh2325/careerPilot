# Database Design

Status: schema for accounts and profiles, job discovery, agents and matching, resume tailoring, and applications. Company, outreach, interview, and integration tables are not built yet (see [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md)).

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

## Job discovery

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

## Agents and matching

Every table below is owned per user (`owner_id`, cascade on account deletion) and read through `for_user`. Workflow state lives in these rows, not in Celery: a restarted worker or a redelivered message finds the same state.

### Entity relationships

```mermaid
erDiagram
    USER ||--|| AGENT_SETTINGS : configures
    USER ||--o{ AGENT_CONVERSATION : has
    AGENT_CONVERSATION ||--o{ AGENT_MESSAGE : contains
    AGENT_CONVERSATION |o--o{ AGENT_WORKFLOW : "started from (SET NULL)"
    CAREER_SEARCH_PROFILE |o--o{ AGENT_WORKFLOW : "uses (SET NULL)"
    AGENT_WORKFLOW |o--o{ AGENT_MESSAGE : "about (SET NULL)"
    AGENT_WORKFLOW ||--o{ AGENT_TASK : runs
    AGENT_WORKFLOW ||--o{ AGENT_WORKFLOW_EVENT : emits
    AGENT_TASK ||--o{ AGENT_EXECUTION : "LLM calls"
    AGENT_TASK |o--o{ AGENT_WORKFLOW_EVENT : "about (SET NULL)"
    AGENT_WORKFLOW |o--o{ LLM_USAGE : "costs (SET NULL)"
    AGENT_TASK |o--o{ LLM_USAGE : "costs (SET NULL)"
    JOB_LISTING ||--o{ JOB_MATCH : "evaluated as"
    AGENT_WORKFLOW |o--o{ JOB_MATCH : "computed by (SET NULL)"
    CAREER_SEARCH_PROFILE |o--o{ JOB_MATCH : "for (SET NULL)"
```

### Tables

| Table | Purpose | Key constraints and indexes |
|---|---|---|
| `agents_agentsettings` | Per-user agent controls: `enabled_agents`, `enabled_sources` (empty = all), `max_jobs_per_run`, `min_match_score`, `max_shortlist`, `llm_explanations_enabled`, `daily_token_budget`, `concurrency`, `max_tailored_resumes` (default 3, 0-10) | One per user. Migration `agents.0002` adds `resume_tailoring` to existing `enabled_agents` lists |
| `agents_agentconversation` | Chat thread: `title`, `last_message_at` | Ordered by `last_message_at` |
| `agents_agentmessage` | One chat message: `role` (`user`, `assistant`, `system`), plain-text `content` (≤ 8,000), optional `workflow` | FK conversation cascade; workflow `SET NULL` |
| `agents_agentworkflow` | One request: `user_message`, `title`, `status`, `intent` (validated SearchIntent JSON), `intent_source`, `plan` (planned tasks), `report`, `settings_snapshot` (settings, provider, permission scope, sources at start), `profile_version`, `error`, `cancel_requested`, start and end times, `correlation_id`, `event_sequence` (last event number) | Index `(owner, status)` |
| `agents_agenttask` | One DAG node: `key`, `agent_name`, `title`, `stage`, `status`, `depends_on` (task ids), `run_on_partial`, `input`, `output`, `summary`, `error` (`code`, `message`, `retryable`), `attempt`, `max_attempts`, `idempotency_key`, `timeout_s`, `queued_at`, `next_retry_at`, start and end times, `sort_order` | Unique `(workflow, idempotency_key)` and `(workflow, key)`; indexes `(workflow, status)`, `(status, started_at)` for the sweeper |
| `agents_agentexecution` | One LLM call: provider, model, `prompt_name`, `prompt_hash`, `is_mock`, tokens, latency, `status` (`succeeded`, `failed`, `rejected_by_qa`), `error_code`, `request_digest` (SHA-256 of the request; the prompt text itself is not stored) | FK task cascade |
| `agents_agentworkflowevent` | Append-only progress events: `sequence`, `type`, optional task, `agent_name`, `payload` | Unique `(workflow, sequence)`; the sequence is allocated under a row lock on the workflow |
| `agents_llmusage` | Cost ledger: agent, provider, model, `is_mock`, tokens, `estimated_cost_usd` (decimal, 6 places) | Index `(owner, created_at)` for daily budgets |
| `jobs_jobmatch` | Fit estimate of one listing: `score`, `category`, full `report` (MatchReport JSON), `explanation_source`, `profile_version`, optional `search_profile` and `workflow`, `computed_at` | Unique `(owner, listing, profile_version, search_profile)`, plus unique `(owner, listing, profile_version)` where `search_profile` is null (NULLs are distinct in unique constraints); indexes `(owner, listing, -computed_at)`, `(owner, score)` |

Task outputs hold the user's verified-fact snapshot and job data needed by later steps. They are owned rows like any other: included in the data export and deleted with the account.

## Resume tailoring

### Entity relationships

```mermaid
erDiagram
    USER ||--o{ RESUME_GENERATION : owns
    JOB_LISTING |o--o{ RESUME_GENERATION : "for (SET NULL)"
    CAREER_SEARCH_PROFILE |o--o{ RESUME_GENERATION : "from (SET NULL)"
    AGENT_WORKFLOW |o--o{ RESUME_GENERATION : "created by (SET NULL)"
    RESUME_VERSION |o--o{ RESUME_GENERATION : "base master version (SET NULL)"
    RESUME_GENERATION ||--o{ RESUME_CHANGE : records
    RESUME_GENERATION |o--o| RESUME_VERSION : "saved as (SET NULL)"
    JOB_LISTING |o--o{ RESUME : "tailored for (SET NULL)"
```

### Tables

| Table | Purpose | Key constraints and indexes |
|---|---|---|
| `resumes_resume` (changed) | Adds `kind` (`uploaded` default, `tailored`) and `job` (nullable FK, `SET NULL`). A tailored resume groups every accepted version for one job, titled "{company} – {title}". It can never be the master. | Existing one-master constraint unchanged |
| `resumes_resumeversion` (changed use) | `kind=tailored` rows hold a PDF rendered by CareerPilot: `storage_key` `users/{uid}/resumes/{uuid}.pdf`, `sha256`, `size_bytes`, `content_type` `application/pdf`, `scan_status=clean`, `extraction_status=completed`, `extracted_text` (plain-text render), `extraction_result=null`, `facts_imported=0`, `page_count`. Extraction never runs on them and they are skipped by the duplicate-upload check. | |
| `resumes_resumegeneration` | One tailoring run for one job: `job`, `search_profile`, `workflow` (all nullable, `SET NULL`), `base_resume_version` (the master resume's latest version, reference only), `profile_version`, `options` (`page_limit`, `page_size`) and `options_hash` (SHA-256 of the sorted options), `status` (`pending`, `running`, `completed`, `failed`, `blocked`), `decision` (`reuse_original`, `tailored`), `decision_reason`, `original_document` (the master ResumeDocument at generation time), `document`, `keyword_coverage`, `quality`, `layout`, `original_layout`, `job_keywords` (the canonical required and preferred names used), `rephrase_findings` (rejected AI rewrites), `provider`, `model`, `is_mock`, `rephrasing_source` (`llm`, `none`), `error`, `accepted_at`, `saved_version` (`SET NULL`), `started_at`, `completed_at` | Indexes `(owner, job)`, `(owner, status)`. Reuse lookup: `(owner, job, profile_version, options_hash, status=completed)` |
| `resumes_resumechange` | One recorded change: `generation` (cascade), `order`, `type`, `section`, `target_id`, `before`, `after`, `reason`, `fact_ids`, `source` (`llm`, `deterministic`), `data` (what replay needs: the new order of ids or the new text; not exposed by the API), `reverted`, `revertible` | Unique `(generation, order)` |

### Design notes

- **Quality report as JSON.** The design lists a `ResumeQualityReport` model. It is stored as the `quality` JSON column on the generation instead: it is recomputed on every revert, restore, and accept against the current verified facts, nothing queries inside it, and keeping it on the row means it can never disagree with the document it describes.
- **Replay instead of patching.** `document` is always `apply_changes(original_document, non-reverted changes)`. Reverting a change flips `reverted` and recomputes; nothing edits `document` directly, so a revert can never leave a half-applied edit.
- **Immutable originals.** Uploads are never written to by tailoring. Accepting writes a new `ResumeVersion`; deleting a generation leaves that version in place.
- **Privacy.** Every table is owned (`owner_id`, cascade). The data export includes `resume_generations` and `resume_changes`; account deletion removes the rows and every stored file, including tailored PDFs (they are `ResumeVersion` rows, whose keys are collected before deletion).

## Applications

All tables have `owner_id` (cascade on account deletion) and are included in the data export. No application file is stored: cover letter exports are rendered on request.

| Table | Contents | Constraints and indexes |
|---|---|---|
| `applications_jobapplication` | `job_id` (set null), `reference`, copied job identity (`canonical_url`, `ats_job_key`, `company_key`, `title_key`, `location_key`), `status`, `readiness`, `quality`, snapshots, resume version and generation, preparation lease (`preparation_token`, `preparation_lease_expires_at`, `preparation_attempts`, `preparation_options`), timestamps, follow-up, notes | One active application per `(owner, job)` (not `withdrawn` or `rejected`); unique `(owner, reference)`; indexes on status, URL, ATS key, company+title |
| `applications_coverletter` | Versions with `text`, `tone`, `length`, `source` (`template`, `llm`, `user`), findings | Unique `(application, version)` |
| `applications_applicationdocument` | Resume and cover letter versions with checksums | Unique `(application, type, version)` |
| `applications_applicationquestion`, `applications_applicationanswer` | Questions and answers with source, classification, confirmation, fact ids | Unique `(application, key)`; one answer per question |
| `applications_applicationapproval` | Checksum, document versions, expiry, revocation, `reason` it ended | One `active` approval per application |
| `applications_applicationsubmissionattempt` | What the user reported (or a future adapter did) | Unique `(owner, idempotency_key)` |
| `applications_applicationstatushistory` | Every status change with its source and reason, and each restarted preparation | |
| `applications_applicationduplicatedecision` | A pair of applications you said are different vacancies | Unique `(first, second)`, smaller id first |

Migration `applications.0002` adds the lease columns and the approval `reason`; `0003` adds `retrospective` to submission attempts and the duplicate decision table. `criteria_snapshot` now holds only what the creating request stated (`{"request": {...}}`); rows written earlier have no such key, so only saved preferences apply to them.

- **Status writes.** Only `apps/applications/transitions.py` writes application, approval, attempt, and document statuses, as a compare-and-set on the previous value. The models refuse other writes.
- **Locking.** Approval, edits to answers, questions, the cover letter and the attached resume, preparation writes, and submission reports lock the application row (`SELECT ... FOR UPDATE` on PostgreSQL; SQLite transactions are `IMMEDIATE`, which allows one writer).
- **Lock order.** Owner row (creation, relink, duplicate decisions), then application rows, then the job listing row. Approval and submission reports lock the listing (`FOR NO KEY UPDATE`), so it cannot close while they decide. A confirmed merge locks the affected applications before writing listings.
- **One application per vacancy.** Creation holds the owner row lock while it looks for a strong match. The database constraint only covers one job record, so this rule depends on all creation going through `services.create_application`.
- **Conflicts.** Integrity errors, deadlocks, and serialization failures answer `409 conflict`; service functions retry deadlocks and serialization failures up to 3 times when they own the transaction.
- **Canonical URLs.** `ref`, `src`, and `source` parameters are kept when the value looks like an identifier (4 or more characters with a digit), and route fragments (`#/...`, `#!...`) are kept. URLs stored earlier are not rewritten.
- **Listing removal.** `job_id` becomes null and the copied identity stays, so duplicate detection keeps working.

## Fact fingerprints

`fingerprint = sha256(type + normalized payload)`; for skills only the normalized name counts. It makes re-extraction idempotent and keeps rejected claims from reappearing when the same resume is uploaded again.
