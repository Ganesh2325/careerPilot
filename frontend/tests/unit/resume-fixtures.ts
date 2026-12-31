// Contract-shaped tailoring fixtures (resume documents, changes, generations).
import type {
  KeywordCoverage,
  QualityReport,
  ResumeChange,
  ResumeDocument,
  ResumeGeneration,
} from "../../lib/types.ts";

export function resumeDocument(overrides: Partial<ResumeDocument> = {}): ResumeDocument {
  return {
    page_size: "A4",
    contact: {
      name: "Ada Lovelace",
      email: "ada@example.com",
      phone: "+44 20 0000 0000",
      location: "London",
      links: [{ kind: "github", url: "https://github.com/ada/" }],
    },
    summary: { text: "Backend developer.", fact_ids: ["f-sum"], source: "original" },
    sections: [
      {
        key: "experience",
        title: "Experience",
        items: [
          {
            id: "exp-1",
            fact_id: "f-exp-1",
            heading: "Backend Intern",
            subheading: "Acme",
            meta: "2024 – 2025",
            url: null,
            bullets: [
              {
                id: "b1",
                text: "Built Django APIs",
                fact_id: "f-exp-1",
                source: "original",
                original_text: null,
              },
              { id: "b2", text: "Wrote tests", fact_id: "f-exp-1", source: "original", original_text: null },
            ],
            tags: [],
          },
        ],
      },
      {
        key: "projects",
        title: "Projects",
        items: [
          {
            id: "proj-1",
            fact_id: "f-proj-1",
            heading: "Job tracker",
            subheading: null,
            meta: null,
            url: "https://example.com/tracker",
            bullets: [
              {
                id: "b3",
                text: "Used Postgres",
                fact_id: "f-proj-1",
                source: "original",
                original_text: null,
              },
            ],
            tags: ["Python", "Postgres"],
          },
        ],
      },
      {
        key: "skills",
        title: "Skills",
        items: [
          {
            id: "sk-lang",
            fact_id: null,
            heading: "Languages",
            subheading: null,
            meta: null,
            url: null,
            bullets: [],
            tags: ["Python", "SQL"],
          },
        ],
      },
    ],
    ...overrides,
  };
}

export function change(id: string, overrides: Partial<ResumeChange> = {}): ResumeChange {
  return {
    id,
    order: 1,
    type: "item_reordered",
    section: "experience",
    target_id: "exp-1",
    before: null,
    after: null,
    reason: "More relevant first",
    fact_ids: [],
    source: "deterministic",
    reverted: false,
    revertible: true,
    ...overrides,
  };
}

export function coverage(overrides: Partial<KeywordCoverage> = {}): KeywordCoverage {
  return {
    keywords: [
      {
        keyword: "kafka",
        importance: "preferred",
        in_profile: false,
        in_original: false,
        in_tailored: false,
      },
      { keyword: "Python", importance: "required", in_profile: true, in_original: true, in_tailored: true },
      { keyword: "Django", importance: "required", in_profile: true, in_original: false, in_tailored: true },
      { keyword: "AWS", importance: "required", in_profile: false, in_original: false, in_tailored: false },
    ],
    required_coverage: { original: 1 / 3, tailored: 2 / 3 },
    preferred_coverage: { original: 0, tailored: 0 },
    gaps: ["kafka", "AWS", " aws ", ""],
    stuffing: { max_repeats: 2, passed: true },
    ...overrides,
  };
}

export function quality(overrides: Partial<QualityReport> = {}): QualityReport {
  return {
    passed: true,
    gates: [
      { key: "grammar", label: "Grammar", passed: true, severity: "warn", findings: [] },
      {
        key: "page_count",
        label: "Page count",
        passed: false,
        severity: "warn",
        findings: ["3 pages, limit 2"],
      },
      { key: "factual_accuracy", label: "Factual accuracy", passed: true, severity: "block", findings: [] },
    ],
    ...overrides,
  };
}

export function generation(overrides: Partial<ResumeGeneration> = {}): ResumeGeneration {
  return {
    id: "g1",
    status: "completed",
    job: { id: "j1", title: "Backend Engineer", company_name: "Acme" },
    profile_version: 3,
    options: { page_limit: 2, page_size: "A4" },
    decision: "tailored",
    decision_reason: "Several items match the job.",
    document: resumeDocument(),
    original_document: resumeDocument(),
    changes: [change("c1")],
    keyword_coverage: coverage(),
    quality: quality(),
    layout: { page_count: 1, page_limit: 2, font_size_pt: 10.5, margin_in: 0.6, fits: true },
    original_layout: { page_count: 2, page_limit: 2, font_size_pt: 10.5, margin_in: 0.6, fits: true },
    provider: { name: "gemini", model: "gemini-2.5-flash", is_mock: false },
    rephrasing_source: "llm",
    accepted_at: null,
    saved_version_id: null,
    workflow_id: null,
    error: null,
    created_at: "2026-03-10T12:00:00Z",
    completed_at: "2026-03-10T12:00:05Z",
    ...overrides,
  };
}
