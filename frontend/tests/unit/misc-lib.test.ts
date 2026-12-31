import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { createTokenStore } from "../../lib/api/token-store.ts";
import { currentConsents } from "../../lib/consents.ts";
import {
  isNavItemActive,
  NAV_ITEMS,
  needsOnboarding,
  safeNextPath,
  signInPath,
  UPCOMING_FEATURES,
} from "../../lib/navigation.ts";
import { queryKeys } from "../../lib/query-keys.ts";
import { emptySearchProfile, validateSearchProfile } from "../../lib/search-profile.ts";
import { parseTheme, resolveTheme, THEME_INIT_SCRIPT, THEME_STORAGE_KEY } from "../../lib/theme.ts";
import type { ConsentRecord } from "../../lib/types.ts";
import { precheckResumeFile, uploadErrorMessage } from "../../lib/upload.ts";
import { USER } from "./helpers.ts";

describe("navigation", () => {
  it("has the 12 sidebar items with unbuilt screens marked", () => {
    assert.equal(NAV_ITEMS.length, 12);
    const unbuilt = Object.fromEntries(NAV_ITEMS.filter((i) => i.soon).map((i) => [i.label, i.soon]));
    assert.deepEqual(Object.keys(unbuilt), [
      "My Applications",
      "Company Intelligence",
      "Recruiter Outreach",
      "Interview Preparation",
    ]);
    for (const item of NAV_ITEMS.filter((i) => i.soon)) {
      const key = item.href.slice(1) as keyof typeof UPCOMING_FEATURES;
      assert.ok(UPCOMING_FEATURES[key].summary, item.label);
    }
  });

  it("marks active items by prefix", () => {
    const profile = NAV_ITEMS.find((i) => i.href === "/profile");
    assert.ok(profile);
    assert.ok(isNavItemActive(profile, "/profile/review"));
    assert.ok(!isNavItemActive(profile, "/profiles"));
  });

  it("only allows same-origin relative next paths", () => {
    assert.equal(safeNextPath("/jobs?q=go"), "/jobs?q=go");
    assert.equal(safeNextPath(null), "/dashboard");
    assert.equal(safeNextPath("https://evil.example"), "/dashboard");
    assert.equal(safeNextPath("//evil.example"), "/dashboard");
    assert.equal(safeNextPath("/\\evil.example"), "/dashboard");
    assert.equal(safeNextPath("/sign-in"), "/dashboard");
    assert.equal(signInPath("/resumes"), "/sign-in?next=%2Fresumes");
    assert.equal(signInPath("//x"), "/sign-in");
  });
});

describe("token store", () => {
  it("keeps the token in memory and notifies subscribers", () => {
    const store = createTokenStore();
    let calls = 0;
    const unsubscribe = store.subscribe(() => (calls += 1));
    assert.equal(store.getSnapshot().status, "unknown");
    store.setSession("abc", USER);
    const snap = store.getSnapshot();
    assert.equal(store.getSnapshot(), snap, "stable snapshot between changes");
    assert.equal(store.getAccessToken(), "abc");
    store.setUser({ ...USER, full_name: "New" });
    assert.equal(store.getSnapshot().user?.full_name, "New");
    store.clear();
    store.clear();
    assert.equal(store.getSnapshot().status, "signed_out");
    assert.equal(calls, 3);
    unsubscribe();
    store.setSession("x", USER);
    assert.equal(calls, 3);
  });

  it("ignores setUser while signed out", () => {
    const store = createTokenStore();
    store.clear();
    store.setUser(USER);
    assert.equal(store.getSnapshot().user, null);
  });
});

describe("consents", () => {
  const record = (
    purpose: ConsentRecord["purpose"],
    granted_at: string,
    withdrawn_at: string | null = null,
  ) => ({
    id: `${purpose}-${granted_at}`,
    purpose,
    notice_version: "v1",
    granted_at,
    withdrawn_at,
  });

  it("uses the newest record per purpose", () => {
    const states = currentConsents([
      record("resume_processing", "2026-01-01T00:00:00Z", "2026-02-01T00:00:00Z"),
      record("resume_processing", "2026-03-01T00:00:00Z"),
      record("ai_processing", "2026-01-05T00:00:00Z", "2026-01-06T00:00:00Z"),
      record("terms_and_privacy", "2026-01-01T00:00:00Z"),
    ]);
    assert.deepEqual(
      states.map((s) => [s.purpose, s.granted]),
      [
        ["terms_and_privacy", true],
        ["resume_processing", true],
        ["ai_processing", false],
      ],
    );
    assert.equal(currentConsents([])[2]?.since, null);
  });
});

