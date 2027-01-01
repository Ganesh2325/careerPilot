// Builds isolated, synthetic accounts through the API. Tokens and passwords stay in memory: they
// never appear in test titles, attachments, or assertion messages.
import { randomBytes } from "node:crypto";
import { readFileSync } from "node:fs";
import path from "node:path";

import type { APIRequestContext, APIResponse } from "@playwright/test";

import { BACKEND_DIR, BACKEND_URL, SERVER_LOG } from "./env.ts";

const RESUME = path.join(BACKEND_DIR, "tests", "fixtures", "resumes", "fresher_fullstack.txt");

export interface Job {
  id: string;
  title: string;
  company_name: string;
}

export interface Question {
  id: string;
  key: string;
  label: string;
  field_type: string;
  required: boolean;
  sensitive: boolean;
  options: string[];
  answer: { text: string; requires_confirmation: boolean };
}

export interface Detail {
  id: string;
  status: string;
  review_checksum: string;
  allowed_actions: string[];
  questions: Question[];
  cover_letter: { text: string; version: number } | null;
}

export interface Account {
  email: string;
  password: string;
  fullName: string;
  /** Demo jobs returned by this account's search. */
  jobs: Job[];
  get<T>(url: string): Promise<T>;
  post<T>(url: string, data?: unknown): Promise<T>;
}

async function body<T>(response: APIResponse, what: string): Promise<T> {
  // Only the status and error code: response bodies may hold tokens.
  if (!response.ok()) {
    const error = (await response.json().catch(() => null)) as { error?: { code?: string } } | null;
    throw new Error(`${what} failed: HTTP ${response.status()} ${error?.error?.code ?? ""}`);
  }
  return (response.status() === 204 ? undefined : await response.json()) as T;
}

export async function waitFor<T>(
  what: string,
  read: () => Promise<T | null | undefined> | T | null | undefined,
): Promise<T> {
  const deadline = Date.now() + 60_000;
  for (;;) {
    const value = await read();
    if (value) return value;
    if (Date.now() > deadline) throw new Error(`Timed out waiting for ${what}.`);
    await new Promise((resolve) => setTimeout(resolve, 300));
  }
}

