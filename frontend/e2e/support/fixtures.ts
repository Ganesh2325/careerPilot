import { execFileSync } from "node:child_process";

import { expect, test, type APIRequestContext, type Locator, type Page } from "@playwright/test";

import { createAccount, type Account } from "./api.ts";
import { BACKEND_DIR, BACKEND_ENV, PYTHON } from "./env.ts";

/** Demo jobs (backend/connectors/job_sources/mock.py) that a verified fresher profile can apply to. */
export const JOBS = {
  tailspin: ["Backend Engineer (Python)", "Tailspin Demo Travel"],
  contoso: ["Senior Java Backend Engineer", "Contoso Demo Systems"],
  northwind: ["Java Backend Engineer", "Northwind Demo Labs"],
  fabrikam: ["Python Developer", "Fabrikam Demo Analytics"],
} as const;

/** One isolated account for the calling test file (per project). */
export function useAccount(label: string): () => Account {
  let context: APIRequestContext | undefined;
  let account: Account | undefined;
  test.beforeAll(async ({ playwright }) => {
    test.setTimeout(180_000);
    context = await playwright.request.newContext();
    account = await createAccount(context, label);
  });
  test.afterAll(async () => {
    await context?.dispose();
  });
  return () => {
    if (!account) throw new Error("The test account was not created.");
    return account;
  };
}

export const passwordField = (page: Page): Locator => page.getByLabel(/^Password\s*\*?$/);

export async function signIn(page: Page, account: Account, path = "/dashboard"): Promise<void> {
  await page.goto(`/sign-in?next=${encodeURIComponent(path)}`);
  await page.getByRole("textbox", { name: "Email", exact: true }).fill(account.email);
  await passwordField(page).fill(account.password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.waitForURL((url) => url.pathname + url.search === path);
}

export const region = (page: Page, name: string): Locator => page.getByRole("region", { name, exact: true });

export const statusGroup = (page: Page): Locator => page.getByRole("group", { name: "Application status" });

export const approveButton = (page: Page): Locator =>
  page.getByRole("button", { name: "Approve", exact: true });

export const submittedButton = (page: Page): Locator =>
  page.getByRole("button", { name: "I submitted it on the employer site" });

/** The same command the backend team provides for testing; only works with E2E_TESTING=true. */
export function expireApproval(applicationId: string): void {
  execFileSync(PYTHON, ["manage.py", "e2e_expire_approval", applicationId], {
    cwd: BACKEND_DIR,
    env: { ...process.env, ...BACKEND_ENV },
    stdio: "pipe",
  });
}

/** Presses Tab until the target has focus, proving it is reachable by keyboard. */
export async function tabTo(page: Page, target: Locator, limit = 200): Promise<void> {
  await expect(target).toBeEnabled();
  for (let i = 0; i < limit; i += 1) {
    await page.keyboard.press("Tab");
    if (await target.evaluate((element) => element === document.activeElement)) return;
  }
  throw new Error("The control could not be reached with the Tab key.");
}

export async function expectNoHorizontalOverflow(page: Page): Promise<void> {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
}
