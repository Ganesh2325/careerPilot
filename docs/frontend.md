# Frontend

The web app lives in `frontend/`. It is a Next.js 16 App Router project using React 19, TanStack Query 5
for all server state, and Tailwind CSS 4. Setup and scripts are in `frontend/README.md`.

## Structure

| Path                 | Contents                                                                                                                                                                                                                             |
| -------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `app/page.tsx`       | Public landing page.                                                                                                                                                                                                                 |
| `app/(auth)/`        | `/sign-in`, `/sign-up`, `/verify-email`, `/forgot-password`, `/reset-password`.                                                                                                                                                      |
| `app/(app)/`         | Signed-in screens inside the app shell (sidebar, user menu, verification banner).                                                                                                                                                    |
| `components/ui/`     | Primitives in the shadcn/ui style, written in-house: Button, Input, Textarea, Label, Select, Checkbox, Switch, Card, Badge, Alert, Dialog (native `<dialog>`), Tabs, Skeleton, EmptyState, Spinner, Progress, Field, TagInput, Icon. |
| `components/<area>/` | Screen components. Route files stay thin: they export `metadata` and render one component.                                                                                                                                           |
| `hooks/`             | TanStack Query hooks per API area, with the cache invalidation for each mutation.                                                                                                                                                    |
| `lib/`               | Framework-free modules (no React, no Next.js). Relative imports use explicit `.ts` extensions so Node can run them directly for tests.                                                                                               |
| `lib/api/`           | `client.ts` (fetch wrapper), `errors.ts`, `token-store.ts`, `instance.ts`, and one module per API area with one function per endpoint (`agent.ts` for the agents; tailoring is in `resumes.ts`).                                     |
| `lib/types.ts`       | Shared API types, mirroring the backend serializers.                                                                                                                                                                                 |
| `lib/query-keys.ts`  | Every query key.                                                                                                                                                                                                                     |
| `tests/unit/`        | `node:test` suites for `lib/`.                                                                                                                                                                                                       |

Screens for features that are not built yet (Company Intelligence, Recruiter Outreach, Interview
Preparation) render the shared `ComingSoon` component, which explains what the screen will do. They
contain no data and no actions.

## Application screens

| Screen                          | Endpoints (under `applications/`)                                                              |
| ------------------------------- | ---------------------------------------------------------------------------------------------- |
| `/applications`                 | `GET ""` (filters and page), `GET metrics/`, `GET jobs/sources/`                               |
| `/applications/[id]`            | `GET {id}/` (every 2 s while `preparing`), `PATCH {id}/`, `DELETE {id}/`                       |
| Prepare, answers, questions     | `POST {id}/prepare/`, `POST {id}/answers/`, `POST`/`DELETE {id}/questions/`                    |
| Cover letter                    | `POST {id}/cover-letter/`, `GET {id}/cover-letter/export/?format=pdf\|docx`                    |
| Resume file                     | `GET resumes/generations/{id}/export/?format=pdf` or `GET resumes/versions/{id}/file/`         |
| Approval and progress           | `POST {id}/approve/`, `revoke-approval/`, `reject/`, `withdraw/`, `mark-submitted/`, `status/` |
| Job card and job detail buttons | `POST ""` then navigate to the detail page                                                     |

Actions appear only when listed in `allowed_actions`, and nothing is updated optimistically. Approve sends
the `review_checksum` on screen and is disabled while edits are unsaved; on `409 review_changed` the detail
is refetched. A question can be deleted in the UI when its `key` starts with `user_`. The board groups the
current page (100 applications per page; the list shows 25). Pure logic is in `lib/applications.ts`.

### Review before approval

The detail page shows what is about to be approved, using the authenticated API only. No storage URL is
linked or framed.

- **Resume** (`resume-panel.tsx`). A generated resume is read from `GET resumes/generations/{id}/` and shown
  with `ResumePaper`, its decision, profile version, and creation time. When it has an original document and
  changes, a comparison and a read-only change list can be opened; edits happen in Resume Studio. An
  uploaded resume shows the extracted text from `GET resumes/versions/{id}/`.
