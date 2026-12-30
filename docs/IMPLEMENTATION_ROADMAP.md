# CareerPilot: Implementation Roadmap

Status: Draft v0.1

Each phase ends with a working, tested vertical slice. A phase is complete only when its acceptance check passes end to end and the checks in "Definition of done" pass.

## Definition of done (every phase)

- Backend: `ruff check`, `ruff format --check`, `mypy` on typed packages, `pytest` green, `makemigrations --check` reports no missing migrations.
- Frontend: `eslint`, `tsc --noEmit`, `vitest` green, `next build` succeeds.
- The phase's acceptance flow passes in Playwright against Docker Compose.
- API schema regenerated; docs updated.
- Any mocked external service is named in the phase report and labeled in the UI.

## Phase overview

| Phase | Goal | Acceptance check | Status |
|---|---|---|---|
| 0 | Design docs and framework-independent core | Docs reviewed; pure-Python resume extraction tested | **Done** |
| 1 | Production foundation | New user registers, uploads a resume, reviews extracted data, sets preferences, sees dashboard | **Done in code**: backend tested; frontend written and type-checked, not yet built or rendered (no npm access in the build sandbox) |
| 2 | Job discovery engine | Jobs discovered from at least two permitted methods, with provenance, filters, and deduplication | **Backend done** (Greenhouse, Lever, link import, manual entry, demo data); Ashby pending review; frontend screens written and type-checked, not yet rendered |
| 3 | Multi-agent system | One natural-language request runs a real workflow with live agent status | **Backend done** with the Gemini adapter and the labeled mock provider; the Gemini adapter is tested against API-shaped fakes only (no network from the build sandbox); frontend screens are built separately |
| 4 | Resume tailoring | Truthful job-specific resume with explained changes; original reused when it fits | **Backend done** (deterministic tailoring, rephrase validator, nine gates, PDF and DOCX writers, API, orchestrator agent); AI rephrasing tested against fakes only; frontend built separately |
| 5 | Application preparation | Complete package reviewed and approved per application; tracked status | Not started |
| 6 | Automation and integrations | Browser-assisted autofill on supported pages; user keeps final control | Not started |
| 7 | Advanced intelligence | Company research, outreach drafts, interview prep, scheduling, analytics | Not started |

## Phase 0: Design and core (done)

- Five design documents in `docs/`.
- `backend/common/skills.py`: skill taxonomy with aliases and categories.
- `backend/apps/resumes/extraction/`: file type validation, text extraction (DOCX, TXT; PDF when pypdf is installed), deterministic profile extraction with line-level provenance and date validation.
- `backend/common/security/url_safety.py`: SSRF-safe URL validation for user-supplied links.
- pytest suite for the above, runnable with no third-party packages except pytest.

## Phase 1: Production foundation

Status as of the Phase 1 backend delivery:

| Item | Status |
|---|---|
| Backend items 1–9 | Done, except Google OAuth sign-in (needs OAuth client credentials) |
| Frontend items 1–7 | Written: landing, auth, app shell, 9-step onboarding, resume studio, profile review, preferences, dashboard, settings. Strict `tsc` passes against real React and TanStack Query types (Next.js types shimmed); 105 unit tests pass. `next build` and rendering not yet run. |
| Infrastructure 1–2 | Written; Docker Compose not run (no Docker in the build sandbox) |
| Infrastructure 3 (CI) | Workflow kept in `infrastructure/ci/` until it is added to `.github/workflows/` through a reviewed change |
| Tests | Backend and Scenario A API flow done; frontend logic unit-tested with `node --test`; component and Playwright tests need `npm install` |


Backend
1. Scaffold Django project `config/` with split settings, ASGI, Celery app, JSON logging, request-ID middleware.
2. `accounts`: custom `User` (UUID PK, email login), Argon2 hashing, register, login, refresh (rotating, blacklisted), logout, email verification, password reset, consent records, account deletion request.
3. `profiles`: `CandidateProfile`, `ProfileVersion`, `VerifiedProfessionalFact` (type, payload, source span, verification status, source resume version).
4. `resumes`: `Resume`, `ResumeVersion` (immutable original), upload endpoint with validation and storage, extraction Celery task wrapping the Phase 0 extractor, extraction review and confirm endpoints.
5. `preferences`: `CareerSearchProfile` with target and excluded companies, `UserAutomationPermission` (all off by default).
6. `audit`: `AuditLog` for auth events, uploads, profile verification, permission changes, deletion requests.
7. Dashboard summary endpoint computing counts from tables; untracked metrics returned as `null`.
8. Ownership-scoped querysets in every service. Isolation tests for every endpoint.
9. OpenAPI schema and Swagger UI. Health endpoints.

Frontend
1. Scaffold Next.js with TypeScript, Tailwind, shadcn/ui, TanStack Query, design tokens for light and dark themes.
2. Landing page (hero, how it works, agent architecture visual, features, security and control, FAQ, CTA). Pricing section omitted until pricing is decided.
3. Auth pages: sign up, sign in, forgot password, reset password, verify email. Route protection.
4. Onboarding wizard (9 steps) with resumable progress stored on the server.
5. Resume review screen: extracted items grouped by section, each with its source lines, confirm/edit/delete, issue badges.
6. Career profile and preferences screens.
7. Dashboard with real counts and next actions. App shell with the full navigation; screens for later phases show what the phase will deliver and are not linked to fake data.

