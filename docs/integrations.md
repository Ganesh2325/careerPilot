# Integrations: Job Sources

Status: built. ATS sources reviewed 2026-12-30; job feeds 2026-12-31.

Each job source has its own adapter under `backend/connectors/job_sources/`. An adapter can only be enabled when its `permission_status` is `permitted` or `permitted_with_conditions`; the registry (`registry.py`) checks this when the adapter is registered and again on every lookup. The current status of each source is also served at `GET /api/v1/jobs/sources/`.

This page records, per source, how we access it, what the provider's documentation says about that access, the limits we apply, and what we keep. It is an engineering review, not legal advice. Each vendor's general terms of service were not reviewed by counsel; that review is still needed before launch.

## Summary

| Source key | Access method | Permission status | Our rate limit | Enabled |
|---|---|---|---|---|
| `remotive` | Public API, no key; remote jobs | `permitted_with_conditions` | 2 requests/min | Yes |
| `jobicy` | Public API, no key; remote jobs | `permitted_with_conditions` | 10 requests/min | Yes |
| `adzuna` | Search API with your own free key | `permitted_with_conditions` (terms unverified) | 20 requests/min | Only when the app id and key are set |
| `greenhouse` | Public Job Board API, GET only | `permitted_with_conditions` | 30 requests/min (all users combined) | Yes |
| `lever` | Public Postings API, GET only | `permitted_with_conditions` | 30 requests/min | Yes |
| `ashby` | Public job posting API, GET only | `pending_review` | 30 requests/min (when enabled) | **No** |
| `user_url` | One fetch of a page the user pasted; schema.org `JobPosting` JSON-LD only | `permitted` | 30 requests/min, plus 60 imports/hour per user | Yes |
| `manual` | Typed in by the user; nothing fetched | `permitted` | n/a | Yes |
| `mock` | Built-in **fictional demo data**; nothing fetched | `permitted` | n/a | Off by default; only when `JOB_SOURCES_ENABLE_MOCK` is true (always in tests) |

## Shared rules for every fetching adapter

- **One HTTP client** (`backend/connectors/http.py`). Every URL and every redirect hop (at most 3) is checked with `common/security/url_safety.py`: http/https only, ports 80 and 443, no credentials in the URL, and every resolved address must be public. The connection is made to the address that was validated, so a second DNS answer cannot point the request at a private network. ATS adapters require https. Timeout 15 seconds, responses capped at 3 MB, `Accept-Encoding: identity`.
- **User-Agent:** `CareerPilotBot/0.1 (+https://github.com/Ganesh2325/careerPilot)`, configurable with `JOB_SOURCES_USER_AGENT`. It should point at a contact page before production.
- **Rate limits:** a token bucket per source in the Django cache (`apps/jobs/rate_limit.py`; Redis in production). The bucket is shared by all users because the limit protects the provider. When the bucket is empty the request is not sent and the source is reported as `rate_limited`.
- **Failure policy:** errors are classified as `source_unavailable` (network, timeout, HTTP 5xx; retryable), `rate_limited` (HTTP 429 or our own bucket; retryable), `not_found` (HTTP 404/410), or `invalid_response` (unexpected JSON). In a search run each source, and each board within a source, runs in its own `try`/`except`. One failing source does not stop the others: the run ends `completed_with_errors`, and the failure is stored on the run with its code and message (Scenario I). A run where every attempted source failed ends `failed`. Failed sources are not retried automatically inside a run; the user can start a new run.
- **Verification:** `POST /jobs/{id}/verify/` asks the source again. Open: status `active`, `last_verified_at` updated. Gone (404/410, or JSON-LD `validThrough` in the past): status `closed`. Network failure: status unchanged, `last_accessed_at` and `last_access_error` recorded.
- **Data kept** (per user, see [database-design.md](database-design.md)): title, company, location, work mode, employment type, experience and salary only when stated, skills found in the text, the description as **plain text** (HTML is converted with the standard-library parser; scripts and styles are dropped; raw HTML is never stored), apply and source URLs, the posting date only when the source states it, and our own discovery, verification, and access times. From the source payload we keep only a SHA-256 hash, used to detect edits. Job descriptions are untrusted text: they are rendered as text and, passed to models only inside untrusted-content blocks.
- **Never:** no login automation, no CAPTCHA solving, no anti-bot evasion, no submission of applications through these APIs, no scraping of HTML pages beyond reading a page's JSON-LD block when the user asks to import that page.
- **Retention:** [SECURITY_AND_PRIVACY.md](SECURITY_AND_PRIVACY.md) proposes 180 days after last verification. Listings are marked `stale` after 7 days without verification (Celery beat task `mark-stale-job-listings`). The 180-day purge job is not implemented yet.