- **Cover letter.** A formatted preview sits next to the editor and follows unsaved text.
- **Quality checks** appear beside their `document` (resume, cover letter, answers); job and application
  checks stay in "Quality checks". Without `document`, the check key decides.
- **Approval** shows the status from `approval_state` (derived from `approvals` when absent), expiry, time
  remaining, and "Documents changed since you approved". The summary of resume version, cover letter version,
  and every answer sits directly above Approve.
- **Listing and preparation.** A banner shows `listing.state`; replacement candidates appear when
  `allowed_actions` has `relink` (`POST {id}/relink/`). A stale or failed `preparation` offers a retry.

The pure logic is in `lib/application-review.ts`.

### Earlier applications and earlier submissions

- **Duplicate check** (`duplicate-panel.tsx`) titles `duplicate.level` as "Already applied - strong match",
  "Possible duplicate - please review", or "No known earlier application", and links the matches with their
  reasons. Without `duplicate`, a `duplicate_warning` is shown for review and no warning shows nothing.
  "This is a different vacancy" appears only with `confirm_separate` (`POST {id}/confirm-separate/`).
- **Earlier submission.** With `report_past_submission`, "I had already submitted this" opens a form that
  sends `mark-submitted/` with `already_submitted: true`, only after the user ticks a checkbox. It is not an
  approval to submit. Without a confirmation reference the result is submission unconfirmed. Attempts with
  `retrospective` are marked "Reported after the fact".
- **Ended approval.** `approval_state.reason` is shown. A reason about the listing replaces the "Documents
  changed since you approved" title.
- **Concurrent changes.** On `409 conflict` the detail is refetched and the panel says the change was not
  saved (`command-error.tsx`).

The pure logic is in `lib/application-integrity.ts`.

## Onboarding

`/onboarding` is a nine-step wizard (`components/onboarding/`, `lib/onboarding.ts`). It reads
`GET profile/onboarding/` every 2 s; Continue stays disabled while the current step has missing items, and
steps after the first incomplete one cannot be opened until onboarding is completed. The server rejects an
early finish with `422 onboarding_incomplete`.

`components/app-shell/onboarding-gate.tsx` redirects a signed-in user who has not finished onboarding to
`/onboarding`. `/onboarding` and `/settings` stay reachable.

## Multi-agent orchestrator screens

| Route                    | Component                                     | Endpoints                                                                                                                                                                         |
| ------------------------ | --------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `/assistant`             | `components/assistant/assistant-view.tsx`     | `POST agent/chat/`, `GET agent/conversations/`, `GET agent/conversations/{id}/`, live workflow (below), `GET profile/search-profiles/`, `GET dashboard/summary/`                  |
| `/agents/workflows/[id]` | `components/agents/workflow-detail-view.tsx`  | `GET agent/workflows/{id}/`, `GET agent/workflows/{id}/stream/` or `GET agent/workflows/{id}/events/?after=`, `POST agent/workflows/{id}/cancel/`, `POST agent/tasks/{id}/retry/` |
| `/agents`                | `components/agents/activity-center.tsx`       | `GET agent/activity/`, `GET agent/agents/`, `GET agent/workflows/?page=&status=`, `POST agent/tasks/{id}/retry/`                                                                  |
| `/agents/settings`       | `components/agents/orchestrator-settings.tsx` | `GET`/`PUT agent/settings/`, `GET agent/agents/`, `GET jobs/sources/`, `GET agent/usage/?days=7`                                                                                  |
| `/jobs`, `/jobs/[id]`    | `components/jobs/*`, `components/match/*`     | `GET jobs/?ordering=-match_score&min_score=`, `GET jobs/{id}/match/` (404 `no_match` = not evaluated)                                                                             |
| `/integrations`          | AI providers card                             | `GET agent/usage/?days=7` (provider block only)                                                                                                                                   |
| `/dashboard`             | "Recent agent workflows" card                 | `GET agent/workflows/?page=1` (first three)                                                                                                                                       |

