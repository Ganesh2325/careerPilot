# CareerPilot: Security and Privacy

Status: Draft v0.1. This document describes engineering controls. It is not legal advice; the privacy section needs review by counsel before launch.

## 1. Assets

| Asset | Sensitivity | Where it lives |
|---|---|---|
| Resume files and extracted text | High (contact details, employment and education history) | Object storage (files), Postgres (text, facts) |
| Verified professional facts | High | Postgres |
| Work authorization, sponsorship, salary expectations | High | Postgres, only when the user enters them |
| Account credentials | Critical | Postgres (Argon2 hashes only) |
| Third-party OAuth tokens (not built yet) | Critical | Postgres, application-layer encrypted |
| LLM provider keys, signing keys | Critical | Environment / secret manager only |
| Generated documents, outreach drafts | High | Object storage, Postgres |
| Audit logs | Medium | Postgres, append-only |

## 2. Trust boundaries and threats

```mermaid
flowchart LR
    B[Browser] -- TLS --> API
    X[Extension] -- TLS, scoped token --> API
    API --> DB[(Postgres)]
    API --> OS[(Object storage)]
    W[Workers] --> DB
    W -- SSRF-safe client --> EXT[External sites and APIs]
    W -- data-minimized prompts --> LLM[LLM providers]
```

