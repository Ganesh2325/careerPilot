import { expect, test } from "@playwright/test";

import { approvedApplication, findJob, readyApplication } from "./support/api.ts";
import {
  JOBS,
  approveButton,
  region,
  signIn,
  statusGroup,
  submittedButton,
  useAccount,
} from "./support/fixtures.ts";

const account = useAccount("submission");

test("reporting is blocked before approval and unconfirmed without a reference", async ({ page }) => {
  const ready = await readyApplication(account(), findJob(account(), ...JOBS.tailspin));
  await expect(account().post(`/applications/${ready.id}/mark-submitted/`)).rejects.toThrow(
    "approval_required",
  );

  await signIn(page, account(), `/applications/${ready.id}`);
  await expect(approveButton(page)).toBeVisible();
  await expect(submittedButton(page)).toHaveCount(0);

  await approveButton(page).click();
  const submission = region(page, "Submission and progress");
  await expect(submission).toContainText(
    "CareerPilot does not submit applications for you. Submit on the employer's site, then record it here.",
  );
  await submittedButton(page).click();
  await expect(statusGroup(page)).toHaveText("Submission unconfirmed");
  await expect(submission).toContainText(
    "You reported submitting this application, but no confirmation reference was recorded.",
  );
});

test("a confirmation reference records the application as submitted", async ({ page }) => {
  const approved = await approvedApplication(account(), findJob(account(), ...JOBS.contoso));
  await signIn(page, account(), `/applications/${approved.id}`);
  await page.getByRole("textbox", { name: "Confirmation reference" }).fill("E2E-REF-1");
  await submittedButton(page).click();
  await expect(statusGroup(page)).toHaveText("Submitted");
  await expect(region(page, "Submission attempts")).toContainText("Reference E2E-REF-1");
});
