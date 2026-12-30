# CareerPilot web frontend

Next.js 16 (App Router) + React 19 + TanStack Query 5 + Tailwind CSS 4. It covers the Phase 1 screens
(auth, onboarding, dashboard, Resume Studio, Career Profile, settings) and the Phase 2 job discovery
screens (Discover Jobs, job detail, integrations).

## Setup

```bash
cd frontend
npm install
cp .env.example .env.local   # optional; defaults to http://localhost:8000
npm run dev                  # http://localhost:3000
```

Run the Django backend as described in `../docs/local-development.md`. The backend's `FRONTEND_URL`
must point at this app (default `http://localhost:3000`) so email links open the right pages.

### Environment

| Variable      | Used by                   | Default                 | Purpose                                                     |
| ------------- | ------------------------- | ----------------------- | ----------------------------------------------------------- |
| `BACKEND_URL` | `next.config.ts` (server) | `http://localhost:8000` | Where `/api/v1/*` is proxied. Never exposed to the browser. |

The browser only talks to this app's origin. `next.config.ts` rewrites `/api/v1/:path*` to
`${BACKEND_URL}/api/v1/:path*/`, keeping Django's trailing slashes (see `docs/frontend.md`).

## Scripts

| Script                 | What it does                                                      |
| ---------------------- | ----------------------------------------------------------------- |
| `npm run dev`          | Development server                                                |
| `npm run build`        | Production build (also type-checks with the project's `tsc`)      |
| `npm start`            | Serve the production build                                        |
| `npm run typecheck`    | `tsc --noEmit`                                                    |
| `npm run test:unit`    | Unit tests for `lib/` with Node's built-in runner (`node --test`) |
| `npm run format`       | Prettier (write)                                                  |
| `npm run format:check` | Prettier (check)                                                  |

Unit tests need Node 22.18+ or 24 (built-in TypeScript type stripping); they have no npm dependencies.

## Layout

```
app/                 Routes. (auth) = public auth pages, (app) = signed-in shell.
components/ui/       Small accessible primitives (Button, Input, Dialog, Tabs, ...).
components/<area>/   Screen components (dashboard, resumes, profile, jobs, settings, ...).
hooks/               TanStack Query hooks per API area (queries, mutations, invalidation).
lib/                 Framework-free logic: API client and endpoints, types, formatting,
                     validation, filters, onboarding steps. Tested in tests/unit/.
tests/unit/          node:test suites with a mocked fetch.
```

More detail on the auth flow, data fetching, theming, and testing: `../docs/frontend.md`.
