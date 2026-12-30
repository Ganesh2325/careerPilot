# CareerPilot

An AI job-application workspace. One orchestrator agent takes a plain-language request ("find 30 backend roles in India that accept freshers and prepare applications"), delegates discovery, matching, document tailoring, and quality checks to specialist agents, and returns prepared applications for the user to approve. Nothing is submitted or sent without explicit, per-item approval, and generated documents may only contain facts the user has verified.

## Status

| Phase | Scope | Status |
|---|---|---|
| 0 | Design docs; framework-independent resume extraction core | Done |
| 1 | Django API, auth, uploads, profile review, preferences, Next.js onboarding and dashboard | Next |
| 2–7 | Job discovery, orchestration, tailoring, applications, extension, advanced agents | Planned |

See [docs/IMPLEMENTATION_ROADMAP.md](docs/IMPLEMENTATION_ROADMAP.md) for details.

## Documentation

- [Product requirements](docs/PRODUCT_REQUIREMENTS.md)
- [System architecture](docs/SYSTEM_ARCHITECTURE.md): technology choices, trade-offs, module boundaries
- [Agent architecture](docs/AGENT_ARCHITECTURE.md): orchestrator, task contract, permissions, quality gates
- [Implementation roadmap](docs/IMPLEMENTATION_ROADMAP.md)
- [Security and privacy](docs/SECURITY_AND_PRIVACY.md)

## What exists today

`backend/` contains the parts of the Resume Intelligence Agent that need no framework or LLM:

- `common/skills.py`: skill taxonomy with aliases and categories, plus free-text skill detection that avoids common-word false positives.
- `common/security/url_safety.py`: SSRF-safe validation for user-supplied URLs.
- `apps/resumes/extraction/`: content-based file validation (PDF, DOCX, TXT; rejects macro-enabled, encrypted, and decompression-bomb files), text extraction with stable line numbers, and a deterministic profile extractor. Every extracted item records the section and line range it came from, and date problems are reported as issues instead of being corrected.

PDF text extraction uses `pypdf`, which will be installed with the Phase 1 dependencies. Until then, PDF uploads return the `pdf_backend_unavailable` error code.

## Running the checks

Requires Python 3.11 or newer.

```bash
cd backend
pip install pytest ruff mypy
pytest
ruff check . && ruff format --check .
mypy
```

## Repository layout

```
backend/     Django API, agent framework, connectors (Phase 0 core only so far)
docs/        Design documents
```

`frontend/`, `browser-extension/`, `infrastructure/`, `docker-compose.yml`, and `.env.example` arrive with Phase 1 and later phases.
