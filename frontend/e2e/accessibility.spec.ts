import { expect, test } from "@playwright/test";

import { findJob, readyApplication } from "./support/api.ts";
import {
  JOBS,
  approveButton,
  expectNoHorizontalOverflow,
  region,
  signIn,
  statusGroup,
  tabTo,
  useAccount,
} from "./support/fixtures.ts";

const account = useAccount("a11y");

test("key actions work with the keyboard", async ({ page }) => {
  const ready = await readyApplication(account(), findJob(account(), ...JOBS.tailspin));
  await signIn(page, account(), `/applications/${ready.id}`);

  await tabTo(page, approveButton(page));
  await page.keyboard.press("Enter");
  await expect(statusGroup(page)).toHaveText("Approved");

  await page.reload();
  const decline = page.getByRole("button", { name: "Decide not to apply" });
  await tabTo(page, decline);
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog", { name: "Decide not to apply?" });
  await expect(dialog).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(decline).toBeFocused();
});

test("form controls have names and pages do not scroll sideways", async ({ page }) => {
  // This demo job yields resume changes, so the comparison view exists.
  const job = findJob(account(), ...JOBS.fabrikam);
  const ready = await readyApplication(account(), job);
  await signIn(page, account(), `/applications/${ready.id}`);
  await expect(region(page, "What you are approving")).toBeVisible();

  const main = page.getByRole("main");
  for (const role of ["textbox", "combobox", "checkbox", "button", "link"] as const) {
    for (const control of await main.getByRole(role).all()) {
      await expect(control).toHaveAccessibleName(/\S/);
    }
  }
  await expectNoHorizontalOverflow(page);

  await region(page, "Resume").getByRole("button", { name: "Compare with the original resume" }).click();
  await expect(page.getByRole("article", { name: "Tailored resume preview" })).toBeVisible();
  await expectNoHorizontalOverflow(page);

  for (const path of ["/applications?view=board", "/applications?view=list"]) {
    await page.goto(path);
    await expect(page.getByRole("link", { name: job.title, exact: true })).toBeVisible();
    await expectNoHorizontalOverflow(page);
  }
});
