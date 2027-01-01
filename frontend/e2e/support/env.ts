// Shared by playwright.config.ts (to start the servers) and the tests (to run management commands).
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));

export const BACKEND_DIR = path.resolve(here, "../../../backend");
export const DATA_DIR = path.join(BACKEND_DIR, "var", "e2e");
export const SERVER_LOG = process.env.E2E_SERVER_LOG ?? path.join(DATA_DIR, "server.log");
export const PYTHON = process.env.E2E_PYTHON || "python";

export const BACKEND_URL = "http://127.0.0.1:8000";
/** "localhost" matches the backend's default FRONTEND_URL, which verification links use. */
export const FRONTEND_URL = "http://localhost:3000";

/** Synthetic, local-only settings. No real provider, mailbox, or job source is contacted. */
export const BACKEND_ENV: Record<string, string> = {
  DJANGO_DEBUG: "true",
  DATABASE_URL: `sqlite:///${path.join(DATA_DIR, "db.sqlite3")}`,
  MEDIA_ROOT: path.join(DATA_DIR, "media"),
  REDIS_URL: "",
  CELERY_TASK_ALWAYS_EAGER: "true",
  BACKGROUND_THREAD: "true",
  LLM_PROVIDER: "mock",
  GEMINI_API_KEY: "",
  JOB_SOURCES_ENABLE_MOCK: "true",
  JOB_SOURCES_ENABLE_FEEDS: "false",
  JOB_SOURCES_ENABLE_MCP: "false",
  ADZUNA_APP_ID: "",
  // Emails are printed to stdout, which the config captures in SERVER_LOG.
  EMAIL_BACKEND: "django.core.mail.backends.console.EmailBackend",
  FRONTEND_URL,
  PYTHONUNBUFFERED: "1",
  E2E_TESTING: "true",
  REFRESH_COOKIE_SECURE: "false",
  JWT_ACCESS_MINUTES: "60",
  THROTTLE_USER: "100000/min",
  THROTTLE_AUTH_LOGIN: "10000/min",
  THROTTLE_AUTH_REGISTER: "10000/min",
  THROTTLE_AUTH_EMAIL: "10000/hour",
  THROTTLE_AUTH_REFRESH: "10000/min",
  THROTTLE_UPLOAD: "10000/hour",
  THROTTLE_JOBS_SEARCH: "10000/hour",
  THROTTLE_JOBS_IMPORT: "10000/hour",
  THROTTLE_AGENT_CHAT: "10000/hour",
  THROTTLE_RESUME_TAILOR: "10000/hour",
};
