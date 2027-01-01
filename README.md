# CareerPilot

An AI job-application workspace. One orchestrator agent takes a plain-language request ("find 30 backend roles in India that accept freshers and prepare applications"), delegates discovery, matching, document tailoring, and quality checks to specialist agents, and returns prepared applications for the user to approve. Nothing is submitted or sent without explicit, per-item approval, and generated documents may only contain facts the user has verified.

## Status

| Scope | Status |
|---|---|
| Accounts, consent, uploads, extraction, profile review, preferences, dashboard, privacy | Built |
| Job discovery: Remotive, Jobicy, Adzuna, Greenhouse, Lever, link import, manual entry, deduplication, freshness | Built |
| Agent orchestration, match scoring, resume tailoring | Built |
| Application preparation, cover letters, per-application approval, tracking | Built. CareerPilot never submits: you apply on the employer's site and record it |
| Browser extension, company research, outreach, interview preparation, scheduled searches | Not built yet |

See [docs/ROADMAP.md](docs/ROADMAP.md) for details.

## Run it locally

```bash
cp .env.example .env              # optional: add GEMINI_API_KEY
./infrastructure/scripts/run-local.sh
```

Open http://localhost:3000. Details and the Docker option are in [docs/local-development.md](docs/local-development.md).

## Documentation

- [Product requirements](docs/PRODUCT_REQUIREMENTS.md)
- [System architecture](docs/SYSTEM_ARCHITECTURE.md): technology choices, trade-offs, module boundaries
- [Agent architecture](docs/AGENT_ARCHITECTURE.md): orchestrator, task contract, permissions, quality gates
- [Roadmap](docs/ROADMAP.md)
- [Security and privacy](docs/SECURITY_AND_PRIVACY.md)

## What exists today

`backend/` is a Django 5.2 + DRF API with Celery workers:

- **Accounts:** email sign-up with required consents, email verification, sign-in with a 10-minute access token and an `HttpOnly` rotating refresh cookie, refresh-token reuse detection, sign out (this device or everywhere), password reset, throttling.
- **Resumes:** upload with content-based type checks, optional ClamAV scanning, immutable originals in object storage, background extraction, retries, re-extraction, download, soft and permanent deletion.
- **Verified profile:** extracted items arrive as unverified facts with their source lines; the user verifies, edits, rejects, or adds facts. Every change to the verified set writes a profile version.
- **Preferences:** multiple career-search profiles, target and excluded companies, automation permissions (all off; auto-submit cannot be enabled).
- **Applications:** a draft per job with a resume, cover letter (template, or an AI draft that passes a strict fact check), and standard questions; sensitive answers are never guessed or auto-confirmed; deterministic quality checks; approval that expires and is invalidated by any change; duplicate warnings; status history. There is no automatic submission.
- **Privacy:** consent records, full data export, account deletion, personal audit log.
- **Operations:** dashboard summary from real data, liveness and readiness checks, OpenAPI docs at `/api/v1/docs/`, JSON logs with request IDs and secret redaction.

- **Job discovery:** Remotive and Jobicy remote-job feeds, Adzuna with your own free key, public Greenhouse and Lever job boards, job-link import (JSON-LD), manual entry, labeled demo data (off by default); exact and probable duplicate detection with provenance; posting date kept separate from discovery date; searches where one failing source doesn't stop the rest.

`frontend/` holds the Next.js screens: landing page, sign-in flows, onboarding, resume studio, profile review, preferences, dashboard, job discovery, the AI job assistant, resume tailoring, applications, integrations, and settings.

Guides: [local development](docs/local-development.md), [API reference](docs/api-reference.md), [database design](docs/database-design.md), [integrations](docs/integrations.md), [frontend](docs/frontend.md).

## Running the checks

```bash
cd backend
pip install -r requirements/dev.txt
ruff check . && ruff format --check . && mypy
DJANGO_SETTINGS_MODULE=config.settings.test python manage.py makemigrations --check --dry-run
pytest
```

## Repository layout

```
backend/          Django project (config/), domain apps (apps/), connectors/, shared helpers (common/), tests
frontend/         Next.js App Router app (app/, components/, hooks/, lib/, tests/unit/)
docs/             Design documents and guides
infrastructure/   Dockerfile and local run / smoke-test scripts
docker-compose.yml, .env.example
```

`frontend/` is the Next.js app (see [frontend/README.md](frontend/README.md) and [docs/frontend.md](docs/frontend.md)). The browser extension is not built yet.
