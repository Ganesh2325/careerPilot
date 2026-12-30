# Local Development

## Quick start (no Docker)

Needs Python 3.11+, Node.js 20+ (24 recommended), and macOS, Linux, or WSL on Windows.

```bash
git clone https://github.com/Ganesh2325/careerPilot.git
cd careerPilot
cp .env.example .env    # optional: set GEMINI_API_KEY here to use Gemini instead of the mock AI
./infrastructure/scripts/run-local.sh
```

Then open http://localhost:3000, sign up, and copy the verification link from `backend/var/server.log`
(emails are printed there in local mode). Background tasks run in-process, data is stored in SQLite
under `backend/var/`, and the demo job source is enabled. `run-local.sh backend` starts only the API
(docs at http://127.0.0.1:8000/api/v1/docs/).


## Option A: Docker Compose (full stack)

```bash
cp .env.example .env          # then set DJANGO_SECRET_KEY
docker compose up --build     # postgres, redis, minio, migrate, api, worker, beat, frontend
docker compose --profile scan up   # also starts ClamAV; set CLAMAV_HOST=clamav in .env
```

- API: http://localhost:8000/api/v1/docs/
- MinIO console: http://localhost:9001
- Verification and reset emails are printed in the `api` service log (console email backend).

## Option B: Python only (no Docker)

With `REDIS_URL` empty, Celery tasks run in-process and the cache is in memory. Storage defaults to the local filesystem under `backend/var/media`.

```bash
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements/dev.txt
export DJANGO_DEBUG=true DATABASE_URL=sqlite:///$PWD/var/dev.sqlite3
mkdir -p var && python manage.py migrate
python manage.py runserver 127.0.0.1:8000 > var/server.log 2>&1 &
SERVER_LOG=var/server.log ../infrastructure/scripts/smoke_test_api.sh
```

The smoke test registers a user, reads the verification link from the server log, signs in, uploads the sample resume, verifies the extracted facts, checks the refresh-token CSRF rule, and prints the dashboard summary.

## Checks

```bash
cd backend
ruff check . && ruff format --check .
mypy
DJANGO_SETTINGS_MODULE=config.settings.test python manage.py makemigrations --check --dry-run
pytest
```

Tests use `config.settings.test`: in-memory SQLite, local-memory email and cache, eager Celery, and a filesystem storage under `backend/var/test-media` that is cleaned after each test.

## Admin

```bash
python manage.py createsuperuser
```

The admin is at `DJANGO_ADMIN_URL` (default `admin/`). It does not show resume text or profile facts.
