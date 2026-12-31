#!/usr/bin/env bash
# Run CareerPilot locally without Docker: Django API on :8000 and Next.js on :3000.
#
#   ./infrastructure/scripts/run-local.sh            # backend + frontend
#   ./infrastructure/scripts/run-local.sh backend    # backend only
#
# Uses SQLite, in-process background tasks (no Redis), and local file storage under backend/var/.
# Optional settings (for example GEMINI_API_KEY) are read from ./.env if it exists. Never commit .env.
# Requires Python 3.11+ and Node.js 20+ (Node 24 recommended).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
MODE="${1:-all}"
BACKEND="$ROOT/backend"
FRONTEND="$ROOT/frontend"
VAR="$BACKEND/var"
PYTHON="${PYTHON:-python3}"

# Read KEY=value lines as plain text (never as shell code). Empty values are ignored.
load_env() {
  local line key value
  while IFS= read -r line || [ -n "$line" ]; do
    line="${line%$'\r'}" # files saved on Windows
    [[ "$line" =~ ^[[:space:]]*([A-Za-z_][A-Za-z0-9_]*)[[:space:]]*=[[:space:]]*(.*)$ ]] || continue
    key="${BASH_REMATCH[1]}"
    value="${BASH_REMATCH[2]}"
    value="${value%"${value##*[![:space:]]}"}"
    if [[ "$value" =~ ^\"(.*)\"$ || "$value" =~ ^\'(.*)\'$ ]]; then value="${BASH_REMATCH[1]}"; fi
    if [ -n "$value" ]; then export "$key=$value"; fi
  done <"$1"
}

if [ -f "$ROOT/.env" ]; then
  echo "Loading settings from .env"
  load_env "$ROOT/.env"
fi

# Local defaults. Values from .env win, except the ones that must be local for this mode.
export DJANGO_SETTINGS_MODULE=config.settings.dev
export DJANGO_DEBUG=true
export DATABASE_URL="sqlite:///$VAR/dev.sqlite3"
export REDIS_URL=""
export CELERY_BROKER_URL="memory://"
export CELERY_TASK_ALWAYS_EAGER=true
export STORAGE_BACKEND=local
export MEDIA_ROOT="$VAR/media"
export REFRESH_COOKIE_SECURE=false
export SECURE_SSL_REDIRECT=false
export FRONTEND_URL="${FRONTEND_URL:-http://localhost:3000}"
export CORS_ALLOWED_ORIGINS="${CORS_ALLOWED_ORIGINS:-http://localhost:3000}"
export EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend
export JOB_SOURCES_ENABLE_MOCK="${JOB_SOURCES_ENABLE_MOCK:-false}"
export BACKGROUND_THREAD=true

mkdir -p "$VAR"

echo "== Backend: Python environment"
# BACKEND_PYTHON lets you reuse an interpreter that already has the requirements installed.
if [ -n "${BACKEND_PYTHON:-}" ]; then
  PY="$BACKEND_PYTHON"
else
  if [ ! -x "$BACKEND/.venv/bin/python" ]; then
    "$PYTHON" -m venv "$BACKEND/.venv"
  fi
  PY="$BACKEND/.venv/bin/python"
  "$PY" -m pip install -q --upgrade pip
  "$PY" -m pip install -q -r "$BACKEND/requirements/dev.txt"
fi

echo "== Backend: database migrations"
(cd "$BACKEND" && "$PY" manage.py migrate --noinput)

PIDS=()
cleanup() {
  for pid in "${PIDS[@]:-}"; do
    [ -n "$pid" ] && kill "$pid" 2>/dev/null || true
  done
}
trap cleanup EXIT INT TERM

echo "== Backend: starting http://127.0.0.1:8000 (log: backend/var/server.log)"
(cd "$BACKEND" && "$PY" manage.py runserver 127.0.0.1:8000 --noreload >"$VAR/server.log" 2>&1) &
PIDS+=("$!")

for _ in $(seq 1 30); do
  if curl -sf http://127.0.0.1:8000/api/v1/health/live/ >/dev/null 2>&1; then break; fi
  sleep 1
done
curl -sf http://127.0.0.1:8000/api/v1/health/ready/ && echo

if [ -n "${GEMINI_API_KEY:-}" ]; then
  echo "AI provider: Gemini (key loaded from .env)"
else
  echo "AI provider: mock (set GEMINI_API_KEY in .env to use Gemini)"
fi
echo "To test the job sources: cd backend && $PY manage.py check_sources"
echo "Verification and password-reset emails are printed to backend/var/server.log."

if [ "$MODE" = "backend" ]; then
  echo "API docs: http://127.0.0.1:8000/api/v1/docs/   (Ctrl+C to stop)"
  wait
  exit 0
fi

echo "== Frontend: installing packages"
(cd "$FRONTEND" && npm install --no-audit --no-fund)

echo "== Frontend: starting http://localhost:3000"
(cd "$FRONTEND" && BACKEND_URL=http://127.0.0.1:8000 npm run dev) &
PIDS+=("$!")

echo
echo "Open http://localhost:3000  (Ctrl+C stops both servers)"
wait