describe("resume upload pre-check", () => {
  it("accepts supported files and rejects others with a reason", () => {
    assert.equal(precheckResumeFile({ name: "CV.PDF", size: 1000, type: "application/pdf" }), null);
    assert.equal(
      precheckResumeFile({ name: "cv.doc", size: 10, type: "" }),
      "Legacy .doc files are not supported. Save as DOCX or PDF.",
    );
    assert.equal(
      precheckResumeFile({ name: "cv.docm", size: 10, type: "" }),
      "Macro-enabled Word files are not accepted.",
    );
    assert.equal(
      precheckResumeFile({ name: "cv.png", size: 10, type: "image/png" }),
      "Upload a PDF, DOCX, or TXT file.",
    );
    assert.equal(precheckResumeFile({ name: "cv.txt", size: 0, type: "text/plain" }), "The file is empty.");
    assert.equal(
      precheckResumeFile({ name: "cv.txt", size: 6 * 1024 * 1024, type: "text/plain" }),
      "The file is larger than 5 MB.",
    );
  });

  it("prefers server messages and knows the codes", () => {
    assert.equal(uploadErrorMessage("malware_detected", "Server text."), "Server text.");
    assert.equal(
      uploadErrorMessage("scan_unavailable"),
      "Upload scanning is temporarily unavailable. Try again in a few minutes.",
    );
    assert.equal(uploadErrorMessage("whatever"), "The upload failed. Try again.");
  });
});

describe("search profile validation", () => {
  it("requires a name and a target title", () => {
    const errors = validateSearchProfile(emptySearchProfile());
    assert.ok(errors.name);
    assert.ok(errors.target_titles);
  });

  it("checks salary rules like the backend", () => {
    const base = {
      ...emptySearchProfile(),
      name: "Backend",
      target_titles: ["Engineer"],
      locations: ["India"],
      work_modes: ["remote" as const],
      employment_types: ["full_time" as const],
      experience_levels: ["fresher" as const],
      required_skills: ["Java"],
      industries: ["Software"],
    };
    assert.deepEqual(validateSearchProfile(base), {});
    assert.equal(
      validateSearchProfile({ ...base, min_salary: 100 }).salary_currency,
      "Add a currency for the salary.",
    );
    assert.equal(
      validateSearchProfile({ ...base, salary_currency: "USD", min_salary: 200, preferred_salary: 100 })
        .preferred_salary,
      "Preferred salary must be at least the minimum salary.",
    );
    assert.equal(
      validateSearchProfile({ ...base, posting_freshness_days: 120 }).posting_freshness_days,
      "Use 1 to 90 days.",
    );
    assert.equal(
      validateSearchProfile({ ...base, max_applications_per_run: 0 }).max_applications_per_run,
      "Use 1 to 50.",
    );
    assert.equal(
      validateSearchProfile({ ...base, countries: ["x".repeat(61)] }).countries,
      "Each item must be at most 60 characters.",
    );
  });
});

describe("theme", () => {
  it("parses and resolves preferences", () => {
    assert.equal(parseTheme("dark"), "dark");
    assert.equal(parseTheme("purple"), "system");
    assert.equal(parseTheme(null), "system");
    assert.equal(resolveTheme("system", true), "dark");
    assert.equal(resolveTheme("system", false), "light");
    assert.equal(resolveTheme("light", true), "light");
  });

  it("ships a static init script that toggles the dark class", () => {
    assert.ok(THEME_INIT_SCRIPT.includes(JSON.stringify(THEME_STORAGE_KEY)));
    assert.ok(THEME_INIT_SCRIPT.includes('classList.toggle("dark"'));
    // The script must parse as JavaScript.
    assert.doesNotThrow(() => new Function(THEME_INIT_SCRIPT));
  });

  it("runs the init script against a fake document", () => {
    const classes = new Set<string>();
    const root = {
      classList: { toggle: (name: string, on: boolean) => (on ? classes.add(name) : classes.delete(name)) },
      style: { colorScheme: "" },
    };
    const run = new Function("localStorage", "window", "document", THEME_INIT_SCRIPT);
    run({ getItem: () => "dark" }, { matchMedia: () => ({ matches: false }) }, { documentElement: root });
    assert.ok(classes.has("dark"));
    assert.equal(root.style.colorScheme, "dark");
    run({ getItem: () => null }, { matchMedia: () => ({ matches: false }) }, { documentElement: root });
    assert.ok(!classes.has("dark"));
  });
});

describe("query keys", () => {
  it("nests detail keys under their list prefix for invalidation", () => {
    assert.deepEqual(queryKeys.job("1").slice(0, 1), queryKeys.jobs);
    assert.deepEqual(queryKeys.resume("1").slice(0, 1), queryKeys.resumes);
    assert.deepEqual(queryKeys.companies("target").slice(0, 2), queryKeys.companies());
    assert.deepEqual(queryKeys.searchRun("r").slice(0, 2), queryKeys.searchRuns);
  });
});

describe("onboarding gate", () => {
  it("redirects unfinished accounts everywhere except onboarding and settings", () => {
    assert.equal(needsOnboarding(false, "/dashboard"), true);
    assert.equal(needsOnboarding(false, "/assistant"), true);
    assert.equal(needsOnboarding(false, "/onboarding"), false);
    assert.equal(needsOnboarding(false, "/settings/privacy"), false);
    assert.equal(needsOnboarding(true, "/dashboard"), false);
  });
});