| Threat | Control |
|---|---|
| Account takeover | Argon2id hashing, login throttling per IP and per account, generic auth error messages, email verification, short-lived access tokens, refresh rotation with reuse detection (reuse revokes the token family) |
| Cross-user data access (IDOR) | Every query is filtered by owner in the service layer; object lookups use `get_object_or_404(Model, pk=..., owner=user)`; UUID primary keys; isolation tests per endpoint |
| Malicious upload | Content-based type detection, extension allowlist, 5 MB limit, macro-enabled Office rejected, decompression limits for DOCX, optional ClamAV scan before parsing, parsing in a worker with time limits, files never served from the API origin with an executable content type |
| XSS | React escaping; no `dangerouslySetInnerHTML` on user or external content; strict Content Security Policy; extracted text rendered as text |
| CSRF | Refresh cookie is `SameSite=Lax` and scoped to `/api/v1/auth/`; the refresh endpoint also requires a custom header; other endpoints use bearer tokens, not cookies |
| SQL injection | ORM only; raw SQL forbidden unless parameterized and reviewed |
| SSRF | All outbound fetches of user-supplied or external URLs go through `common/security/url_safety.py`: http/https only, no embedded credentials, ports 80 and 443 only, DNS resolved and every address checked against private, loopback, link-local, multicast, reserved, and cloud metadata ranges; redirects re-validated per hop; response size and time limits |
| Prompt injection | See [AGENT_ARCHITECTURE.md](AGENT_ARCHITECTURE.md#8-prompt-injection-defense). Agents that read external content hold no side-effect tools; approvals and submissions require an authenticated user request |
| Secrets leakage | Secrets only in environment or secret manager; the logging redaction filter masks known keys and bearer or JWT strings (`password`, `token`, `authorization`, `secret`, `api_key`, `cookie`) and never logs request bodies for upload, auth, or profile endpoints |
| Abuse of automation | Auto-submit and outreach sending are off by default; per-user daily limits; per-source rate limits |
| Dependency vulnerabilities | Pinned dependencies, Dependabot, `pip-audit` and `npm audit` in CI |

## 3. Authentication and sessions

- Email + password with Argon2id. Minimum length 10, checked against Django's common-password list and user-attribute similarity.
- Access JWT lifetime 10 minutes, held in memory by the frontend. Refresh JWT lifetime 7 days, `HttpOnly`, `Secure`, `SameSite=Lax`, path `/api/v1/auth/`, rotated on every use and blacklisted after rotation.
- Logout blacklists the refresh token and clears the cookie.
- Password reset tokens are single-use, expire in 1 hour, and the reset endpoint responds the same way whether or not the email exists.
- Google OAuth (when configured) uses authorization code flow with PKCE and `state`. Only the verified email and name are stored.
- Users never type passwords for third-party services into CareerPilot. Third-party access uses OAuth or the user's own browser session.

## 4. Authorization

- Default DRF permission is `IsAuthenticated`. Unverified accounts can complete onboarding but cannot start agent workflows.
- Service functions take the acting user and enforce ownership themselves, so Celery tasks and future callers cannot skip the check.
- Celery tasks receive `user_id` and object IDs and re-load objects with the owner filter.
- Protected state changes (application status, approvals) are only reachable through service functions that run the state machine. Serializers expose these fields as read-only.
- Django admin is restricted to staff, served on a separate path, and does not list extracted resume text.

## 5. File handling

1. Request size limit enforced by the server and Django (`DATA_UPLOAD_MAX_MEMORY_SIZE`, `FILE_UPLOAD_MAX_MEMORY_SIZE`).
2. Bytes are read once, SHA-256 computed, type detected by content (`apps/resumes/extraction/file_validation.py`).
3. Stored under `users/{user_uuid}/resumes/{random_uuid}` with server-side encryption. The original filename is kept only as metadata, after sanitizing.
4. Scan status recorded: `clean`, `infected`, `scan_skipped`, `scan_failed`. Infected files are deleted and the user is told.
5. Downloads use short-lived presigned URLs with `Content-Disposition: attachment`.

## 6. Data protection at rest and in transit

- TLS everywhere in production, HSTS, secure cookies.
- Postgres and object storage encrypted at rest by the provider.
- OAuth tokens and other integration secrets additionally encrypted with Fernet keys from the environment; `MultiFernet` supports rotation.
- Backups encrypted and covered by the same retention schedule.

## 7. Logging and audit

- Logs are JSON with `request_id`, `workflow_id`, `task_id`, `user_id` (UUID only). No resume text, prompt bodies, LLM outputs, tokens, or passwords.
- `AuditLog` (append-only) records: sign-in, failed sign-in, password change, email verification, resume upload and deletion, fact verification, preference changes, permission grants and revocations, approvals, submissions, exports, deletion requests.
- LLM prompts and outputs needed for debugging are stored on `AgentExecution` records (owned by the user, deleted with their data), not in logs.

## 8. AI provider data handling

- Only the fields an agent needs are sent. Contact details are replaced with placeholders in prompts where the task does not need them (for example matching).
- Provider accounts must be configured with no training on submitted data and the shortest available retention. The provider and model for every call are recorded in the `LLMUsage` ledger.

### 8.1 Orchestrator as built

- **What is sent.** Intent parsing sends the user's chat message and today's date. Match explanations send the job's id, location, work mode, and stated experience range; the job title, company, and description inside an untrusted-content block; the candidate's verified skills, experience entries (title, organization, dates, up to four bullets), projects, and certifications, each tagged with its fact ID; and the code-computed assessment. The report writer sends counts, the interpreted request, skill-gap names, the candidate's verified skill names, and shortlisted titles and companies (untrusted block). Contact details (name, email, phone, links), summaries, unverified or rejected facts, salary expectations, and work-authorization answers are never sent; the profile snapshot that feeds prompts does not contain them.
- **Only verified facts.** The profile tool reads `status=verified` facts only. The QA filter discards any explanation that cites a fact ID outside that set or claims a skill or years of experience the facts do not support.
- **What is stored.** No prompt text is stored or logged. `AgentExecution` keeps the provider, model, prompt-file hash, a SHA-256 digest of the request, token counts, latency, and status. Model outputs that pass validation are stored inside the user's task outputs, matches, and reports; all of these are owned rows, included in the data export, and deleted with the account.
- **Key handling.** `GEMINI_API_KEY` is read from the environment only (`.env.example` ships it empty with a warning not to commit it). It is sent in the `x-goog-api-key` header, never in a URL. Error messages built by the adapter contain the HTTP status and Google's status word, never the provider's free text, the request, or the key; the adapter also scrubs the key from any transport error and suppresses exception chaining. The provider's `repr` omits the key. The health check reports only whether a key is configured. Tests use a fake transport and a dummy key and assert the key never appears in exceptions.
- **Fixed endpoint.** The Gemini host is a constant; model names come from configuration and must match a strict pattern; redirects are refused; responses are capped at 2 MB.
- **Mock provider.** Without a key the mock provider is used. It is labeled `mock` in the workflow, usage, health, and report, and outputs produced through it are labeled `rules` or `deterministic`, never `llm`.
- **Limits.** Per-user daily token budget, per-run job limit, shortlist size, and concurrency (`AgentSettings`); throttle `agent_chat` (60/hour). Spending the budget switches to deterministic output instead of failing.

### 8.2 Resume tailoring as built

- **What is sent.** Only when a real model is configured and a tailored resume is generated: up to 8 of the candidate's verified bullet texts (each with an opaque bullet id) and the job's keyword names from the skill taxonomy. Contact details, the summary, item headings and dates, and the job description, title, and company are not sent (a bullet can still name something it already says). The mock provider makes no call.
- **What is stored.** Generated documents, change history, and gate results are owned rows (`resumes_resumegeneration`, `resumes_resumechange`); accepted PDFs are stored under `users/{uid}/resumes/`. Both are in the data export and are deleted with the account. Tailor, accept, revert, restore, and export are audit-logged.

### 8.3 Applications as built

- CareerPilot submits nothing: no submission adapter is registered and there is no browser extension. `submitted` records what the user reports, with a confirmation reference.
- Status changes go only through `apps/applications/transitions.py`, which validates the transition, compares and sets the previous value, and writes history and audit rows (approvals and submission attempts: audit rows). Model guards refuse bulk updates, direct creation of approvals and attempts, and saving a changed status; a static test fails if another module writes one. These guards prevent programming mistakes. They do not stop code that deliberately uses the base manager or raw SQL, or anyone with database access.
- Approval recomputes the checksum and changes the status in one transaction holding the application row lock, which package edits also take. Reporting a submission re-checks expiry and checksum under the same lock.
- A preparation holds a lease token; a worker that lost it, or whose application was withdrawn, writes nothing to the application.
- `E2E_TESTING` (default false) enables the `e2e_expire_approval` management command for browser tests. Leave it unset in deployments.
- Approval is an owner-only API call bound to a checksum of the resume, cover letter, and answers. It expires (`APPLICATION_APPROVAL_TTL_DAYS`, default 7), can be revoked, and is invalidated by any change. Agents have no tool for it.
- Sensitive answers (work authorization, sponsorship, citizenship, disability, demographics, criminal history, declarations, salary, availability) come only from the user's own preferences or input and must be confirmed per application. Detection of user-added questions is label-based.
- The cover letter prompt contains verified facts other than contact details and salary or eligibility preferences.
- An approval is revalidated against the job rules under the application and listing row locks (see [api-reference.md](api-reference.md#approval-validity)). A report of a submission already made is recorded as `retrospective` and never claims CareerPilot submitted.
- Events are written to the `careerpilot.events` logger and the audit log with the request id: `applications.approval_expired` and `approval_invalidated` (reason code), `listing_unavailable` (when it ends an approval or a preparation recovery), `suspected_duplicate`, `preparation_failed_repeatedly`, `submission_unreconcilable`, and `concurrency.conflict`. They carry ids and codes only. Application preparation failures log the exception type, not its text. Other unhandled API errors still log a traceback, which could quote input values.
- Application data is in the export and is removed with the account.

## 9. Privacy

### 9.1 India: DPDP Act 2023 and DPDP Rules 2025

The DPDP Rules were notified on 13 November 2025 with staged commencement. Data Protection Board provisions applied immediately, Consent Manager provisions from 13 November 2026, and the main obligations on Data Fiduciaries (notice, security safeguards, breach notification, retention, children's data, data principal rights) from 13 May 2027 ([PIB release](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2190014&lang=2&reg=3), [timeline summary](https://legismith.com/dpdp-rules-2025-timeline/)). Content was rephrased for compliance with licensing restrictions. Counsel must confirm the dates and obligations in force at launch.

Engineering requirements derived from this:

| Obligation | Implementation |
|---|---|
| Standalone, plain-language consent notice stating purposes | Consent screen at sign-up and before each new processing purpose (resume processing, LLM processing, each integration). `ConsentRecord` stores notice version, purpose, timestamp, and withdrawal. |
| Purpose limitation and data minimization | Fields collected only when a feature needs them. Sensitive eligibility fields are optional and never inferred. |
| Withdrawal of consent as easy as giving it | Settings page toggles per purpose; withdrawal stops the related processing and triggers deletion where applicable. |
| Data principal rights (access, correction, erasure, grievance, nomination) | Export (JSON + original files), in-place correction, account and resume deletion, grievance contact in the app and privacy notice. |
| Reasonable security safeguards | Sections 2 to 7 of this document. |
| Breach notification to the Board and affected users | Incident runbook with notification steps and templates; audit logs support scoping. |
| Retention limits | Retention schedule below, enforced by scheduled purge jobs. |
| Children's data | Sign-up restricted to 18+ unless verifiable parental consent is implemented. |

### 9.2 Other jurisdictions

Before accepting users from the EU/UK (GDPR / UK GDPR) or US states with comprehensive privacy laws, review lawful basis, cross-border transfer mechanisms, data processing agreements with LLM and hosting providers, and automated decision-making rules. Job matching here only ranks opportunities for the user and does not make decisions about the user, but this still needs to be assessed.

### 9.3 Retention schedule (proposed)

| Data | Retention |
|---|---|
| Account and profile | Until account deletion |
| Uploaded resumes and generated documents | Until the user deletes them or the account; soft-deleted items purged after 30 days |
| Agent execution records with prompts and outputs | 90 days, then summarized (counts, costs) and purged |
| Job listings (not personal data) | 180 days after last verification |
| Audit logs | 1 year |
| Backups | 30 days rolling |

### 9.4 Deletion

Account deletion is a two-step request (confirm by email or re-authentication). It revokes integrations, deletes object storage files, deletes or anonymizes database rows, and records the completion in an audit entry that holds no personal data beyond the user UUID.

## 10. External platform compliance

- Each job source has a documented access method, terms review date, rate limit, and failure policy before it can be enabled.
- No CAPTCHA solving, no anti-bot evasion, no login automation for third-party sites, no LinkedIn account automation or private profile scraping, no guessed email addresses.
- Where automation is not permitted, the product offers an assisted workflow: prepared answers, documents, and a direct link for the user to complete the application.

## 11. Browser extension (not built yet)

- Host permissions limited to supported ATS domains; other pages need an explicit user click (`activeTab`).
- Never reads password or payment fields, never sends browsing history, never clicks final submit controls.
- Authenticates with a short-lived token scoped to autofill reads, obtained through the web app; nothing long-lived in extension storage.
- One-click disable in the popup and in the web app.
