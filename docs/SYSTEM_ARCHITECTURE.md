# CareerPilot: System Architecture

Status: Draft v0.1

## 1. Overview

CareerPilot is a modular monolith with background workers. One Django codebase holds the domain apps, the agent framework, and the source connectors as separate packages with one-way dependencies. Celery workers run the same codebase and execute workflow tasks. A Next.js app is the only user interface.

```mermaid
flowchart LR
    subgraph Browser
        UI[Next.js app]
        EXT[Browser extension<br/>Phase 6]
    end

    subgraph API[Django API - ASGI]
        REST[DRF REST API /api/v1]
        SSE[SSE workflow event stream]
    end

    subgraph Workers[Celery workers]
        ORCH[JobOrchestrator executor]
        AGENTS[Specialist agents]
        CONN[Source connectors]
    end

    PG[(PostgreSQL<br/>+ pgvector later)]
    RD[(Redis<br/>broker, cache, pub/sub)]
    S3[(S3-compatible storage<br/>MinIO locally)]
    LLM{{LLM providers<br/>OpenAI / Anthropic / Gemini}}
    SRC{{Permitted job sources}}

    UI -->|HTTPS, JWT| REST
    UI -->|EventSource| SSE
    EXT -.->|scoped token| REST
    REST --> PG
    REST --> S3
    REST -->|enqueue| RD
    SSE --> PG
    SSE -->|wake-up| RD
    RD --> ORCH
    ORCH --> AGENTS
    ORCH --> PG
    AGENTS --> LLM
    AGENTS --> PG
    CONN --> SRC
    AGENTS --> CONN
```

## 2. Technology choices

