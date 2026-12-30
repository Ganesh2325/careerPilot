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
| `lib/api/`           | `client.ts` (fetch wrapper), `errors.ts`, `token-store.ts`, `instance.ts`, and one module per API area with one function per endpoint.                                                                                               |
| `lib/types.ts`       | Shared API types, mirroring the backend serializers.                                                                                                                                                                                 |
| `lib/query-keys.ts`  | Every query key.                                                                                                                                                                                                                     |
| `tests/unit/`        | `node:test` suites for `lib/`.                                                                                                                                                                                                       |

Screens for later phases (AI Job Assistant, My Applications, Company Intelligence, Recruiter Outreach,
Interview Preparation, Agent Activity) render the shared `ComingSoon` component, which explains what the
screen will do. They contain no data and no actions.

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

File downloads (resume files, data exports) go through `fetch` because they need the bearer token,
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

Discover Jobs keeps every filter in the URL (`lib/job-filters.ts` parses, serializes, and builds the
API query with `page_size=25`). The list uses `placeholderData: keepPreviousData` so the current page
stays visible while the next one loads. Text filters apply on submit; selects and checkboxes apply
immediately; any change other than the page resets to page 1.

Display rules that protect accuracy live in `lib/format.ts`: the salary is shown only when the source
published one, posting date and discovery date are labelled separately ("Posted 3 days ago" versus
"Posting date unknown · found 2 days ago"), and pipeline metrics that are not tracked yet show
"Not tracked yet · Phase N". Job descriptions render as React text with `white-space: pre-wrap`, never
as HTML. External URLs from job sources are rendered as links only when they are absolute http(s) URLs
(`lib/urls.ts`) and always open with `rel="noopener noreferrer"`.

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

React components are not unit-tested yet; adding a component test setup (for example Vitest with
Testing Library) and Playwright end-to-end tests is the natural next step.
