#!/usr/bin/env bash
# End-to-end smoke test against a running API: register, verify, sign in, upload, review, refresh.
# Usage: API=http://127.0.0.1:8000/api/v1 SERVER_LOG=path/to/server.log ./smoke_test_api.sh
# SERVER_LOG must contain the console email backend output (local development only).
set -euo pipefail

API="${API:-http://127.0.0.1:8000/api/v1}"
SERVER_LOG="${SERVER_LOG:?set SERVER_LOG to the dev server log so the verification link can be read}"
RESUME="${RESUME:-$(dirname "$0")/../../backend/tests/fixtures/resumes/fresher_fullstack.txt}"
EMAIL="smoke-$(date +%s)@example.com"
PASSWORD="Smoke-test-pass-2026!"
JAR="$(mktemp -p "${TMPDIR:-.}" cookies.XXXX)"
trap 'rm -f "$JAR"' EXIT
JSON='Content-Type: application/json'
py() { python3 -c "import sys, json; d = json.load(sys.stdin); $1"; }

echo "== register $EMAIL"
curl -sf -X POST "$API/auth/register/" -H "$JSON" \
  -d "{\"email\":\"$EMAIL\",\"password\":\"$PASSWORD\",\"full_name\":\"Smoke Test\",\"consents\":[\"terms_and_privacy\",\"resume_processing\"]}" | py 'print(d["detail"])'

sleep 1
link="$(grep -o 'uid=[^&]*&token=[^ "\\]*' "$SERVER_LOG" | tail -1)"
uid="${link#uid=}"; uid="${uid%%&*}"; token="${link##*token=}"
echo "== verify email"
curl -sf -X POST "$API/auth/verify-email/" -H "$JSON" -d "{\"uid\":\"$uid\",\"token\":\"$token\"}" | py 'print("email_verified =", d["email_verified"])'

echo "== login"
access="$(curl -sf -c "$JAR" -X POST "$API/auth/login/" -H "$JSON" -d "{\"email\":\"$EMAIL\",\"password\":\"$PASSWORD\"}" | py 'print(d["access"])')"
grep -q cp_refresh "$JAR" && echo "refresh cookie set (HttpOnly)"
AUTH="Authorization: Bearer $access"

echo "== upload resume"
curl -sf -X POST "$API/resumes/upload/" -H "$AUTH" -F "file=@$RESUME" \
  | py 'print({k: d[k] for k in ("extraction_status", "facts_imported", "scan_status", "duplicate")})'

echo "== extracted experience (unverified until reviewed)"
curl -sf "$API/profile/facts/?fact_type=experience" -H "$AUTH" \
  | py '[print(" ", f["payload"]["title"], "|", f["payload"]["organization"], "|", f["payload"]["start"], "to", f["payload"]["end"], "|", f["status"], "| lines", f["source_span"]["start_line"], "-", f["source_span"]["end_line"]) for f in d["results"]]'

echo "== verify all extracted facts"
ids="$(curl -sf "$API/profile/facts/?status=unverified&page_size=100" -H "$AUTH" | py 'print(json.dumps([f["id"] for f in d["results"]]))')"
curl -sf -X POST "$API/profile/facts/review/" -H "$AUTH" -H "$JSON" -d "{\"verify\":$ids}" | py 'print(d)'

echo "== refresh without CSRF header (expect 403)"
curl -s -o /dev/null -w "%{http_code}\n" -b "$JAR" -X POST "$API/auth/refresh/"
echo "== refresh with header (expect 200)"
curl -s -o /dev/null -w "%{http_code}\n" -b "$JAR" -c "$JAR" -X POST "$API/auth/refresh/" -H "X-CSRF-Protection: 1"

echo "== dashboard"
curl -sf "$API/dashboard/summary/" -H "$AUTH" | py 'print("facts:", d["facts"]); print("next actions:", [a["code"] for a in d["next_actions"]])'