| Concern | Choice | Why | Trade-off accepted |
|---|---|---|---|
| Backend language and framework | Python 3.12, Django 5.2 LTS, Django REST Framework | LTS with security fixes until April 2028. Mature ORM, migrations, auth, admin. Matches the requested stack. | Django 6.x has newer features; 5.2 trades them for a longer support window. |
| API schema and docs | drf-spectacular (OpenAPI 3) | Generated from serializers, served at `/api/v1/schema/` with Swagger UI. | Schema quality depends on serializer annotations. |
| Auth | djangorestframework-simplejwt with refresh rotation and blacklist; Argon2 password hashing | Separate frontend origin and a future browser extension both need token auth. | JWT revocation needs the blacklist table. Mitigated with 10-minute access tokens. |
| Token storage in browser | Access token in memory only; refresh token in an `HttpOnly`, `Secure`, `SameSite=Lax` cookie scoped to `/api/v1/auth/` | XSS cannot read either token from storage. | A page reload needs one refresh call. |
| Database | PostgreSQL 16 | Transactions for state changes, JSONB for structured agent output, pgvector when semantic matching lands. | None at this scale. |
| Queue and workers | Celery 5 with Redis broker, Celery Beat for schedules | Requested stack. Per-task retry, time limits, routing to separate queues. | Celery's own result backend is not used for workflow state; Postgres is the source of truth. |
| Workflow engine | Own DAG executor persisted in Postgres, nodes run as Celery tasks (see [AGENT_ARCHITECTURE.md](AGENT_ARCHITECTURE.md#orchestrator)) | Every task is a row the UI can show, retry, or cancel. Fan-out across workers is native. Restart-safe because state lives in the database. | We maintain about 500 lines of executor code instead of adopting LangGraph. LangGraph's in-process graph and checkpointer do not map cleanly onto Celery fan-out with per-node visibility. This can be revisited if agents need long multi-turn tool loops. |
| Structured I/O | Pydantic v2 models for every agent input and output | Validation at every agent boundary; JSON Schema for LLM structured output. | Two model layers (Pydantic contracts and Django models). Kept separate on purpose. |
| LLM access | Provider abstraction with adapters for OpenAI, Anthropic, Gemini, plus a deterministic mock provider for tests | No vendor lock-in. Model names come from configuration by tier (`fast`, `standard`, `reasoning`). | Lowest-common-denominator features across providers. |
| Realtime updates | Server-Sent Events from an async Django view, backed by the `AgentWorkflowEvent` table and Redis pub/sub for wake-ups | One-way server-to-client traffic is all the UI needs. Events are replayable through `Last-Event-ID`. No Channels dependency. | Needs an ASGI server (uvicorn). Polling with TanStack Query is the fallback. |
| Object storage | S3 API via django-storages and boto3; MinIO locally | Files stay out of Postgres. Server-side encryption. Random object keys. | Extra service locally. |
| Resume parsing | pypdf for PDF, stdlib `zipfile` and XML parsing for DOCX, deterministic section and entity extraction, then optional LLM refinement validated against the source text | Deterministic first pass is cheap, testable, and gives line-level provenance. | Heuristics miss unusual layouts. The user review step covers this. |
| Frontend | Next.js (App Router), React, TypeScript, Tailwind CSS, shadcn/ui, TanStack Query, Zustand (UI state only), Framer Motion (sparingly) | Requested stack. Server components for static pages, client components for the workspace. | Exact versions are pinned when the project is scaffolded. |
| Testing | pytest + pytest-django, factory_boy; Vitest + Testing Library; Playwright for end-to-end | Fast unit tests for pure modules, database tests for isolation and state machine, browser tests for flows. | None. |
| Lint and format | Ruff (lint and format), mypy for typed packages; ESLint and Prettier | Ruff replaces flake8, isort, and black in one tool. | None. |
| Observability | Standard-library logging with a JSON formatter and redaction filter (`apps/core/logging.py`), OpenTelemetry traces (Phase 3), Sentry when DSN is set | No extra dependency; request IDs on every line. Correlation IDs will flow into tasks with the workflow engine. | OTel collector is optional locally. |
| Malware scanning | ClamAV (clamd) container, optional | Scans uploads before parsing when enabled. | When disabled, uploads are marked `scan_skipped` and still go through type and size checks. |
| Local environment | Docker Compose: postgres, redis, minio, backend, worker, beat, frontend, optional clamav | One command brings up the stack. | Requires Docker. |

## 3. Repository layout

```
careerPilot/
├── backend/
│   ├── config/                 # settings (base, dev, test, prod), urls, asgi, celery
│   ├── common/                 # framework-free helpers shared by all layers
│   │   ├── security/           # URL safety (SSRF), redaction
│   │   └── skills.py           # skill taxonomy and alias normalization
│   ├── apps/                   # Django domain apps (models, services, API)
│   │   ├── accounts/           # user, auth, email verification, consent
│   │   ├── profiles/           # candidate profile, verified facts, versions
│   │   ├── preferences/        # career-search profiles
│   │   ├── resumes/            # upload, storage, extraction, versions
│   │   ├── jobs/               # sources, listings, dedup, matching (Phase 2+)
│   │   ├── applications/       # applications, approvals, state machine (Phase 5)
│   │   ├── companies/  outreach/  interviews/  integrations/  audit/
│   ├── ai/                     # agent framework (no Django model imports)
│   │   ├── orchestrator/  agents/  prompts/  tools/  schemas/
│   │   ├── workflows/  evaluations/  providers/
│   ├── connectors/             # external sources, one module per provider
│   │   ├── job_sources/  ats/  email/  browser/
│   ├── workers/                # Celery task entry points
│   └── tests/
├── frontend/                   # Next.js app
├── browser-extension/          # Phase 6
├── infrastructure/             # Dockerfiles, scripts, monitoring config
├── docs/
├── docker-compose.yml
└── .env.example
```

### Dependency rules

```
frontend ──HTTP──▶ apps (API layer)
apps.*.api ──▶ apps.*.services ──▶ apps.*.models
apps.*.services ──▶ ai, connectors, common
workers ──▶ apps.*.services, ai
ai ──▶ common          (ai never imports Django models; it receives data through typed contracts
                        and writes through repository interfaces injected by apps)
connectors ──▶ common  (connectors never import apps or ai)
common ──▶ stdlib only
```

Import-linter contracts in CI will enforce these rules once the Django project is scaffolded.

Within each app, views and serializers stay thin. Business rules live in `services.py` (or a `services/` package), which owns transactions and authorization checks. Pure logic that needs no database (extraction, deduplication, scoring, state machine rules) lives in plain modules so it can be unit tested without Django.

## 4. Request and execution flow

### 4.1 Synchronous API

1. Request enters the ASGI app. Middleware assigns or propagates `X-Request-ID` and binds it to the log context.
2. DRF authenticates the JWT and applies throttles.
3. The view validates input with a serializer and calls a service.
4. The service filters every query by `owner=request.user`, runs writes in a transaction, writes an `AuditLog` entry for sensitive actions, and enqueues background work with `transaction.on_commit` so a task never sees uncommitted rows.

### 4.2 Background work

- Each Celery task receives IDs, never full objects or file contents.
- Queues: `default` (short tasks), `extraction` (file parsing), `agents` (LLM calls), `connectors` (outbound HTTP, rate-limited per source).
- Every task has a soft and hard time limit, bounded retries with exponential backoff and jitter, and `acks_late=True` so a crashed worker's task is redelivered. Tasks are idempotent so redelivery is safe.

### 4.3 Live progress

- Workers append `AgentWorkflowEvent` rows (monotonic `sequence` per workflow) and publish the workflow ID on a Redis channel.
- The SSE endpoint `/api/v1/agent/workflows/{id}/events/` checks ownership, replays events after `Last-Event-ID`, then waits on Redis for new ones. A heartbeat comment is sent every 15 seconds.
- The frontend merges events into the TanStack Query cache, so navigation and typing are never blocked.

## 5. Data storage

- Large files (uploads, generated PDFs and DOCX) live in object storage under random keys `users/{user_uuid}/resumes/{uuid}`. The database stores the key, size, SHA-256, content type, and scan status.
- Extracted text is stored in Postgres because extraction, provenance, and diffing need it. It is excluded from logs and admin list views.
- Secrets for third-party integrations (OAuth refresh tokens) are encrypted at the application layer with keys from the environment (rotation through `MultiFernet`), in addition to disk encryption.
- Every user-owned table has `owner_id`, `created_at`, `updated_at`. Tables where users expect undo (resumes, profiles, search profiles) use soft deletion with a scheduled hard purge.

The full ER design will be written to `docs/database-design.md` with the Phase 1 migrations.

## 6. Configuration

All configuration comes from environment variables, read once in `config/settings`. Nothing secret is committed. `.env.example` documents every variable. LLM model names are configuration, grouped by tier, so changing a model needs no code change.

## 7. Health checks

`/api/v1/health/live` (process up) and `/api/v1/health/ready` (database, Redis, object storage, Celery worker heartbeat, LLM provider configured, enabled source adapters). Readiness reports each dependency separately so a degraded source does not mark the whole service down.

## 8. Decisions log

| # | Decision | Alternatives considered | Reason |
|---|---|---|---|
| D1 | Modular monolith + workers | Microservices | One team, one deployable, shared transactions. Package boundaries keep a later split possible. |
| D2 | Own Postgres-backed DAG executor | LangGraph, Temporal, Prefect | See section 2. Temporal is the upgrade path if workflows grow long-running and complex. |
| D3 | LLM produces a structured intent; a deterministic planner builds the DAG | LLM writes the plan or calls tools freely | Limits what injected text can make the system do. Plans are reproducible and testable. |
| D4 | SSE instead of WebSockets | Django Channels | Traffic is one-way. Fewer moving parts. |
| D5 | JWT with in-memory access token and HttpOnly refresh cookie | Session cookies through a Next.js proxy | Works for the browser extension too. Session cookies remain a valid alternative if the extension is dropped. |
| D6 | Deterministic resume extraction first, LLM refinement second | LLM-only extraction | Provenance by line range, low cost, works with no LLM configured. |
| D7 | pgvector deferred to Phase 3 | Add now | Not needed until semantic job matching exists. |
