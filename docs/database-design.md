# Database Design

Status: Phase 1 schema. Later phases add job, application, agent, company, outreach, interview, and integration tables (see [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md)).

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

## Fact fingerprints

`fingerprint = sha256(type + normalized payload)`; for skills only the normalized name counts. It makes re-extraction idempotent and keeps rejected claims from reappearing when the same resume is uploaded again.
