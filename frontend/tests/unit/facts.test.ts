import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  countByStatus,
  emptyFormValues,
  factSummary,
  fromFormValues,
  groupFacts,
  sourceSpanLabel,
  spanContains,
  toFormValues,
} from "../../lib/facts.ts";
import type { Fact, FactStatus, FactType } from "../../lib/types.ts";

function fact(
  id: string,
  fact_type: FactType,
  payload: Record<string, unknown>,
  status: FactStatus = "unverified",
): Fact {
  return {
    id,
    fact_type,
    status,
    origin: "resume_extraction",
    payload,
    source_resume_version: "v1",
    source_span: { section: "experience", start_line: 15, end_line: 17 },
    issues: [],
    verified_at: null,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
  };
}

describe("grouping and labels", () => {
  it("groups facts by type in resume order and drops empty groups", () => {
    const groups = groupFacts([
      fact("1", "skill", { name: "Go" }),
      fact("2", "contact_name", { value: "Ada" }),
      fact("3", "skill", { name: "SQL" }),
      fact("4", "experience", { title: "Engineer" }),
    ]);
    assert.deepEqual(
      groups.map((g) => [g.type, g.label, g.facts.map((f) => f.id)]),
      [
        ["contact_name", "Name", ["2"]],
        ["skill", "Skills", ["1", "3"]],
        ["experience", "Experience", ["4"]],
      ],
    );
  });

  it("counts facts by status", () => {
    assert.deepEqual(
      countByStatus([
        fact("1", "skill", {}),
        fact("2", "skill", {}, "verified"),
        fact("3", "skill", {}, "rejected"),
      ]),
      { unverified: 1, verified: 1, rejected: 1 },
    );
  });

  it("labels source spans", () => {
    assert.equal(sourceSpanLabel({ section: "x", start_line: 15, end_line: 17 }), "Resume lines 15–17");
    assert.equal(sourceSpanLabel({ section: "x", start_line: 4, end_line: 4 }), "Resume line 4");
    assert.equal(sourceSpanLabel(null), null);
    assert.ok(spanContains({ section: "x", start_line: 15, end_line: 17 }, 16));
    assert.ok(!spanContains({ section: "x", start_line: 15, end_line: 17 }, 18));
  });

  it("summarizes each payload shape without inventing values", () => {
    assert.deepEqual(
      factSummary(
        fact("e", "experience", {
          title: "Backend Engineer",
          organization: "Acme",
          start: "2021-03",
          end: null,
          is_current: true,
          bullets: ["Built APIs"],
        }),
      ),
      { title: "Backend Engineer · Acme", subtitle: "2021-03 – Present", bullets: ["Built APIs"] },
    );
    assert.deepEqual(factSummary(fact("s", "skill", { name: "Python", category: "uncategorized" })), {
      title: "Python",
      subtitle: "",
      bullets: [],
    });
    assert.equal(
      factSummary(fact("l", "link", { kind: "github", url: "https://github.com/ada" })).subtitle,
      "GitHub",
    );
    assert.equal(factSummary(fact("ed", "education", { institution: "MIT" })).title, "MIT");
    assert.equal(
      factSummary(fact("c", "certification", { name: "CKA", issuer: "CNCF", date: "2024" })).subtitle,
      "CNCF · 2024",
    );
  });
});

describe("typed fact forms", () => {
  it("round-trips an experience payload", () => {
    const payload = {
      title: "Engineer",
      organization: "Acme",
      location: null,
      start: "2020",
      end: "2022-06",
      is_current: false,
      is_internship: true,
      bullets: ["One", "Two"],
    };
    const values = toFormValues("experience", payload);
    assert.equal(values.bullets, "One\nTwo");
    assert.equal(values.location, "");
    const result = fromFormValues("experience", values);
    assert.deepEqual(result.errors, {});
    assert.deepEqual(result.payload, payload);
  });

  it("requires a title or organization for experience and clears end when current", () => {
    const empty = fromFormValues("experience", emptyFormValues("experience"));
    assert.equal(empty.errors.title, "Enter a job title or an organization.");
    const current = fromFormValues("experience", {
      ...emptyFormValues("experience"),
      title: "Dev",
      end: "2024",
      is_current: true,
    });
    assert.equal(current.payload.end, null);
  });

  it("validates partial dates and date order", () => {
    const bad = fromFormValues("project", { ...emptyFormValues("project"), name: "X", start: "2024-13" });
    assert.equal(bad.errors.start, "Use YYYY or YYYY-MM.");
    const order = fromFormValues("project", {
      ...emptyFormValues("project"),
      name: "X",
      start: "2024-05",
      end: "2023",
    });
    assert.equal(order.errors.end, "End date is before start date.");
    const sameYear = fromFormValues("project", {
      ...emptyFormValues("project"),
      name: "X",
      start: "2024-05",
      end: "2024",
    });
    assert.equal(sameYear.errors.end, undefined);
  });

  it("validates links, emails and required fields", () => {
    assert.equal(
      fromFormValues("link", { kind: "github", url: "ftp://x" }).errors.url,
      "Use an http or https URL.",
    );
    assert.equal(
      fromFormValues("link", { kind: "myspace", url: "https://x.y" }).errors.kind,
      "Choose a type.",
    );
    assert.equal(
      fromFormValues("contact_email", { value: "nope" }).errors.value,
      "Enter a valid email address.",
    );
    assert.equal(fromFormValues("summary", { text: "  " }).errors.text, "Summary is required.");
  });

  it("splits technologies as tags and omits a blank skill category", () => {
    const project = fromFormValues("project", {
      ...emptyFormValues("project"),
      name: "P",
      technologies: "Go, SQL, go",
    });
    assert.deepEqual(project.payload.technologies, ["Go", "SQL"]);
    assert.equal(project.payload.url, null);
    const skill = fromFormValues("skill", { name: "Rust", category: "" });
    assert.deepEqual(skill.payload, { name: "Rust" });
  });

  it("requires an institution or degree for education", () => {
    assert.equal(
      fromFormValues("education", emptyFormValues("education")).errors.institution,
      "Enter an institution or a degree.",
    );
  });
});