/** The uid and token of the verification email printed by Django's console backend. */
function verificationLink(email: string): { uid: string; token: string } | null {
  let log: string;
  try {
    log = readFileSync(SERVER_LOG, "utf8");
  } catch {
    return null;
  }
  const marker = `To: ${email}`;
  for (const message of log.split(/^-{20,}\r?$/m)) {
    const start = message.indexOf(marker);
    if (start === -1) continue;
    // Slice from "To: <email>" so prior Celery task logs in the same chunk are ignored.
    const found = /verify-email\?uid=([^&\s]+)&token=([^\s"\\]+)/.exec(message.slice(start));
    if (found?.[1] && found[2]) return { uid: found[1], token: found[2] };
  }
  return null;
}

/**
 * register, verify the email, upload the fixture resume, verify its facts, create a search
 * profile, finish onboarding, and run a search against the demo job source.
 */
export async function createAccount(request: APIRequestContext, label: string): Promise<Account> {
  const api = `${BACKEND_URL}/api/v1`;
  const email = `e2e-${label}-${randomBytes(5).toString("hex")}@example.com`;
  const password = `E2e!${randomBytes(12).toString("base64url")}`;
  const fullName = "Aarav Mehta";

  await body(
    await request.post(`${api}/auth/register/`, {
      data: { email, password, full_name: fullName, consents: ["terms_and_privacy", "resume_processing"] },
    }),
    "register",
  );
  const link = await waitFor("the verification email", () => verificationLink(email));
  await body(await request.post(`${api}/auth/verify-email/`, { data: link }), "verify email");
  const session = await body<{ access: string }>(
    await request.post(`${api}/auth/login/`, { data: { email, password } }),
    "login",
  );
  const headers = { Authorization: `Bearer ${session.access}` };

  const get = async <T>(url: string) => body<T>(await request.get(`${api}${url}`, { headers }), `GET ${url}`);
  const post = async <T>(url: string, data: unknown = {}) =>
    body<T>(await request.post(`${api}${url}`, { headers, data }), `POST ${url}`);
  const patch = async (url: string, data: unknown) =>
    body(await request.patch(`${api}${url}`, { headers, data }), `PATCH ${url}`);

  await body(
    await request.post(`${api}/resumes/upload/`, {
      headers,
      multipart: { file: { name: "fresher.txt", mimeType: "text/plain", buffer: readFileSync(RESUME) } },
    }),
    "upload resume",
  );
  const facts = await waitFor("extracted facts", async () => {
    const page = await get<{ count: number; results: { id: string }[] }>(
      "/profile/facts/?status=unverified&page_size=100",
    );
    return page.results.length ? page.results : null;
  });
  await post("/profile/facts/review/", { verify: facts.map((fact) => fact.id) });
  await patch("/profile/", {
    headline: "Backend developer",
    location: "Pune, India",
    phone: "+91 90000 00000",
    experience_level: "fresher",
  });
  await post("/profile/search-profiles/", {
    name: "E2E search",
    target_titles: ["Backend Developer", "Python Developer", "Java Backend Developer"],
    locations: ["India"],
    work_modes: ["remote", "hybrid", "onsite"],
    employment_types: ["full_time", "internship"],
    experience_levels: ["fresher"],
    required_skills: ["Java", "Python"],
    industries: ["Software"],
  });
  await patch("/profile/onboarding/", { completed: true });

  const run = await post<{ id: string }>("/jobs/search/", { freshness_days: 60 });
  await waitFor("the job search", async () => {
    const state = await get<{ status: string }>(`/jobs/search-runs/${run.id}/`);
    return state.status === "pending" || state.status === "running" ? null : state.status;
  });
  const jobs = (await get<{ results: Job[] }>("/jobs/?page_size=50")).results;

  return { email, password, fullName, jobs, get, post };
}

export function findJob(account: Account, title: string, company: string): Job {
  const job = account.jobs.find((j) => j.title === title && j.company_name === company);
  if (!job) throw new Error(`The demo job "${title}" at ${company} was not returned by the search.`);
  return job;
}

export async function createApplication(account: Account, job: Job): Promise<Detail> {
  return account.post<Detail>("/applications/", { job_id: job.id });
}

export async function prepareApplication(account: Account, job: Job): Promise<Detail> {
  const { id } = await createApplication(account, job);
  await account.post(`/applications/${id}/prepare/`);
  return waitFor("preparation", async () => {
    const detail = await account.get<Detail>(`/applications/${id}/`);
    return detail.status === "preparing" ? null : detail;
  });
}

/** Synthetic values for required and sensitive questions. */
export function syntheticAnswer(question: Question): string {
  if (question.answer.text) return question.answer.text;
  if (question.options.length) return question.options[0] ?? "";
  if (question.field_type === "number") return "0";
  return "Synthetic test answer";
}

/** An application that only needs the user's approval. */
export async function readyApplication(account: Account, job: Job): Promise<Detail> {
  const prepared = await prepareApplication(account, job);
  const answers = prepared.questions
    .filter((q) => q.field_type !== "file" && (q.required || q.answer.requires_confirmation))
    .map((q) => ({ question_id: q.id, text: syntheticAnswer(q), confirm: true }));
  const detail = await account.post<Detail>(`/applications/${prepared.id}/answers/`, { answers });
  if (!detail.allowed_actions.includes("approve")) {
    throw new Error(`Application for "${job.title}" is not ready to approve (status ${detail.status}).`);
  }
  return detail;
}

export async function approvedApplication(account: Account, job: Job): Promise<Detail> {
  const detail = await readyApplication(account, job);
  return account.post<Detail>(`/applications/${detail.id}/approve/`, { checksum: detail.review_checksum });
}