## Job feeds (`remotive`, `jobicy`, `adzuna`)

These sources need no company board names. `JOB_SOURCES_ENABLE_FEEDS=false` turns off all three.

| Source | Endpoint and behavior | Conditions |
|---|---|---|
| Remotive (`remotive.py`) | `GET https://remotive.com/api/remote-jobs?category=software-dev`. Remote jobs; listings are delayed 24 hours. | Link back to the Remotive URL and name Remotive; do not forward jobs to other job sites; at most about 4 fetches a day. |
| Jobicy (`jobicy.py`) | `GET https://jobicy.com/api/jobs?count=100&industry=engineering`, following `nextCursor`. Remote jobs from the last seven days. | Keep Jobicy as the source and keep its URL; do not start a new sync more often than once an hour. |
| Adzuna (`adzuna.py`) | `GET https://api.adzuna.com/v1/api/jobs/{country}/search/1`, one request per target role (up to 5), 50 results each. On-site, hybrid, and remote jobs, including India. Descriptions are shortened. | Show "Jobs by Adzuna" next to results. Salaries that Adzuna predicted are discarded. |

**What has been verified**

- Remotive and Jobicy docs and terms were read from their GitHub READMEs ([Remotive](https://github.com/remotive-com/remote-jobs-api), [Jobicy](https://github.com/Jobicy/remote-jobs-api)).
- Adzuna's official docs ([developer.adzuna.com](https://developer.adzuna.com/), [terms](https://developer.adzuna.com/docs/terms_of_service)) could **not** be opened from the build sandbox. Its field names and terms are unverified.
- None of the three has been called for real from the build sandbox.

**Before a public multi-user deployment:** Remotive's terms forbid using their listings to collect sign-ups. Get their permission or disable Remotive. The only built-in switch, `JOB_SOURCES_ENABLE_FEEDS=false`, disables Jobicy and Adzuna too; to drop Remotive alone, remove its registration in `registry.py`.

"Jobs by Adzuna" currently appears in the source description on the Integrations page, not next to search results. Add it there before relying on Adzuna.

**Adzuna setup:** create a free key at https://developer.adzuna.com/ and set `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` in `.env`. `ADZUNA_COUNTRY` is a two-letter code (default `in`, India). Restart the app.

**Caching** (`apps/jobs/sources.py`): Remotive responses are reused for 6 hours and Jobicy responses for 1 hour, per URL, in the Django cache. Without Redis the cache is in memory, so a restart clears it. Adzuna responses are not cached.

**Checking the sources:** this contacts each set-up feed once and prints `OK`, `FAILED`, or `NOT SET UP`. It does not read `.env` by itself, so export it first:

```bash
set -a; . ./.env; set +a    # from the repository root, if you have a .env
cd backend && python manage.py check_sources
```

## Greenhouse (`greenhouse`)

- **Endpoints used:** `GET https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true` (list) and `GET .../jobs/{id}?pay_transparency=true` (one job, used for verification and link imports).
- **Docs:** [Job Board API](https://developers.greenhouse.io/job-board.html). The page itself returned HTTP 403 to the build environment, so the review used the same documentation from its official source repository, [grnhse/greenhouse-api-docs](https://github.com/grnhse/greenhouse-api-docs) (`source/includes/job-board/_introduction.md` and `_jobs.md`), read on 2026-12-30.
- **What the docs say** (paraphrased): the Job Board API exposes a company's published jobs, offices, and departments as JSON so customers can build their own careers pages. GET endpoints need no authentication; only the application-submission POST needs an API key. Requests may be rate limited for security and traffic reasons; no number is published. The `content` field is HTML that is entity-encoded, and `first_published` is the publication date on the single-job endpoint. Content was rephrased for compliance with licensing restrictions.
- **Terms reviewed:** no separate terms-of-use page for the Job Board API was found in the docs. The documentation describes the data as public and does not restrict read access. `terms_url` is left empty for that reason.
- **Conditions we operate under:** read-only GET of published posts, only for boards the user adds explicitly (`/jobs/board-subscriptions/`); no application submission; 30 requests per minute across all users; descriptive User-Agent; stop and report `rate_limited` on HTTP 429; users apply through the original `absolute_url`.
- **Field mapping:** `id` → external id `{board}/{id}`; `title`; `location.name`; `content` (unescaped once, then converted to text); `absolute_url` → apply and source URL; `first_published` → `posted_at` (when absent, the posting date is unknown; `updated_at` is an edit time and is never used); `pay_input_ranges` → salary text without a period, because Greenhouse does not state one. The company name comes from the single-job response or from the name the user gave the subscription.
- **Dedup:** job URLs on `boards.greenhouse.io`, `job-boards.greenhouse.io` (and EU hosts), the embed URL, and company sites with `?gh_jid=` all map to the same ATS id `greenhouse:{id}`.

## Lever (`lever`)

- **Endpoints used:** `GET https://api.lever.co/v0/postings/{site}?mode=json` (list) and `GET .../v0/postings/{site}/{posting_id}?mode=json` (one posting).
- **Docs:** [lever/postings-api README](https://github.com/lever/postings-api), read on 2026-12-30 through the GitHub API (the web page returned 403 to the build environment).
- **What the docs say** (paraphrased): the Postings API is meant for building job sites; postings in the `published` state are publicly viewable and Lever notes they may be scraped by third parties; other postings are hidden. The API is https only. Applying through the API needs a key and is rate limited (2 POSTs per second); Lever recommends sending candidates to its hosted application form. Content was rephrased for compliance with licensing restrictions.
- **Terms reviewed:** the README is the published usage statement for this API; no separate API terms page was found. `terms_url` is left empty.
- **Conditions we operate under:** the same as Greenhouse: GET only, user-added sites only, no application POSTs, users apply via `applyUrl`, 30 requests per minute.
- **Field mapping:** `id` → `{site}/{id}`; `text` → title; `categories.location`; `categories.commitment` → employment type; `description` + `lists` + `additional` → description; `hostedUrl` → source URL; `applyUrl` → apply URL; `workplaceType` (`remote`, `hybrid`, `on-site`) → work mode; `salaryRange` (`currency`, `interval`, `min`, `max`) or `salaryDescriptionPlain` → salary text.
- **Posting date:** `createdAt` (milliseconds) is returned by the API but is **not in the documented field table**. We use it as `posted_at` because it is the only date the source states, and we record that choice here. If Lever removes it, `posted_at` becomes unknown; it is never replaced by our discovery time.
- **Not supported yet:** EU-hosted sites (`api.eu.lever.co`).

## Ashby (`ashby`) — pending review, not enabled

- **Endpoint (implemented, disabled):** `GET https://api.ashbyhq.com/posting-api/job-board/{board}?includeCompensation=true`.
- **Docs:** [Ashby Job Postings API](https://developers.ashbyhq.com/docs/public-job-posting-api). The page returned HTTP 403 to the build environment on 2026-12-30. Only its search-result summary was visible, which confirms that the API returns an organization's published postings for use on a careers page and that `includeCompensation=true` adds compensation data.
- **Why pending:** the field names (`jobs[].id`, `title`, `location`, `workplaceType`, `isRemote`, `isListed`, `publishedAt`, `jobUrl`, `applyUrl`, `descriptionHtml`, `compensation.compensationTierSummary`) come from third-party write-ups, not from the official page, and no usage terms were read. The registry therefore refuses to enable the adapter; it appears in `/jobs/sources/` with `available: false`, and board subscriptions for it are rejected.
- **To enable:** read the official page, confirm the field names and any usage conditions, update `connectors/job_sources/ashby.py` and this section, and change `permission_status`.

## Link import (`user_url`)

- **Access method:** when the user pastes a link (`POST /jobs/import-url/`), the server first validates it (SSRF policy above). If it is a Greenhouse or Lever job URL and that adapter is enabled, the provider's API is used instead of the page. Otherwise the page is fetched once and only `<script type="application/ld+json">` blocks are read for a schema.org [`JobPosting`](https://schema.org/JobPosting). No other HTML is parsed. If there is none, the API answers `422 no_job_found` and the user can add the job manually.
- **Permission basis:** a single fetch made on the user's explicit request, like opening the page in a browser. JSON-LD `JobPosting` markup is published by sites specifically so that job search tools can read it. Individual sites' terms vary and were not reviewed one by one. `robots.txt` is not consulted for these one-off user fetches; this is an open question for the counsel review.
- **Limits:** 60 imports per hour per user (`THROTTLE_JOBS_IMPORT`), 30 page fetches per minute overall. A link that already matches a stored listing (same canonical URL or ATS id) is answered from the database without fetching.
- **Field mapping:** `title`, `hiringOrganization.name`, `jobLocation.address` (locality, region, country), `description`, `datePosted` → `posted_at`, `validThrough` (used by verification), `employmentType`, `jobLocationType: TELECOMMUTE` → remote, `baseSalary` → salary text, `identifier.value` → part of the external id.

## Manual entry (`manual`)

Jobs typed in by the user (`POST /jobs/manual/`). Nothing is fetched. Status starts as `unknown` and `last_verified_at` is empty. Verification fetches the apply link, if there is one, through the link-import adapter.

## Demo data (`mock`)

`connectors/job_sources/mock.py` returns ten **fictional** jobs at invented companies (for example "Northwind Demo Labs" and "Contoso Demo Systems"). Every description starts with "Demo data: this is a fictional job posting used for testing and demos. The company is not real." Links point at `example.com`. The source is named "Demo data (fictional jobs)" and every job from it carries `source.is_mock: true` in the API, so the UI can label it. Posting dates are relative to the time of the search so freshness filters can be demonstrated; one job deliberately has no posting date, and two are a deliberate probable-duplicate pair. The adapter is enabled only when `JOB_SOURCES_ENABLE_MOCK` is true (default `false`; always true in the test settings).

## Adding a source

1. Read the provider's current documentation and terms; record the review here (access method, docs and terms links, date, what they allow, rate limit, failure policy, data kept).
2. Add one module under `connectors/job_sources/` implementing `JobSourceAdapter`, with fictional fixtures under `backend/tests/fixtures/job_sources/` and unit tests that use the fake transport.
3. Set `permission_status` from the review. Only `permitted` and `permitted_with_conditions` can be enabled.
4. Register it in `build_registry` and `ALL_METADATA`.

## MCP job-search servers

`connectors/job_sources/mcp.py` searches jobs through MCP servers (Streamable HTTP). They are **off by default**.
CareerPilot has not reviewed any provider's terms.

### Turning a server on

1. List its tools without calling any: `python manage.py check_sources --inspect <key>` (only `tools/list`; a
   server that needs a token needs it set first).
2. Review the provider's terms.
3. Set `JOB_SOURCES_ENABLE_MCP=true` and add the key to `MCP_SOURCES`. There is no "all" value.

Until then the source catalog shows the server as unavailable, `pending_review`, with a setup hint. After opt-in it
shows `permitted_with_conditions`, and the access method says the operator enabled it and CareerPilot did not review
it. A successful response never changes the status. `APIFY_SOURCES` was removed; list `apify_*` keys in `MCP_SOURCES`.

### Which tool is called

- Only a tool whose name exactly matches the server's allowed search tool is called: `search_jobs` for
  `worklittle` and `neverapply`, `get_jobs` for `jobicy_mcp`. For `startup_jobs`, `careercopilot`,
  `findyourcareer`, `dice`, `theirstack`, and `landed`, `search_jobs` is an unconfirmed guess. For `apify_*` the
  guess is Apify's actor form `<owner>--<actor>` (`apify_nswk`: `career-site-jobs`).
- If a guess is wrong the source fails visibly. Find the real name with `check_sources --inspect <key>` or
  `check_sources --details`, and set `MCP_TOOL_OVERRIDES` (e.g. `dice:search_jobs,theirstack:search_jobs`). An
  override replaces the built-in name.
- Names suggesting write, delete, update, send, apply, submit, or account actions are rejected even if configured,
  as are tools annotated `readOnlyHint=false` or `destructiveHint=true`. If a provider annotates its search tool
  that way, it cannot be used.
- Apify only: a large result is read back with `get-actor-output` or `get-dataset-items`, under the same rejections.
- Required arguments and basic types are checked against the tool's `inputSchema` before the call.
- Server instructions and tool descriptions are ignored and never enter a prompt.

Only role and skill keywords, location, result limit, and posting age are sent. Results pass the same title,
location, and freshness filters, deduplication, and matching as every other source.

| Key | Server | Needs |
|---|---|---|
| `worklittle` | https://mcp.worklittle.com/ | Nothing |
| `neverapply` | https://neverapply.co/mcp | Nothing (10 results without sign-in) |
| `startup_jobs` | https://api.startup.jobs/mcp | Nothing; optional `STARTUP_JOBS_API_KEY` |
| `careercopilot` | https://careercopilot.academy/api/mcp | Nothing; UK NHS jobs, searched only for UK locations |
| `landed` | https://mcp.landed.jobs/mcp | `LANDED_TOKEN` |
| `findyourcareer` | https://findyourcareer.io/mcp | Nothing |
| `jobicy_mcp` | https://jobicy.com/mcp | Nothing (same listings as the `jobicy` feed; duplicates are merged) |
| `dice` | https://mcp.dice.com/mcp | Nothing; US tech jobs, searched only for US locations |
| `theirstack` | https://api.theirstack.com/mcp | `THEIRSTACK_API_KEY`; one credit per job returned, capped at 10 |
| `apify_*` (12) | Apify actors | `APIFY_TOKEN` (spends credits) |

Run `python manage.py check_sources --details` to see which opted-in servers answer and which tools they offer.

Verification: tool names and sign-in rules for Worklittle, NeverApply, and Landed come from their GitHub READMEs.
The other servers' docs could not be opened from the build sandbox. No server has been called for real, so argument
and result mapping (`mcp_parse.py`) is tested only against a fake server. Review each provider's terms before public use.
