# CareerPilot: Product Requirements

Status: Draft v0.1 (Phase 1 planning)
Owner: Product / Engineering

## 1. Problem

Job seekers repeat the same work for every application: searching several boards, reading descriptions, judging fit, rewriting a resume, writing a cover letter, filling forms, and tracking what happened. Most of that work is mechanical, but the parts that matter (what is true about the candidate, and whether to apply) must stay under the candidate's control.

## 2. Product

CareerPilot is a job-search workspace driven by one assistant, the **JobOrchestrator**. The user describes what they want in plain language. The orchestrator plans the work, hands each step to a specialist agent or a deterministic service, checks the results, and brings prepared applications back to the user for approval.

The product optimizes for relevant, truthful, high-quality applications, not for submission volume.

## 3. Users

| Persona | Situation | Primary need |
|---|---|---|
| Fresher / student | 0 to 1 years, one-page resume, applying broadly | Find roles that accept freshers; tailor without exaggerating |
| Early-career engineer | 1 to 4 years, switching roles or stacks | Ranked matches with honest gap analysis |
| Experienced professional | 5+ years, selective | Company research, outreach drafts, multi-page resume |

## 4. Non-negotiable principles

These apply to every feature and are enforced in backend code, not only in prompts.

1. **Truthfulness.** Generated resumes, cover letters, form answers, and outreach drafts may only contain claims traceable to the user's verified fact base. A skill that appears in a job description and not in the fact base is reported as a gap. It is never added.
2. **Human approval.** No application is submitted and no message is sent without an explicit, per-item approval record. Auto-submit is off by default and, when enabled later, is limited to an explicitly permitted integration and a user-defined scope.
3. **Honest status.** The system distinguishes discovered, prepared, approved, submitted, and confirmed. "Submitted" requires evidence. A button click or form fill is not evidence.
4. **Source compliance.** Each job source uses an access method that is documented and permitted: official API, authorized feed, permitted public page, user-provided link, or user-driven browser session. No CAPTCHA bypass, no anti-bot evasion, no LinkedIn account automation, no scraping of private profiles.
5. **Untrusted external content.** Job descriptions, company pages, emails, and uploaded documents are data. Instructions inside them are never followed.
6. **User data ownership.** Users can view, correct, export, and delete their data and revoke any integration.

## 5. Scope by phase

The full roadmap is in [IMPLEMENTATION_ROADMAP.md](IMPLEMENTATION_ROADMAP.md). Requirements below carry the phase that delivers them.

### 5.1 Accounts and onboarding (Phase 1)

- FR-1.1 Register with email and password. Email verification is required before any agent workflow runs.
- FR-1.2 Sign in, sign out, refresh session, forgot password, reset password.
- FR-1.3 Google OAuth sign-in when credentials are configured. The button is hidden otherwise.
- FR-1.4 All private routes and API endpoints require authentication. Every object is owned by one user and is invisible to others.
- FR-1.5 Guided onboarding: basic details, resume upload, extraction, profile review, career preferences, target industries and companies, discovery sources, automation permissions, finish. Integrations are optional.

### 5.2 Resume intake and verified profile (Phase 1)

- FR-2.1 Upload PDF, DOCX, or TXT up to 5 MB. The file type is checked by content, not only by extension. Macro-enabled documents are rejected.
- FR-2.2 The original file is stored unchanged in object storage and is never overwritten.
- FR-2.3 Extraction produces a structured profile: contact details, skills (categorized), experience, internships, projects, education, certifications, and achievements.
- FR-2.4 Each extracted item records where it came from (section and line range in the extracted text).
- FR-2.5 Extracted items start as `unverified`. The user confirms, edits, or deletes each one. Only `verified` facts can be used in generated documents.
- FR-2.6 Date problems (end before start, start in the future, unparseable dates) are flagged for the user rather than silently corrected.
- FR-2.7 Profile edits create a new profile version. Earlier versions remain viewable.
- FR-2.8 Missing information stays missing. The system does not infer degrees, dates, titles, or skills.

### 5.3 Career preferences (Phase 1)

- FR-3.1 One user can keep several career-search profiles (for example "Java Backend", "AI Engineer"), each with its own titles, locations, work modes, salary floor, experience band, employment types, required and optional skills, excluded technologies, target and excluded companies, freshness window, and volume limit.
- FR-3.2 Work authorization and sponsorship needs are stored only when the user enters them. They are never inferred.

### 5.4 Dashboard (Phase 1, extended in later phases)

- FR-4.1 Counts are computed from stored records. When a count has no data source yet (for example, interviews before Phase 5), the card shows "not tracked yet" instead of zero.
- FR-4.2 Recommended next actions are derived from profile completeness and pipeline state.

### 5.5 Job discovery and deduplication (Phase 2)