- **AI Job Assistant.** Conversations on the left, the thread and composer in the middle, preference
  context and live agent activity on the right (the side panes collapse behind buttons below the `lg`
  and `xl` breakpoints). The open conversation is `?c=<id>`. Enter sends, Shift+Enter adds a line (never
  while an IME is composing), the counter enforces the 1–4000 character limit, and the text is cleared
  only after the server accepted it. A `workflow: null` answer is a clarification and shows as a normal
  assistant message. `403 email_not_verified` shows a verification prompt. Each assistant message that
  started a workflow carries a live card: stage stepper, progress, interpreted intent ("Parsed by AI" or
  "Parsed by rules"), provider badge ("Gemini · model", or "Demo mode — mock AI" when `is_mock`), cancel,
  and a link to the full workflow.
- **Workflow detail.** Header (status, timing, cost, provider), stage stepper, a task graph with one
  column per stage and SVG connectors measured from the rendered cards (only drawn when columns sit side
  by side; every card also lists its dependencies as text), retry for failed tasks, size-limited JSON
  output previews in `<pre>`, and the report: overview paragraphs, interpretation, stats, QA (a failed QA
  shows a "needs review" warning first), top matches (score ring, category, owned skills versus missing
  skills styled as gaps, reasons, explanation with "AI explanation" or "Rule-based explanation"), other
  evaluated, filtered out, skill-gap bars, sources, recommendations, limitations, skipped outcomes
  ("Coming soon"), next steps, cost. "Copy report as text" uses `lib/report-text.ts`; "Download
  JSON" saves the report object.
