import { expect, test } from "@playwright/test";

import { findJob, prepareApplication, readyApplication } from "./support/api.ts";
import { JOBS, approveButton, region, signIn, statusGroup, useAccount } from "./support/fixtures.ts";

const account = useAccount("review");

test("create from a job, prepare, and review the resume and cover letter", async ({ page }) => {
  const job = findJob(account(), ...JOBS.tailspin);
  await signIn(page, account(), `/jobs/${job.id}`);
  await page.getByRole("button", { name: "Prepare application", exact: true }).click();
  await expect(page).toHaveURL(/\/applications\/[0-9a-f-]+$/);
  await expect(statusGroup(page)).toHaveText("Shortlisted");

  await page.getByRole("button", { name: "Prepare documents and answers" }).click();
  await expect(statusGroup(page)).toHaveText("Awaiting approval", { timeout: 60_000 });

  const resume = region(page, "Resume");
  await expect(resume.getByRole("article", { name: "Resume in this application" })).toContainText(
    account().fullName,
  );
  await expect(resume.getByText(/Profile version \d+/)).toBeVisible();
  await expect(resume.getByText(/Application resume version 1/)).toBeVisible();
  await expect(resume.getByRole("list", { name: "Resume checks" })).toContainText("Passed");

  const download = page.waitForEvent("download");
  await resume.getByRole("button", { name: "Open resume file" }).click();
  expect((await download).suggestedFilename()).toMatch(/\.pdf$/);

  await resume.getByRole("button", { name: "Compare with the original resume" }).click();
  await expect(resume.getByRole("article", { name: "Original resume preview" })).toBeVisible();
  await expect(resume.getByRole("article", { name: "Tailored resume preview" })).toBeVisible();

  const letter = region(page, "Cover letter");
  await expect(letter.getByRole("article", { name: "Cover letter preview" })).toContainText(job.company_name);
  await expect(letter.getByRole("list", { name: "Cover letter checks" })).toContainText("Passed");
});

test("standard and sensitive answers, confirmation, and editing", async ({ page }) => {
  const prepared = await prepareApplication(account(), findJob(account(), ...JOBS.contoso));
  await signIn(page, account(), `/applications/${prepared.id}`);
  const questions = region(page, "Questions and answers");
  await expect(questions.getByRole("textbox", { name: "Full name", exact: true })).toHaveValue(
    account().fullName,
  );

  const authorization = questions.getByRole("textbox", { name: "Work authorization", exact: true });
  await expect(authorization).toHaveValue("");
  await authorization.fill("Synthetic: authorized to work in India");
  await questions.getByRole("button", { name: "Save answers" }).click();
  await expect(authorization).toHaveAccessibleDescription("Tick the confirmation box to save this answer.");
  await expect(page.getByText("Save or discard your unsaved changes before approving.")).toBeVisible();
  await expect(approveButton(page)).toBeDisabled();

  await questions.getByRole("checkbox", { name: 'I confirm this answer for "Work authorization"' }).check();
  await questions.getByRole("textbox", { name: "Current location", exact: true }).fill("Pune");
  await questions.getByRole("button", { name: "Save answers" }).click();
  await expect(questions.getByText(/^Confirmed /).first()).toBeVisible();

  const summary = region(page, "What you are approving");
  await expect(summary).toContainText("Work authorization: Synthetic: authorized to work in India");
  await expect(summary).toContainText("Current location: Pune");
  await expect(summary).toContainText("Expected salary: No answer");
});

test("edit the letter, add a question, and see quality blockers", async ({ page }) => {
  const ready = await readyApplication(account(), findJob(account(), ...JOBS.northwind));
  await signIn(page, account(), `/applications/${ready.id}`);
  const letter = region(page, "Cover letter");
  const text = letter.getByRole("textbox", { name: "Letter text" });

  await page.getByText("Add a question from the employer's form").click();
  await page.getByRole("textbox", { name: "Question", exact: true }).fill("Do you hold a valid work permit?");
  await page.getByRole("checkbox", { name: "The employer requires an answer" }).check();
  await page.getByRole("button", { name: "Add question", exact: true }).click();
  await expect(statusGroup(page)).toHaveText("Prepared");
  await expect(region(page, "Readiness").getByText("Do you hold a valid work permit?").first()).toBeVisible();
  await expect(approveButton(page)).toHaveCount(0);

  await text.fill("Hello there.");
  await expect(letter.getByRole("article", { name: "Cover letter preview" })).toHaveText("Hello there.");
  await letter.getByRole("button", { name: "Save letter" }).click();
  await expect(letter.getByRole("list", { name: "Cover letter checks" })).toContainText("Blocking");
  await expect(region(page, "Quality checks")).toContainText("The letter does not name the company.");
  await expect(approveButton(page)).toHaveCount(0);
});