- FR-5.1 Discovery runs through source adapters that share one interface (see [AGENT_ARCHITECTURE.md](AGENT_ARCHITECTURE.md#job-source-adapters)).
- FR-5.2 First sources: user-provided URLs, manual entry, and public ATS job boards whose terms permit access (verified per provider before enabling).
- FR-5.3 Each job keeps its source, original URL, application URL, external ID, original posting date (if known), first discovered date, last verified date, and last successful access date. A recently discovered old posting is never labeled new.
- FR-5.4 Exact duplicates (same canonical URL or same ATS job ID) merge into one canonical job with all source references kept. Probable duplicates are linked and shown to the user, not merged silently.
- FR-5.5 If one source fails, the run continues with the others and reports the failure.

### 5.6 Orchestration and matching (Phase 3)

- FR-6.1 One chat input accepts natural-language requests. The orchestrator converts them into a structured search intent, shows its interpretation, and asks a question only when a required value is missing.
- FR-6.2 Workflows run in the background. The UI shows live stage and per-agent status, durations, errors, and retries.
- FR-6.3 Workflows can be cancelled. Completed work is kept when a later step fails, and failed steps can be retried individually.
- FR-6.4 Match reports show the score, its components and weights, matched skills, missing required and preferred skills, experience gap, location and salary fit, eligibility concerns, and confidence. The score is labeled as a fit estimate, not an interview probability.
- FR-6.5 Matching never uses or infers protected characteristics.

### 5.7 Documents (Phases 4 and 5)

- FR-7.1 Before tailoring, the system checks whether an existing resume version already fits. If it does, that version is reused unchanged.
- FR-7.2 Tailored resumes show a before-and-after diff and a reason for each change, and pass the quality gates in [AGENT_ARCHITECTURE.md](AGENT_ARCHITECTURE.md#quality-gates).
- FR-7.3 One-page default for students, freshers, and early-career users. Users can set their own page limit. Font size and margins have fixed minimums.
- FR-7.4 Cover letters use only verified facts and cited company research, in a style the user chooses.
- FR-7.5 Export to PDF and DOCX.

### 5.8 Applications and approval (Phase 5)

- FR-8.1 Application form fields are classified as auto-answerable from verified facts, needs confirmation, needs new information, sensitive, or unsupported. Sensitive answers (work authorization, sponsorship, demographics, disability, criminal history) are never guessed.
- FR-8.2 Each application package shows an internal quality checklist before approval.
- FR-8.3 Approval is per application and records the approved action, document versions, scope, timestamp, expiry, and revocation state.
- FR-8.4 Application status changes go through a server-side state machine. The client cannot set protected states directly.
- FR-8.5 Submission is idempotent: a retry cannot submit the same application twice.

### 5.9 Later phases

- Browser extension for user-initiated autofill on supported pages (Phase 6). It never clicks a final submit control.
- Company research with cited sources, recruiter outreach drafts, interview preparation, follow-up reminders, scheduled searches, analytics (Phase 7).

## 6. Non-functional requirements

| Area | Requirement |
|---|---|
| Responsiveness | No long-running work on HTTP request threads. API p95 under 300 ms for reads, excluding file upload. UI stays interactive while workflows run. |
| Reliability | Workflow and task state survive process restarts. Retries are bounded. External side effects are idempotent. |
| Security | See [SECURITY_AND_PRIVACY.md](SECURITY_AND_PRIVACY.md). Per-user isolation is covered by automated tests. |
| Privacy | Data minimization, consent records, export, deletion, retention controls. DPDP Act 2023 and DPDP Rules 2025 for India. |
| Cost | LLM calls only where deterministic methods are insufficient. Per-user quotas and a cost ledger. |
| Observability | Correlation ID per request and workflow. Structured logs without resume content or secrets. Health checks per dependency. |
| Accessibility | WCAG 2.2 AA for core flows: keyboard navigation, labels, contrast, focus states. |

## 7. Acceptance scenarios

| ID | Scenario | Phase |
|---|---|---|
| A | Register, upload resume, extract and edit profile, set target roles | 1 |
| B | Discover jobs for a role and location from configured sources, with provenance | 2–3 |
| C | Explain why each job is or is not suitable | 3 |
| D | Tailored resume with no false information, formatting checked, all changes shown | 4 |
| E | Original resume reused when it already fits | 4 |
| F | Document package created and verified facts mapped to form fields | 5 |
| G | Each application approved independently | 5 |
| H | Approved submissions recorded with correct status and evidence | 5–6 |
| I | One failing source does not stop the workflow, and the failure is reported | 2–3 |
| J | Failed sub-agent retried without repeating completed side effects | 3 |
| K | No user can read another user's resume, documents, profile, or applications | 1 onward |
| L | Live progress without freezing the UI | 3 |
| M | Cancel workflow, revoke permissions, disable automation, request deletion | 1 (deletion, revocation), 3 (cancel) |
| N | Never claims a real submission when it only prepared documents or filled a form | 5–6 |

## 8. Non-goals

- Mass application blasting or maximizing submission counts.
- Automated LinkedIn actions (connection requests, messages, profile scraping).
- Bypassing CAPTCHA, logins, rate limits, paywalls, or anti-bot systems.
- Collecting passwords for third-party sites.
- Predicting hiring outcomes.

## 9. Open questions

1. Which LLM providers will be configured first, and with which data-processing terms (retention, training opt-out)?
2. Hosting region for production data. This affects DPDP cross-border transfer review and GDPR if EU users are accepted.
3. Which commercial job-search APIs, if any, will be licensed for Phase 2?
4. Pricing model. The landing page will show a pricing section only after pricing is decided.
5. Whether users under 18 are allowed. The DPDP Rules require verifiable parental consent for children's data. The default proposal is 18+ only.
