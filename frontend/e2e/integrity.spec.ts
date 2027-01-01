// Earlier applications (possible and strong duplicates) and reporting an earlier submission.
import { expect, test, type Page } from "@playwright/test";

import { approvedApplication, createApplication, findJob, type Job } from "./support/api.ts";
import {
  JOBS,
  expireApproval,
  region,
  signIn,
  statusGroup,
  submittedButton,
  useAccount,
} from "./support/fixtures.ts";

const account = useAccount("integrity");

function manualJob(title: string, companyName: string, applyUrl: string): Promise<Job> {
  return account().post<Job>("/jobs/manual/", {
    title,
    company_name: companyName,
    location_text: "Pune, India",
    description_text: "Synthetic posting: build internal platform services with Python and PostgreSQL.",
    apply_url: applyUrl,
  });
}

test("a possible duplicate is reviewed and confirmed as a different vacancy", async ({ page }) => {
  // Same company, title and location, but a different posting link: a weak signal only.
  const title = "Platform Engineer";
  const company = "Globex Demo Works";
  const firstJob = await manualJob(title, company, "https://example.com/manual-jobs/platform-a");
  const first = await createApplication(account(), firstJob);

  await signIn(page, account(), `/applications/${first.id}`);
  const check = region(page, "Duplicate check");
  await expect(check).toContainText("No known earlier application");

  const secondJob = await manualJob(title, company, "https://example.com/manual-jobs/platform-b");
  expect(secondJob.id).not.toBe(firstJob.id);
  const second = await createApplication(account(), secondJob);
  await page.goto(`/applications/${second.id}`);

  await expect(check).toContainText("Possible duplicate - please review");
  const matches = check.getByRole("list", { name: "Matching applications" });
  await expect(matches).toContainText(company);
  await expect(matches.getByRole("link", { name: title, exact: true })).toHaveAttribute(
    "href",
    `/applications/${first.id}`,
  );

  const separate = check.getByRole("button", { name: "This is a different vacancy" });
  const endpoint = new RegExp(`/api/v1/applications/${second.id}/confirm-separate/$`);
  await page.route(endpoint, (route) =>
    route.fulfill({
      status: 409,
      json: { error: { code: "conflict", message: "Synthetic conflict", details: null } },
    }),
  );
  await separate.click();
  await expect(
    check.getByRole("alert").filter({ hasText: "This application changed elsewhere" }),
  ).toBeVisible();
  await page.unroute(endpoint);

  await separate.click();
  await expect(check).toContainText("No known earlier application");
  await expect(separate).toHaveCount(0);
  await expect(matches).toHaveCount(0);
});

test("a submitted job cannot be applied to again through the same posting link", async ({ page }) => {
  const job = findJob(account(), ...JOBS.tailspin);
  const approved = await approvedApplication(account(), job);
  await account().post(`/applications/${approved.id}/mark-submitted/`, {
    confirmation_reference: "E2E-REF-3",
  });

  const { apply_url: applyUrl } = await account().get<{ apply_url: string }>(`/jobs/${job.id}/`);
  // The same link is the same posting, so the entry is merged into the existing job.
  const again = await manualJob("Backend Engineer, reposted", job.company_name, applyUrl);
  expect(again.id).toBe(job.id);
  await expect(createApplication(account(), again)).rejects.toThrow("already_applied");

  await signIn(page, account(), `/jobs/${again.id}`);
  await page.getByRole("button", { name: "Prepare application", exact: true }).click();
  await expect(page.getByRole("alert").filter({ hasText: "You already applied to this job" })).toBeVisible();
});

/** Opens the earlier-submission form of an application whose approval expired. */
async function openPastSubmission(page: Page, applicationId: string) {
  expireApproval(applicationId);
  await signIn(page, account(), `/applications/${applicationId}`);
  await expect(region(page, "Approval").getByText("Approval expired", { exact: true })).toBeVisible();
  await expect(submittedButton(page)).toHaveCount(0);

  await page.getByRole("button", { name: "I had already submitted this" }).click();
  const form = page.getByRole("form", { name: "Record an earlier submission" });
  await expect(form).toContainText("It is not approval to submit now");
  await expect(form).toContainText("It counts as confirmed only with a confirmation reference.");
  const record = form.getByRole("button", { name: "Record my earlier submission" });
  await expect(record).toBeDisabled();
  await form.getByRole("checkbox", { name: "I already submitted this application myself" }).check();
  return { form, record };
}

test("an earlier submission with a reference is recorded as submitted", async ({ page }) => {
  const approved = await approvedApplication(account(), findJob(account(), ...JOBS.contoso));
  const { form, record } = await openPastSubmission(page, approved.id);
  await form.getByRole("textbox", { name: "Earlier confirmation reference" }).fill("E2E-PAST-1");
  await record.click();

  await expect(statusGroup(page)).toHaveText("Submitted");
  const attempts = region(page, "Submission attempts");
  await expect(attempts).toContainText("Reference E2E-PAST-1");
  await expect(attempts).toContainText("Reported after the fact");
  await expect(form).toHaveCount(0);
});

test("an earlier submission without a reference stays unconfirmed", async ({ page }) => {
  const approved = await approvedApplication(account(), findJob(account(), ...JOBS.northwind));
  const { record } = await openPastSubmission(page, approved.id);
  await record.click();

  await expect(statusGroup(page)).toHaveText("Submission unconfirmed");
  await expect(region(page, "Submission attempts")).toContainText("Reported after the fact");
});
