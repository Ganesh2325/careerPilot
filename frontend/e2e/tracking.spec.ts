import { expect, test } from "@playwright/test";

import { approvedApplication, createApplication, findJob, readyApplication } from "./support/api.ts";
import { JOBS, approveButton, region, signIn, statusGroup, useAccount } from "./support/fixtures.ts";

const account = useAccount("tracking");
const LIST = /\/api\/v1\/applications\/\?/;
const FAILURE = {
  status: 500,
  json: { error: { code: "server_error", message: "Synthetic failure", details: null } },
};

// Keep this first: it needs an account without applications.
test("empty state", async ({ page }) => {
  await signIn(page, account(), "/applications?view=list");
  await expect(page.getByText("No applications yet")).toBeVisible();
  await expect(page.getByRole("link", { name: "Discover jobs", exact: true })).toBeVisible();
});

test("filters", async ({ page }) => {
  const tailspin = findJob(account(), ...JOBS.tailspin);
  const contoso = findJob(account(), ...JOBS.contoso);
  await createApplication(account(), tailspin);
  await readyApplication(account(), contoso);
  await signIn(page, account(), "/applications?view=list");

  const filters = page.getByRole("search", { name: "Filter applications" });
  const first = page.getByRole("link", { name: tailspin.title, exact: true });
  const second = page.getByRole("link", { name: contoso.title, exact: true });

  await filters.getByRole("searchbox", { name: "Company or role" }).fill("Tailspin");
  await filters.getByRole("button", { name: "Search", exact: true }).click();
  await expect(second).toHaveCount(0);
  await expect(first).toBeVisible();

  await filters.getByRole("searchbox", { name: "Company or role" }).fill("no-such-company");
  await filters.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByText("No applications match these filters")).toBeVisible();
  await filters.getByRole("button", { name: "Clear filters" }).click();
  await expect(second).toBeVisible();

  await filters.locator("summary").click();
  const shortlisted = filters.getByRole("checkbox", { name: "Shortlisted" });
  await shortlisted.click();
  await expect(shortlisted).toBeChecked();
  await expect(page).toHaveURL(/status=shortlisted/);
  await expect(second).toHaveCount(0);
  await expect(first).toBeVisible();
});

test("status changes, notes, follow-up date, and history", async ({ page }) => {
  const approved = await approvedApplication(account(), findJob(account(), ...JOBS.northwind));
  await account().post(`/applications/${approved.id}/mark-submitted/`, {
    confirmation_reference: "E2E-REF-2",
  });
  await signIn(page, account(), `/applications/${approved.id}`);

  const progress = region(page, "Submission and progress");
  await progress.getByRole("combobox", { name: "New status" }).selectOption("interview_scheduled");
  await progress.getByRole("textbox", { name: "Note", exact: true }).fill("Synthetic interview note");
  await progress.getByRole("button", { name: "Update status" }).click();
  await expect(statusGroup(page)).toHaveText("Interview scheduled");
  await expect(region(page, "History")).toContainText("Submitted to Interview scheduled");
  await expect(region(page, "History")).toContainText("Synthetic interview note");

  const notes = region(page, "Notes and follow-up");
  await notes.getByRole("textbox", { name: "Notes", exact: true }).fill("Synthetic follow-up notes");
  await notes.getByLabel("Follow-up date").fill("2031-05-17");
  const saved = page.waitForResponse(
    (response) => response.request().method() === "PATCH" && response.url().includes(approved.id),
  );
  await notes.getByRole("button", { name: "Save notes" }).click();
  expect((await saved).ok()).toBe(true);
  await page.reload();
  await expect(notes.getByRole("textbox", { name: "Notes", exact: true })).toHaveValue(
    "Synthetic follow-up notes",
  );
  await expect(notes.getByLabel("Follow-up date")).toHaveValue("2031-05-17");
});

test("loading and error states", async ({ page }) => {
  const ready = await readyApplication(account(), findJob(account(), ...JOBS.fabrikam));
  await signIn(page, account());

  let release = () => {};
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(LIST, async (route) => {
    await held;
    await route.continue();
  });
  await page.goto("/applications?view=list");
  await expect(page.getByRole("status", { name: "Loading applications" })).toBeVisible();
  release();
  await expect(page.getByRole("status", { name: "Loading applications" })).toHaveCount(0);
  await page.unrouteAll({ behavior: "wait" });

  await page.route(LIST, (route) => route.fulfill(FAILURE));
  await page.reload();
  const listError = page.getByRole("alert").filter({ hasText: "Could not load applications" });
  await expect(listError).toContainText("Synthetic failure");
  await page.unroute(LIST);
  await listError.getByRole("button", { name: "Try again" }).click();
  await expect(listError).toHaveCount(0);

  const detail = new RegExp(`/api/v1/applications/${ready.id}/$`);
  await page.route(detail, (route) => route.fulfill(FAILURE));
  await page.goto(`/applications/${ready.id}`);
  const detailError = page.getByRole("alert").filter({ hasText: "Could not load this application" });
  await expect(detailError).toBeVisible();
  await page.unroute(detail);
  await detailError.getByRole("button", { name: "Try again" }).click();
  await expect(statusGroup(page)).toHaveText("Awaiting approval");

  const approve = new RegExp(`/api/v1/applications/${ready.id}/approve/$`);
  await page.route(approve, (route) => route.fulfill(FAILURE));
  await approveButton(page).click();
  await expect(page.getByRole("alert").filter({ hasText: "That did not work" })).toContainText(
    "Synthetic failure",
  );
  await expect(statusGroup(page)).toHaveText("Awaiting approval");
});
