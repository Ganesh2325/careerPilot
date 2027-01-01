// Browser tests. See e2e/README.md. Starts a throwaway Django backend and a production Next.js build.
import { defineConfig, devices } from "@playwright/test";

import { BACKEND_DIR, BACKEND_ENV, BACKEND_URL, FRONTEND_URL, PYTHON } from "./e2e/support/env.ts";

const python = JSON.stringify(PYTHON);

export default defineConfig({
  testDir: "./e2e",
  // One worker: the backend uses SQLite and a single background thread.
  workers: 1,
  fullyParallel: false,
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  timeout: 90_000,
  // Failing requests are retried twice by the app before an error is shown.
  expect: { timeout: 15_000 },
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: FRONTEND_URL,
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
    video: "off",
  },
  projects: [
    { name: "desktop-chromium", use: { ...devices["Desktop Chrome"] } },
    { name: "mobile-chromium", use: { ...devices["Pixel 7"] } },
  ],
  webServer: [
    {
      command:
        "node ../frontend/e2e/support/reset-data.mjs && " +
        `${python} manage.py migrate --noinput > var/e2e/migrate.log 2>&1 && ` +
        `${python} manage.py runserver 127.0.0.1:8000 --noreload > var/e2e/server.log 2>&1`,
      cwd: BACKEND_DIR,
      env: BACKEND_ENV,
      url: `${BACKEND_URL}/api/v1/health/live/`,
      reuseExistingServer: false,
      timeout: 180_000,
    },
    {
      command: "npm run build && npm run start",
      env: { BACKEND_URL, NEXT_TELEMETRY_DISABLED: "1" },
      url: `${FRONTEND_URL}/sign-in`,
      reuseExistingServer: false,
      timeout: 300_000,
    },
  ],
});
