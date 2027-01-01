import { expect, test } from "@playwright/test";

import { createApplication, findJob } from "./support/api.ts";
import { JOBS, passwordField, signIn, useAccount } from "./support/fixtures.ts";

const owner = useAccount("auth-owner");
const other = useAccount("auth-other");

test("sign-in shows validation errors and rejects wrong credentials", async ({ page }) => {
  await page.goto("/sign-in");
  const email = page.getByRole("textbox", { name: "Email", exact: true });
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(email).toHaveAttribute("aria-invalid", "true");
  await expect(passwordField(page)).toHaveAccessibleDescription("Enter your password.");

  await email.fill(owner().email);
  await passwordField(page).fill("not-the-password");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Could not sign in" })).toBeVisible();
});

test("sign in, sign out, and protected routes redirect to sign-in", async ({ page }) => {
  await page.goto("/applications");
  await expect(page).toHaveURL(/\/sign-in\?next=%2Fapplications$/);

  await signIn(page, owner(), "/applications");
  await expect(page.getByRole("heading", { name: "My Applications" })).toBeVisible();

  await page.getByRole("button", { name: /Account menu/ }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/sign-in$/);

  await page.goto("/applications");
  await expect(page).toHaveURL(/\/sign-in\?next=%2Fapplications$/);
});

test("another user cannot open an application by its address", async ({ page }) => {
  const job = findJob(owner(), ...JOBS.tailspin);
  const { id } = await createApplication(owner(), job);

  await expect(other().get(`/applications/${id}/`)).rejects.toThrow("HTTP 404");

  await signIn(page, other(), `/applications/${id}`);
  await expect(page.getByText("Application not found")).toBeVisible();
  await expect(page.getByRole("heading", { name: job.title })).toHaveCount(0);
});