- **Agent Activity.** Orchestrator status, agent cards (definitions joined with runtime activity by
  name; agents that are not built yet are shown disabled with "Coming soon"), recent tasks with retry, and paginated
  workflow history with a status filter. `activity/` is polled every 3 s while a workflow runs and every
  30 s otherwise, and not at all while the tab is hidden (`document.visibilityState` through
  `hooks/visibility.ts`; TanStack Query's focus manager refetches when the tab returns).
- **Orchestrator settings.** Agents (only agents that are built and enabled on the server can be switched), sources (only available
  ones), numeric limits validated with the contract ranges (`lib/agent-settings.ts`), the AI explanations
  switch, and the Usage and cost panel. The UI never asks for or shows API keys; they are server
  environment variables (`GEMINI_API_KEY`).
- Agents' internal reasoning is never displayed: the UI shows task summaries, statuses, errors, and
  output previews only.

Contract gaps handled defensively: the workflow list `status` filter is sent as `?status=`; recent tasks
link to their workflow only when the server includes a `workflow_id`; component weights and scores are
shown as percentages whether the server sends fractions or 0–100 (`componentScale` in `lib/match.ts`).

## Resume Studio screens (tailoring, comparison, quality, export)

| Route                            | Component                                     | Endpoints                                                                                                                                                                                                                                        |
| -------------------------------- | --------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `/resumes?tab=uploads` (default) | `components/resumes/uploads-tab.tsx`          | Resume upload endpoints; `GET resumes/versions/{id}/` also resolves `?version=<id>` to its resume                                                                                                                                                |
| `/resumes?tab=master`            | `components/resumes/master-resume-tab.tsx`    | `GET resumes/document/` (422 `no_verified_facts` = empty state), `GET resumes/document/export/?format=pdf\|docx`                                                                                                                                 |
| `/resumes?tab=tailored`          | `components/resumes/tailored-tab.tsx`         | `GET resumes/generations/?status=&accepted=&page=`                                                                                                                                                                                               |
| `/resumes/tailor/[id]`           | `components/resumes/generation-view.tsx`      | `GET resumes/generations/{id}/` (polled), `POST resumes/tailor/` (regenerate, `force: true`), `POST .../changes/{change_id}/revert/` and `/restore/`, `POST .../accept/`, `GET .../export/?format=pdf\|docx`, `DELETE resumes/generations/{id}/` |
| `/jobs/[id]`                     | `components/jobs/job-tailor-panel.tsx`        | `POST resumes/tailor/` (optional `page_limit`, `page_size`), `GET resumes/generations/?job_id=`, `GET profile/` (default page limit hint)                                                                                                        |
| `/agents/workflows/[id]`         | `components/agents/report-view.tsx`           | `report.documents` ("Prepared resumes")                                                                                                                                                                                                          |
| `/agents/settings`               | `components/agents/orchestrator-settings.tsx` | `max_tailored_resumes` (0–10, 0 turns tailoring off) in `GET`/`PUT agent/settings/`                                                                                                                                                              |
| `/dashboard`                     | `components/dashboard/dashboard-view.tsx`     | `resumes.tailored` from `GET dashboard/summary/`                                                                                                                                                                                                 |

- **Tabs.** The Resume Studio tab is `?tab=uploads|master|tailored` (`parseStudioTab` and `studioHref` in
  `lib/generation.ts`); an unknown value opens Uploads. Switching tabs uses `router.replace` so the back
  button is not filled with tab changes. The page wraps the studio in `Suspense` because it reads
  `useSearchParams`.
- **Uploads.** Unchanged, except that tailored versions (`kind: "tailored"`) show a "Tailored" badge, hide
  "Analyze again" and "Set as master", show no extraction results, and are never polled for analysis
  (`isVersionAnalyzing`). `?tab=uploads&version=<id>` opens the resume that owns the version; the
  generation page links there after "Accept and save as version".
- **Master resume.** A paper-style preview of `GET document/`, layout facts (pages against the limit, font
  size, margins, paper size, whether it fits), the verified-facts count and profile version, per-section
  counts, a link to `/profile/review`, and PDF/DOCX export. Verifying facts or editing the profile
  refetches the document.
- **Tailored.** Generation rows (job, "Original kept" or "Tailored", quality pass or fail, pages,
  changes count, saved, date) with status and saved filters (local state; any change resets to page 1)
  and previous/next pagination.
- **Generation view.** While `pending` or `running` it polls every 1.5 s (`generationPollInterval`) and
  shows a three-step stepper (`generationProgressSteps`). The API only reports pending, running and a
  terminal status, so the steps never claim a finer stage than that. The header has the job link, status,
  decision, quality, pages against the limit, paper size, and the provider badge ("Gemini · model", or
  "Demo mode — no AI rephrasing" when `provider.is_mock` or `rephrasing_source` is `"none"`, with an
  explanation). A failed quality report shows a danger alert with the blocking gates before anything else.
  Below: the comparison, the change list, quality gates, keyword coverage, and an actions card (export,
  accept, regenerate with the same or different page limit and size, delete with a confirm dialog).
  "Accept and save as version" is disabled with the reason from `acceptBlockReason` (not ready, failed,
  quality failed, already saved); the server's 409 `quality_blocked` and `not_completed` are explained too.
- **Keyword coverage.** Required then preferred keywords, missing ones first (`sortKeywords`). Each
  presence cell shows "Yes" or "No" as text next to a decorative ✓ or ✗. Bars show original and tailored
  coverage with the change in points; the stuffing result is a badge. The gaps panel lists
  `keyword_coverage.gaps` (de-duplicated, required first) with the fixed notice "These skills appear in
  the job but not in your verified profile. They were not added. Add one to your profile only if it is
  true." and a link to `/profile/review`.
- **Quality gates.** Failed before passed, then block, warn, info, then the contract order (`sortGates`),
  each with its severity and findings.
- **Job detail.** "Tailor resume" in the action row jumps to the Tailored resumes card, which has the page
  limit and size form ("Profile default" leaves the value out of the request), tailoring errors with the
  next step (403 `email_not_verified`, 422 `no_verified_facts`), and the job's generations. A successful
  request (202 new or 200 existing) navigates to the generation.
- **Workflow report.** "Prepared resumes" lists `report.documents` (job, decision, quality, pages, changes,
  gap chips with the same notice, link to the generation); `report-text.ts` includes the section. Reports
  stored before tailoring was added have no `documents` and show no section. The stage stepper and task graph render
  the server's stage list, so `customizing_resumes` needs no special handling; `WORKFLOW_STAGE_KEYS` lists
  it for fixtures.
- **Agents.** `resume_tailoring` can be switched in settings when the
  server reports it enabled.

### Comparison and highlights

`components/resumes/resume-paper.tsx` renders a `ResumeDocument` as semantic HTML: the name as a heading,
a contact line, one `<section>` per document section with a heading, entries with the meta (dates,
location) right-aligned, bullet lists, and one "Category: skill, skill" line per skills item. The sheet uses
the page's aspect ratio (A4 8.27 × 11.69 in, Letter 8.5 × 11 in) as its minimum height, margins as a
percentage of the page width, and a font size in container query units (`cqw`) derived from
`layout.font_size_pt`, so the preview scales like the printed page (with an 11 px floor for legibility).
The sheet keeps fixed light colors (`bg-white`, zinc text) in dark mode. Everything is React text; links
are only rendered for http(s) URLs and open with `rel="noopener noreferrer"`.

The comparison puts the original and tailored sheets side by side from the `xl` breakpoint and stacks
them below it. "Highlight changes" (a switch, on by default) applies `buildHighlights` from
`lib/resume-diff.ts`, which turns the active (not reverted) changes, in `order` with ties broken by id,
into per-pane maps for sections, items, bullets and the summary:

| Change type                                               | Original pane                      | Tailored pane                    |
| --------------------------------------------------------- | ---------------------------------- | -------------------------------- |
| `section_reordered`, `item_reordered`, `bullet_reordered` | Moved                              | Moved                            |
| `skills_reordered`                                        | Moved (item, or the section)       | Moved (item, or the section)     |
| `item_removed`, `bullet_removed`                          | Left out (struck through, `<del>`) | (not present)                    |
| `bullet_rephrased`, `summary_rephrased`                   | Rephrased, with "Now: after"       | Rephrased, with "Before: before" |

A target hit by several changes shows every kind in a fixed order (left out, rephrased, moved). A tailored
bullet with `source: "rephrased"` and no matching change still shows as rephrased with its
`original_text`. Moved items get a blue left rule, rephrased ones an amber background, left-out ones a
rose background and a line-through; each also gets a visible text tag ("Moved", "Rephrased", "Left out"),
so color is never the only cue, and a legend explains the marks. Bullet and item ids are assumed to be
shared between `original_document` and `document`, since changes reference them by `target_id`.

The change list shows every change (reverted ones too, struck through with a "Reverted" badge) with a
type icon, the target ("Experience · Backend Intern"), the reason, before and after text, a source badge
("AI" for `llm`, "Rule-based" for `deterministic`), and Revert or Restore when `revertible`. A 409
`not_revertible` gets its own message. Revert and restore replace the cached generation with the
response, which re-renders the comparison.

### Export flow

Exports (`GET document/export/?format=` and `GET generations/{id}/export/?format=`) go through the API
client's `download()`, so they carry the bearer token and share the 401 refresh-and-retry. They send
`Accept: <file type>, application/json` so an error answer still parses into an `ApiError`. The blob is
saved through a temporary object URL and an `<a download>` click, and the URL is revoked a second later
(`saveDownload` in `lib/browser.ts`). The file name comes from `Content-Disposition`, falling back to a
slug of the job or name (`exportFileName`). Export is disabled until the generation has a finished
document; a blocked (quality-failed) generation can still be exported for review.

### Cache invalidation (tailoring)

Keys live under `["resumes", ...]`: `masterDocument`, `generationList(query)` and `generation(id)`.
Tailoring stores the returned detail and invalidates every generation list (including the job's
`job_id` list) and the dashboard; revert and restore store the detail and refresh the lists (their
summaries can change); accept also refreshes the resumes list, resume details and the dashboard; delete
removes the detail and refreshes the lists. A finished workflow also refreshes the generation lists.

## API access

The browser calls the API on its own origin. `next.config.ts` rewrites `/api/v1/:path*` to
`${BACKEND_URL}/api/v1/:path*/`. Django routes end with `/`, and Next.js normally answers `/x/` with a
308 redirect to `/x` before rewrites run. `skipTrailingSlashRedirect: true` turns that redirect off
(Next.js docs: `docs/01-app/03-api-reference/05-config/01-next-config-js/skipTrailingSlashRedirect.mdx`),
and two rewrite rules (with and without the trailing slash in `source`) both forward with exactly one
trailing slash. The client also normalizes every path to end with `/` (`normalizePath` in
`lib/api/client.ts`).

Every request sends `credentials: "include"`, `Accept: application/json`, and `X-Request-ID`. JSON
bodies set `Content-Type: application/json`; multipart uploads leave it unset so the browser adds the
boundary. Errors always become an `ApiError` with `status`, `code`, `message`, and `details` parsed from
`{"error": {"code", "message", "details"}}`; validation details are flattened to `fieldErrors`
(`payload.title` style keys for nested serializers). A failed `fetch` becomes `ApiError` with status 0
and code `network_error`.

File downloads (resume files, data exports, tailored PDF/DOCX exports) go through `fetch` because they need the bearer token,
then are saved with an object URL (`lib/browser.ts`).

## Auth flow

- **Access token in memory only.** `lib/api/token-store.ts` keeps the token and the current user in a
  closure. Nothing auth-related is written to `localStorage`, `sessionStorage`, or JS-readable cookies.
- **Refresh cookie.** The backend sets the HttpOnly `cp_refresh` cookie (path `/api/v1/auth/`).
  `POST /auth/refresh/` and `POST /auth/logout/` are sent with `X-CSRF-Protection: 1`.
- **Restoring a session.** `AppShell` (`components/app-shell/app-shell.tsx`) is the client-side guard for
  `(app)`. On first mount it calls `refresh()`. A 401 means signed out and the user is sent to
  `/sign-in?next=<path>`. Network errors show an error with a retry instead of signing out.
- **401 during a request.** The client refreshes once and retries the request with the new token.
  Concurrent 401s share one in-flight refresh (single flight). If another request already refreshed
  while this one was in flight, the new token is reused without another refresh. A cross-tab Web Locks
  mutex wraps the refresh when the browser supports it, so two tabs never rotate the same refresh
  cookie (reusing a rotated token revokes every session on the backend).
- **Refresh rejected.** The store switches to `signed_out`, `onSessionExpired` fires, the query cache
  is cleared, and the user goes to `/sign-in?next=…`. A retried request that still gets 401 also signs
  out; there is never more than one retry.
- **Intentional exits.** Sign out, sign out everywhere, and account deletion go through
  `useAuth().leave(path, action)`, which suppresses the guard's own redirect so the user lands on the
  intended page.
- **`?next=`** is accepted only as a same-origin relative path (`safeNextPath` in `lib/navigation.ts`).

## Data fetching

All server state uses TanStack Query. Hooks in `hooks/` wrap the endpoint functions, keys come from
`lib/query-keys.ts`, and each mutation invalidates what it changes (for example, reviewing facts
refreshes facts, profile versions, the profile, and the dashboard). Defaults: 30 s stale time, no
refetch on focus, and retries only for network and 5xx errors.

Polling:

- Resume version detail polls every 1.5 s while extraction is `pending` or `processing` and stops at
  `completed` or `failed`. TanStack Query stops polling when the component unmounts.
- Search runs poll every 2 s until `completed`, `completed_with_errors`, or `failed`; then the job list
  and dashboard are refreshed once.
- Data exports poll every 3 s while one is pending.
- Resume generations poll every 1.5 s while `pending` or `running` and stop at `completed`,
  `failed`, or `blocked`.

Live workflow updates are described in the next section.

Discover Jobs keeps every filter in the URL (`lib/job-filters.ts` parses, serializes, and builds the
API query with `page_size=25`). The list uses `placeholderData: keepPreviousData` so the current page
stays visible while the next one loads. Text filters apply on submit; selects and checkboxes apply
immediately; any change other than the page resets to page 1.

Display rules that protect accuracy live in `lib/format.ts`: the salary is shown only when the source
published one, posting date and discovery date are labelled separately ("Posted 3 days ago" versus
"Posting date unknown · found 2 days ago"), and pipeline metrics that are not tracked yet show
"Not tracked yet". Job descriptions render as React text with `white-space: pre-wrap`, never
as HTML. External URLs from job sources are rendered as links only when they are absolute http(s) URLs
(`lib/urls.ts`) and always open with `rel="noopener noreferrer"`.

## Live workflow updates

**Why not `EventSource`.** The stream endpoint requires `Authorization: Bearer <token>`, and the access
token lives only in memory. `EventSource` cannot send custom headers, and putting the token in the URL
would leak it into logs and history. The stream is therefore read with `fetch`:
`api().stream(path, options)` in `lib/api/client.ts` runs the same request path as every other call
(bearer token, one shared single-flight refresh on 401, one retry) and returns the response with its
body unread.

**Parser (`lib/sse.ts`).** `createSseParser` follows the WHATWG event-stream rules: LF, CRLF and CR line
endings (a CR at the end of a chunk is treated as a line end and a following LF is skipped), multi-line
`data:` joined with `\n`, `event:`, `id:` (carried over between events, ignored if it contains NUL),
`retry:`, `:` comments (heartbeats such as `: ping`), one optional leading space, a leading BOM, and an
incomplete trailing event dropped at end of stream. `readEventStream` decodes with `TextDecoder` in
streaming mode, so a multi-byte UTF-8 character split across chunks is kept until it is complete.

**Reconnects.** `connectEventStream` remembers the last `id:` and reconnects with `Last-Event-ID` (and
`?after=`) after a drop, with exponential backoff (1, 2, 4, 8, 16 s) for at most 5 consecutive failed
attempts. A connection that delivered at least one frame resets the count. It stops when a
`workflow.status` event carries a terminal status, ignores frames after it, and resolves (never throws)
on abort. Non-retryable errors (4xx other than 408/429, including a session that could not be refreshed)
stop it.

**Polling fallback (`lib/live-events.ts`).** `followWorkflowEvents` uses the stream when `ReadableStream`
and `TextDecoder` exist and falls back to `GET events/?after=<last sequence>` every 1.5 s when the
response is not `text/event-stream`, when the first connection delivers no frame (not even a heartbeat)
within 10 s, or when reconnects run out. The 10 s check exists because a proxy can buffer the whole
response; the Next.js dev server's rewrite proxy may do this. A connection that goes silent for 45 s
after working is dropped and reconnected. Polling stops at a terminal `workflow_status`; a terminal page
that still had events is followed by one more immediate fetch so trailing events are not missed. All
timers go through an injected `Scheduler`, which is how the tests drive them.

**Reducer (`lib/workflow-state.ts`).** `applyWorkflowEvents` applies events to the cached
`WorkflowDetail` in sequence order and ignores any event whose sequence is not above the last applied one,
so duplicates after a reconnect, a replay from sequence 0, or out-of-order delivery cannot change the
result. `task.status` patches the task (status, attempt, summary, error, timing, LLM usage, output
preview, or a full `task` object); stage status is taken from the payload when present and otherwise
derived from the stage's tasks (stages without tasks, such as `later_steps`, keep the server value);
progress keeps the server's unit (tasks or stages). Unknown fields and malformed payloads are ignored.

**Hook (`useWorkflowLive` in `hooks/agent.ts`).** It fetches the detail, starts `followWorkflowEvents`
while the workflow is not terminal, writes reducer output into the TanStack Query cache entry for the
workflow (so the inline card, the assistant's activity pane and the detail page share one source),
refetches the detail on `workflow.report` and on a terminal status (then refreshes workflow lists,
activity, dashboard, jobs, usage and conversations), and aborts on unmount or when the id changes. It
exposes `liveState` (`connecting`, `streaming`, `reconnecting`, `polling`, `ended`, `error`), shown as a
small badge.

## Theming

`app/globals.css` defines light and dark design tokens as CSS variables on `:root` and `.dark`, maps
them into Tailwind with `@theme inline`, and switches the `dark:` variant to the class with
`@custom-variant dark (&:where(.dark, .dark *));`. Tailwind is loaded with `@import "tailwindcss";` and
the `@tailwindcss/postcss` plugin in `postcss.config.mjs` (Turbopack processes PostCSS configs:
`docs/01-app/03-api-reference/08-turbopack.mdx` in the Next.js docs).

The preference (light, dark, or system) is stored in `localStorage` under `careerpilot-theme`; it is a
display preference, not a secret. A static inline script in `app/layout.tsx` applies the class before
the first paint, following the Next.js guide `docs/01-app/02-guides/preventing-flash-before-hydration.mdx`.
`ThemeProvider` reads the preference with `useSyncExternalStore` (server snapshot: system) and
re-applies it in a layout effect, which also covers React's development-mode remount.

Text and background token pairs are chosen for WCAG AA contrast in both themes. Focus is always
visible (`:focus-visible` outline in the ring color), and motion is limited to short color and
opacity transitions that are disabled under `prefers-reduced-motion`.

## Accessibility

- Every form control has a label. `Field` passes `id`, `aria-invalid`, and `aria-describedby` (hint and
  error) to its control.
- Dialogs use the native `<dialog>` with `showModal()`: focus is trapped, Escape closes, and focus returns
  to the opener.
- The user menu follows the menu-button pattern (arrow keys, Home/End, Escape returns focus). Tabs follow
  the WAI-ARIA tabs pattern. The mobile navigation closes on Escape and after navigation.
- Status changes (uploads, saves, search progress) are announced with `role="status"`; errors use
  `role="alert"`.

## Testing

```bash
cd frontend
npm run test:unit      # node --test "tests/unit/**/*.test.ts"
```

The tests use `node:test` and `node:assert/strict` and run the TypeScript sources directly with Node's
built-in type stripping. That is why `lib/` uses only erasable TypeScript syntax
(`erasableSyntaxOnly: true`: no enums, namespaces, or parameter properties) and `.ts` import
extensions (`allowImportingTsExtensions: true`). `fetch` is replaced with a recording mock in
`tests/unit/helpers.ts`.

Covered: the API client (trailing slashes, query strings, credentials, CSRF header on refresh and
logout, bearer token, multipart without a JSON content type, error envelope parsing, network errors,
401 → one refresh → retry, concurrent 401s sharing one refresh, refresh failure → signed out, no retry
loop), every endpoint module's request shape for the important calls, job filter parsing and
serialization, onboarding step logic, fact grouping, labels and typed payload forms, date, salary and
freshness formatting, validation rules that mirror the backend, consent state, upload pre-checks,
search profile validation, URL safety, navigation (`safeNextPath`), and the theme init script.

Agent tests add: the SSE parser (chunk boundaries down to single characters, CRLF and CR, CRLF split across
chunks, multi-line data, comments, ids, retry, BOM, UTF-8 split across chunks), reconnect with
`Last-Event-ID` and backoff, stop on terminal, abort, buffered-stream detection, the stream request
through the API client (401 → refresh → retry with the new token), polling with a fake scheduler
(cursor, interval, terminal stop, retryable and non-retryable errors, abort), stream-to-polling
fallback, the workflow reducer (task and stage status, progress, idempotency, ordering, report,
timing), report-to-text, score and category formatting, settings validation, composer rules, and the
agent endpoint request shapes (trailing slashes, `events/?after=`, chat body, settings `PUT`, jobs
`ordering=-match_score` and `min_score`). Shared fixtures are in `tests/unit/agent-fixtures.ts` and
`tests/unit/fake-timers.ts`.

Tailoring tests add: the tailoring endpoint request shapes (trailing slashes, `format=` on both exports with the
file `Accept` type, the `job_id`/`status`/`accepted`/`page` list filters, the tailor body with only the
given options, revert/restore/accept/delete paths, and the 403/409/422 error codes), polling stop rules,
progress steps, accept and export rules, regenerate input, page-limit parsing, Studio URL helpers, the
document helpers (plain text, lookups, counts, page geometry), diff highlights (every change type,
reverted changes, merged kinds, stable order, rephrase fallback, target labels), keyword coverage
(percentages, ordering, gaps, stuffing), gate ordering and summaries, the "Prepared resumes" report text,
and the `max_tailored_resumes` range. Fixtures are in `tests/unit/resume-fixtures.ts`.

React components are not unit-tested yet; adding a component test setup (for example Vitest with
Testing Library) is a natural next step.

Browser tests live in `frontend/e2e/` (`npm run test:e2e`, Playwright, desktop and mobile Chromium). See
`frontend/e2e/README.md`.
