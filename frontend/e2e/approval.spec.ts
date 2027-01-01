import { expect, test } from "@playwright/test";

import { approvedApplication, findJob, readyApplication } from "./support/api.ts";
import {
  JOBS,
  approveButton,
  expireApproval,
  region,
  signIn,
  statusGroup,
  submittedButton,
  useAccount,
} from "./support/fixtures.ts";

const account = useAccount("approval");
const ADDITION = "\n\nThank you for considering my application.";

test("approving a stale review is rejected, then the current one is approved", async ({ page }) => {
  const ready = await readyApplication(account(), findJob(account(), ...JOBS.tailspin));
  await signIn(page, account(), `/applications/${ready.id}`);
  const summary = region(page, "What you are approving");
  await expect(summary).toContainText("Version 1");
  await expect(summary).toContainText("version 1");
  await expect(
    summary.getByRole("list", { name: "Answers you are approving" }).getByRole("listitem"),
  ).toHaveCount(ready.questions.length);

  // The letter changes elsewhere while this page still shows version 1.
  await account().post(`/applications/${ready.id}/cover-letter/`, {
    text: `${ready.cover_letter?.text}${ADDITION}`,
  });
  await approveButton(page).click();
  await expect(page.getByRole("alert").filter({ hasText: "The application changed" })).toBeVisible();
  await expect(statusGroup(page)).toHaveText("Awaiting approval");
  await expect(summary).toContainText("Version 2");

  await approveButton(page).click();
  await expect(statusGroup(page)).toHaveText("Approved");
});

test("changing a document after approval invalidates it", async ({ page }) => {
  const approved = await approvedApplication(account(), findJob(account(), ...JOBS.contoso));
  await signIn(page, account(), `/applications/${approved.id}`);
  await expect(statusGroup(page)).toHaveText("Approved");

  const letter = region(page, "Cover letter");
  await letter
    .getByRole("textbox", { name: "Letter text" })
    .fill(`${approved.cover_letter?.text}${ADDITION}`);
  await letter.getByRole("button", { name: "Save letter" }).click();

  await expect(page.getByText("Documents changed since you approved")).toBeVisible();
  await expect(statusGroup(page)).toHaveText("Awaiting approval");
  await expect(approveButton(page)).toBeEnabled();
  await expect(submittedButton(page)).toHaveCount(0);
});

test("an expired approval cannot be used", async ({ page }) => {
  const approved = await approvedApplication(account(), findJob(account(), ...JOBS.northwind));
  expireApproval(approved.id);
  await signIn(page, account(), `/applications/${approved.id}`);
  await expect(region(page, "Approval").getByText("Approval expired", { exact: true })).toBeVisible();
  await expect(submittedButton(page)).toHaveCount(0);
  await expect(approveButton(page)).toBeEnabled();
});

test("approve, revoke, and approve again", async ({ page }) => {
  const ready = await readyApplication(account(), findJob(account(), ...JOBS.fabrikam));
  await signIn(page, account(), `/applications/${ready.id}`);
  const approval = region(page, "Approval");

  await approveButton(page).click();
  await expect(approval.getByText(/valid until .* Time remaining: \d+ days?/)).toBeVisible();

  await approval.getByRole("button", { name: "Revoke approval" }).click();
  await expect(approval.getByText("Approval revoked", { exact: true })).toBeVisible();
  await expect(submittedButton(page)).toHaveCount(0);

  await approveButton(page).click();
  await expect(statusGroup(page)).toHaveText("Approved");
});
