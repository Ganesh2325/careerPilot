# Browser tests

Playwright tests for the application review, approval, submission reporting, and tracking screens. They run
on desktop Chromium and on a Pixel 7 viewport.

## Run

```sh
cd frontend
npm install
npx playwright install chromium
E2E_PYTHON=/absolute/path/to/venv/bin/python npm run test:e2e
```

`E2E_PYTHON` defaults to `python` and needs `backend/requirements/dev.txt` installed. Ports 3000 and 8000
must be free: the tests never reuse a running server.

## What the config starts

- Django with a fresh SQLite database, uploads, and log in `backend/var/e2e/` (deleted at each start),
  the mock LLM, and the demo job source. Settings are in `support/env.ts`.
- `npm run build && npm run start`, proxying `/api/v1` to that backend.

If the backend does not start, read `backend/var/e2e/migrate.log` and `server.log`.

## Data

Each spec file registers its own synthetic account per project through the API (`support/api.ts`), reads
the verification link from `server.log`, uploads `backend/tests/fixtures/resumes/fresher_fullstack.txt`, and
runs a demo job search. The expiry test runs `python manage.py e2e_expire_approval <application_id>`, which
requires `E2E_TESTING=true`.

## Artifacts

`playwright-report/` and `test-results/` hold screenshots and traces of failed tests. Video is off. Traces
record network traffic and typed values, so they contain the throwaway passwords and tokens of the synthetic
accounts. Never point these tests at a shared or production environment.