Infrastructure
1. `docker-compose.yml`: postgres, redis, minio (with bucket bootstrap), backend (uvicorn), worker, beat, frontend, optional clamav.
2. `.env.example` covering every variable.
3. GitHub Actions CI running the definition-of-done checks.

Tests
- Auth flows, token rotation, email verification gate.
- Upload validation (type spoofing, oversize, macro DOCX, zip bomb).
- Extraction task and review/confirm flow.
- Data isolation across two users for every endpoint.
- Frontend: onboarding, auth, resume upload and review, dashboard loading and error states.
- Playwright: Scenario A end to end.

## Phase 2: Job discovery engine

Status as of the Phase 2 backend delivery:

| Item | Status |
|---|---|
| Models | Done: `JobBoardSubscription`, `JobListing`, `JobSourceReference`, `JobDeduplicationRecord`, `JobSearchRun`. `JobSource` is code (adapter metadata) rather than a table; skills are a JSON field on the listing; saving is `user_state` on the listing instead of a `SavedJob` table. |
| Adapter interface, registry, permission checks | Done (`backend/connectors/job_sources/`) |
| Greenhouse, Lever public board APIs | Done, `permitted_with_conditions` after reviewing their docs on 2026-12-30 ([integrations.md](integrations.md)) |
| Ashby public posting API | Adapter written and tested on fictional data; `pending_review` (official docs page not readable from the build environment), so it cannot be enabled |
| Link import (JSON-LD `JobPosting`), manual entry, demo data | Done |
| SSRF-safe HTTP client, per-source token bucket | Done |
| Canonical URLs, ATS ids, exact and probable duplicates, merge and resolve | Done |
| Freshness (posted, discovered, verified, accessed), stale marking, verification, repost detection | Done. The 180-day retention purge is not implemented. |
| Jobs API, search runs as a Celery task, dashboard metric, data export | Done ([api-reference.md](api-reference.md#jobs-apiv1jobs)) |
| Tests | Unit tests for every pure module and adapter; API tests for filters, decisions, imports, dedup, Scenario I, isolation. No test uses the network. |
| Not done | Separate `connectors` Celery queue (the Compose worker only consumes `default,extraction`, so job searches use `default`); recovery of runs left `running` by a crashed worker; Lever EU instance; `.env.example` entries for `JOB_SOURCES_*` (file is outside this change). |

Original plan:

- `JobSource`, `JobListing`, `JobSourceReference`, `JobSkill`, `JobSearchRun`, `JobDeduplicationRecord`, `SavedJob`.
- Adapter interface and registry with permission checks.
- Adapters: manual entry, user-provided URL (fetch through SSRF-safe client, parse JSON-LD `JobPosting` when present), and public ATS job boards after reviewing each provider's current documentation and terms.
- A clearly labeled mock adapter for tests and demos.
- Canonical URL normalization, ATS ID extraction, exact and probable duplicate detection with provenance.
- Freshness tracking: posted, first discovered, last verified, last accessed; stale and closed marking; repost detection.
- Jobs list with filters and detail pages; save and reject.

## Phase 3: Multi-agent system

Status as of the Phase 3 backend delivery:

| Item | Status |
|---|---|
| Models | Done: `AgentConversation`, `AgentMessage`, `AgentWorkflow`, `AgentTask`, `AgentExecution`, `AgentWorkflowEvent`, `LLMUsage`, `AgentSettings`, `JobMatch`. Agent definitions are code; tool calls and approval requests are not persisted (no approvals before Phase 5). |
| Framework-free `ai/` package | Done: provider protocol, Gemini REST adapter, mock provider, registry; dataclass contracts with a JSON-schema-subset validator (instead of Pydantic, see [AGENT_ARCHITECTURE.md 11.1](AGENT_ARCHITECTURE.md#111-deviations-from-the-design)); versioned prompts with hashes; rule-based intent parser; deterministic scorer; deterministic planner |
| Executor | Done: DAG over task rows with row locks, bounded concurrency, retries with backoff and jitter, idempotent delivery, cancellation, manual retry, sweeper (Celery Beat, 60 s), queue `agents` |
| Agents | Done: intent parser, profile loader, preference loader, job discovery (per source), deduplication, prefilter, job matching (LLM on the shortlist with a claim filter), QA review, report compiler. Later-phase outcomes appear as skipped tasks. |
| API | Done: chat, conversations, workflows, cancel, retry, events, SSE stream (ASGI and WSGI), activity, agent catalog, settings, usage; jobs `match` field, `/jobs/{id}/match/`, `ordering=-match_score`, `min_score`; dashboard metrics; export and deletion |
| Tests | Unit tests for every `ai/` module and tool permissions; API tests for the full workflow, failing source (Scenario I), retry without duplicate matches (Scenario J), manual retry, cancel, prompt injection, LLM failure, budget, clarification, isolation, events, SSE, usage, settings, jobs matching fields |
| Not done | OpenAI and Anthropic adapters; evaluation harness and datasets; Redis pub/sub wake-ups for SSE (it polls); OpenTelemetry traces; a real Gemini call (blocked by the sandbox proxy); Celery with a real broker was not run (tests and the live check use eager mode); skipping companies already applied to (needs Phase 5 applications); per-user scoring weights (the scorer accepts weights; there is no setting yet) |

Original plan:

- `AgentDefinition`, `AgentWorkflow`, `AgentTask`, `AgentExecution`, `AgentToolExecution`, `AgentWorkflowEvent`, `AgentError`, `AgentApprovalRequest`, `LLMUsage`.
- Provider abstraction with OpenAI, Anthropic, Gemini adapters and the mock provider.
- Intent parser, deterministic planner, executor, sweeper, cancellation.
- Matching agent (deterministic prefilter + LLM on shortlist), QA framework.
- SSE event stream; AI Job Assistant and Agent Activity screens.
- Evaluation harness with first datasets.

## Phase 4: Resume tailoring

Status as of the Phase 4 backend delivery:

| Item | Status |
|---|---|
| Rendering (`apps/resumes/rendering/`, framework-free, strict mypy) | Done: ResumeDocument contract, Helvetica and Helvetica-Bold AFM widths, WinAnsi mapping with lost-character reporting, deterministic single-column layout with page breaks that keep headings with their next line, `fit` (10.5 to 10 pt, 0.7 to 0.5 in), PDF 1.4 writer (standard fonts, `Tj` text, link annotations, info dictionary), DOCX writer (`zipfile`), plain text |
| Tailoring core (`apps/resumes/tailoring/`, framework-free, strict mypy) | Done: master document from verified facts, job keywords (Phase 3 required/preferred split), deterministic operations with reasons, `reuse_original` decision, rephrase validator, nine quality gates |
| Models | Done: `ResumeGeneration`, `ResumeChange`; `Resume.kind` and `Resume.job`; `AgentSettings.max_tailored_resumes`. The quality report is a JSON column (see [database-design.md](database-design.md#phase-4-resume-tailoring)). |
| API | Done: master document and export, tailor (Celery task on queue `agents`), generations list/detail/delete, revert/restore, accept (tailored `ResumeVersion` with the PDF in storage), export PDF/DOCX; audit records |
| Orchestrator | Done: stage `customizing_resumes`, outcome `tailor_resumes`, `resume_selection` and `tailor_resume:N` tasks, `resume_tailoring` agent, `documents.write_draft` and `documents.read` tools, QA document checks, report `documents` |
| Tests | Unit tests for metrics, wrapping, pagination, fit minimums, PDF (pypdf) and DOCX (Phase 0 extractor) round trips, master builder, keywords, every operation, the decision, the validator, and every gate's pass and fail case; API tests for Scenarios D and E, page-limit removals, injected and benign fake LLMs, revert/restore, accept (storage, upload untouched, no fact import), blocked accept, idempotency, exports, isolation, unverified email, routing, export and deletion, and the orchestrator |
| Not done | A real Gemini rephrasing call (no network in the build sandbox); summary rephrasing (`summary_rephrased` is reserved); fonts beyond Helvetica (non-WinAnsi text is replaced and blocks the ATS gate); an LLM meaning checker for rewrites (the design's "LLM checker" in the factual-accuracy gate is replaced by the stricter deterministic validator); a sweeper for generations left `running` by a crashed worker; the evaluation dataset for resume factuality |

Original plan:

- Resume selection (reuse when it fits), tailoring agent, claim-to-fact linking, all resume gates, diff view, PDF and DOCX rendering with page count, version history and restore.

## Phase 5: Application preparation

- Cover letter agent, application preparation agent, field classification, application state machine, approval records, quality checklist, Kanban and table tracker, status history.

## Phase 6: Automation and integrations

- Manifest V3 extension with scoped, short-lived tokens; field detection and autofill on supported domains; never clicks final submit.
- Integration management (connect, disconnect, revoke).
- User-authorized Gmail job-alert parsing (read-only scope).
- Submission tracking with evidence.

## Phase 7: Advanced intelligence

- Company intelligence with cited sources, recruiter outreach drafts, interview preparation, follow-up reminders, scheduled searches, analytics, preference feedback loop.

## Risks and dependencies

| Risk | Impact | Mitigation |
|---|---|---|
| ATS and job-board terms change | A source becomes unusable | Per-source permission status and review date; adapters isolated; failure tolerated by workflows |
| LLM output quality varies by provider | Bad drafts | Evaluation baselines per prompt and model; deterministic gates; user review |
| LLM cost growth | Budget overrun | Staged pipeline, caching, quotas, ledger |
| Resume layouts the parser misreads | Wrong profile data | Provenance shown in review; user verification is mandatory |
| Development sandbox without package registry access | Framework code cannot be installed or tested here | Phase 0 core uses only the standard library; framework phases need registry access (see README) |
