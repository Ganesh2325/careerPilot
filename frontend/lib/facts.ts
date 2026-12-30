// Fact labels, grouping, display summaries, and typed form <-> payload conversion.
// Payload rules mirror backend/apps/profiles/payloads.py.
import { FACT_TYPES, type Fact, type FactStatus, type FactType, type SourceSpan } from "./types.ts";
import {
  emailError,
  endBeforeStart,
  httpUrlError,
  maxLengthError,
  partialDateError,
  splitList,
  type FieldErrors,
} from "./validation.ts";

export const FACT_TYPE_LABELS: Record<FactType, { singular: string; plural: string }> = {
  contact_name: { singular: "Name", plural: "Name" },
  contact_email: { singular: "Email", plural: "Email" },
  contact_phone: { singular: "Phone", plural: "Phone" },
  link: { singular: "Link", plural: "Links" },
  summary: { singular: "Summary", plural: "Summary" },
  skill: { singular: "Skill", plural: "Skills" },
  experience: { singular: "Experience", plural: "Experience" },
  project: { singular: "Project", plural: "Projects" },
  education: { singular: "Education", plural: "Education" },
  certification: { singular: "Certification", plural: "Certifications" },
  achievement: { singular: "Achievement", plural: "Achievements" },
};

export const FACT_STATUS_LABELS: Record<FactStatus, string> = {
  unverified: "Needs review",
  verified: "Verified",
  rejected: "Rejected",
};

export function isFactType(value: string): value is FactType {
  return (FACT_TYPES as readonly string[]).includes(value);
}

export interface FactGroup {
  type: FactType;
  label: string;
  facts: Fact[];
}

/** Group facts by type in a stable, resume-like order; empty groups are omitted. */
export function groupFacts(facts: readonly Fact[]): FactGroup[] {
  const byType = new Map<FactType, Fact[]>();
  for (const fact of facts) {
    const list = byType.get(fact.fact_type) ?? [];
    list.push(fact);
    byType.set(fact.fact_type, list);
  }
  return FACT_TYPES.filter((type) => byType.has(type)).map((type) => ({
    type,
    label: FACT_TYPE_LABELS[type].plural,
    facts: byType.get(type) ?? [],
  }));
}

export function countByStatus(facts: readonly Fact[]): Record<FactStatus, number> {
  const counts: Record<FactStatus, number> = { unverified: 0, verified: 0, rejected: 0 };
  for (const fact of facts) counts[fact.status] += 1;
  return counts;
}

/** "Resume line 15" or "Resume lines 15–17". */
export function sourceSpanLabel(span: SourceSpan | null | undefined): string | null {
  if (!span || !Number.isInteger(span.start_line) || !Number.isInteger(span.end_line)) return null;
  const start = Math.min(span.start_line, span.end_line);
  const end = Math.max(span.start_line, span.end_line);
  return start === end ? `Resume line ${start}` : `Resume lines ${start}–${end}`;
}

/** True when 1-based `line` falls inside the span. */
export function spanContains(span: SourceSpan | null | undefined, line: number): boolean {
  if (!span) return false;
  return line >= Math.min(span.start_line, span.end_line) && line <= Math.max(span.start_line, span.end_line);
}

function str(payload: Record<string, unknown>, key: string): string {
  const value = payload[key];
  return typeof value === "string" ? value : typeof value === "number" ? String(value) : "";
}

function list(payload: Record<string, unknown>, key: string): string[] {
  const value = payload[key];
  return Array.isArray(value) ? value.filter((v): v is string => typeof v === "string") : [];
}

function bool(payload: Record<string, unknown>, key: string): boolean {
  return payload[key] === true;
}

export function dateRangeLabel(start: string, end: string, isCurrent = false): string {
  if (!start && !end && !isCurrent) return "";
  const to = isCurrent ? "Present" : end || "?";
  return `${start || "?"} – ${to}`;
}

export interface FactSummary {
  title: string;
  subtitle: string;
  bullets: string[];
}

/** A short, plain-text description of a fact for lists. Never invents missing values. */
export function factSummary(fact: Pick<Fact, "fact_type" | "payload">): FactSummary {
  const p = fact.payload;
  switch (fact.fact_type) {
    case "contact_name":
    case "contact_email":
    case "contact_phone":
      return { title: str(p, "value"), subtitle: "", bullets: [] };
    case "link":
      return { title: str(p, "url"), subtitle: LINK_KIND_LABELS[str(p, "kind")] ?? "Link", bullets: [] };
    case "summary":
    case "achievement":
      return { title: str(p, "text"), subtitle: "", bullets: [] };
    case "skill": {
      const category = str(p, "category");
      return {
        title: str(p, "name"),
        subtitle: category && category !== "uncategorized" ? category : "",
        bullets: [],
      };
    }
    case "experience": {
      const title = str(p, "title");
      const org = str(p, "organization");
      const parts = [
        dateRangeLabel(str(p, "start"), str(p, "end"), bool(p, "is_current")),
        str(p, "location"),
        bool(p, "is_internship") ? "Internship" : "",
      ].filter(Boolean);
      return {
        title: title && org ? `${title} · ${org}` : title || org,
        subtitle: parts.join(" · "),
        bullets: list(p, "bullets"),
      };
    }
    case "project": {
      const parts = [
        dateRangeLabel(str(p, "start"), str(p, "end")),
        list(p, "technologies").join(", "),
      ].filter(Boolean);
      return { title: str(p, "name"), subtitle: parts.join(" · "), bullets: list(p, "bullets") };
    }
    case "education": {
      const degree = str(p, "degree");
      const institution = str(p, "institution");
      const parts = [dateRangeLabel(str(p, "start"), str(p, "end")), str(p, "grade")].filter(Boolean);
      return {
        title: degree && institution ? `${degree} · ${institution}` : degree || institution,
        subtitle: parts.join(" · "),
        bullets: list(p, "details"),
      };
    }
    case "certification": {
      const parts = [str(p, "issuer"), str(p, "date")].filter(Boolean);
      return { title: str(p, "name"), subtitle: parts.join(" · "), bullets: [] };
    }
  }
}

// ----------------------------------------------------------------------------- typed forms

export const LINK_KIND_LABELS: Record<string, string> = {
  linkedin: "LinkedIn",
  github: "GitHub",
  portfolio: "Portfolio",
  other: "Other link",
};

export type FactFieldKind =
  "text" | "email" | "url" | "textarea" | "partial_date" | "checkbox" | "select" | "lines" | "tags";

export interface FactFieldDef {
  name: string;
  label: string;
  kind: FactFieldKind;
  required?: boolean;
  maxLength?: number;
  hint?: string;
  options?: ReadonlyArray<{ value: string; label: string }>;
  /** Blank input is sent as null (backend fields declared allow_null). */
  nullable?: boolean;
}

const DATE_HINT = "YYYY or YYYY-MM";

export const FACT_FIELDS: Record<FactType, readonly FactFieldDef[]> = {
  contact_name: [{ name: "value", label: "Full name", kind: "text", required: true, maxLength: 200 }],
  contact_email: [{ name: "value", label: "Email", kind: "email", required: true, maxLength: 254 }],
  contact_phone: [{ name: "value", label: "Phone", kind: "text", required: true, maxLength: 200 }],
  link: [
    {
      name: "kind",
      label: "Type",
      kind: "select",
      required: true,
      options: Object.entries(LINK_KIND_LABELS).map(([value, label]) => ({ value, label })),
    },
    { name: "url", label: "URL", kind: "url", required: true, maxLength: 500 },
  ],
  summary: [{ name: "text", label: "Summary", kind: "textarea", required: true, maxLength: 2000 }],
  achievement: [{ name: "text", label: "Achievement", kind: "textarea", required: true, maxLength: 2000 }],
  skill: [
    { name: "name", label: "Skill", kind: "text", required: true, maxLength: 80 },
    {
      name: "category",
      label: "Category",
      kind: "text",
      maxLength: 40,
      hint: "For example: language, framework, tool",
    },
  ],
  experience: [
    { name: "title", label: "Job title", kind: "text", maxLength: 150, nullable: true },
    { name: "organization", label: "Organization", kind: "text", maxLength: 150, nullable: true },
    { name: "location", label: "Location", kind: "text", maxLength: 120, nullable: true },
    { name: "start", label: "Start", kind: "partial_date", hint: DATE_HINT, nullable: true },
    { name: "end", label: "End", kind: "partial_date", hint: DATE_HINT, nullable: true },
    { name: "is_current", label: "I currently work here", kind: "checkbox" },
    { name: "is_internship", label: "This was an internship", kind: "checkbox" },
    { name: "bullets", label: "Highlights", kind: "lines", hint: "One per line", maxLength: 600 },
  ],
  project: [
    { name: "name", label: "Project name", kind: "text", required: true, maxLength: 150 },
    { name: "technologies", label: "Technologies", kind: "tags", hint: "Comma-separated", maxLength: 80 },
    { name: "url", label: "URL", kind: "url", maxLength: 500, nullable: true },
    { name: "start", label: "Start", kind: "partial_date", hint: DATE_HINT, nullable: true },
    { name: "end", label: "End", kind: "partial_date", hint: DATE_HINT, nullable: true },
    { name: "bullets", label: "Highlights", kind: "lines", hint: "One per line", maxLength: 600 },
  ],
  education: [
    { name: "institution", label: "Institution", kind: "text", maxLength: 200, nullable: true },
    { name: "degree", label: "Degree", kind: "text", maxLength: 200, nullable: true },
    { name: "start", label: "Start", kind: "partial_date", hint: DATE_HINT, nullable: true },
    { name: "end", label: "End", kind: "partial_date", hint: DATE_HINT, nullable: true },
    { name: "grade", label: "Grade", kind: "text", maxLength: 60, nullable: true },
    { name: "details", label: "Details", kind: "lines", hint: "One per line", maxLength: 300 },
  ],
  certification: [
    { name: "name", label: "Certification", kind: "text", required: true, maxLength: 200 },
    { name: "issuer", label: "Issuer", kind: "text", maxLength: 150, nullable: true },
    { name: "date", label: "Date", kind: "partial_date", hint: DATE_HINT, nullable: true },
  ],
};

export type FactFormValues = Record<string, string | boolean>;

export function emptyFormValues(type: FactType): FactFormValues {
  const values: FactFormValues = {};
  for (const field of FACT_FIELDS[type]) {
    values[field.name] =
      field.kind === "checkbox" ? false : field.kind === "select" ? (field.options?.[0]?.value ?? "") : "";
  }
  return values;
}

export function toFormValues(type: FactType, payload: Record<string, unknown>): FactFormValues {
  const values = emptyFormValues(type);
  for (const field of FACT_FIELDS[type]) {
    if (field.kind === "checkbox") values[field.name] = bool(payload, field.name);
    else if (field.kind === "lines") values[field.name] = list(payload, field.name).join("\n");
    else if (field.kind === "tags") values[field.name] = list(payload, field.name).join(", ");
    else {
      const value = str(payload, field.name);
      if (value || field.kind !== "select") values[field.name] = value;
    }
  }
  return values;
}

export interface FactFormResult {
  payload: Record<string, unknown>;
  errors: FieldErrors;
}

function linesOf(raw: string): string[] {
  return raw
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}

/** Validate form input and build the payload the backend expects. */
export function fromFormValues(type: FactType, values: FactFormValues): FactFormResult {
  const payload: Record<string, unknown> = {};
  const errors: FieldErrors = {};
  for (const field of FACT_FIELDS[type]) {
    const raw = values[field.name];
    if (field.kind === "checkbox") {
      payload[field.name] = raw === true;
      continue;
    }
    const text = typeof raw === "string" ? raw.trim() : "";
    if (field.kind === "lines" || field.kind === "tags") {
      const items = field.kind === "lines" ? linesOf(text) : splitList(text);
      const max = field.maxLength;
      const tooLong = max ? items.find((item) => item.length > max) : undefined;
      if (tooLong) errors[field.name] = `Each item must be at most ${max} characters.`;
      payload[field.name] = items;
      continue;
    }
    if (field.required && !text) {
      errors[field.name] = `${field.label} is required.`;
      continue;
    }
    let error = field.maxLength ? maxLengthError(text, field.maxLength, field.label) : undefined;
    if (!error && text && field.kind === "email") error = emailError(text);
    if (!error && text && field.kind === "url") error = httpUrlError(text);
    if (!error && field.kind === "partial_date") error = partialDateError(text);
    if (!error && field.kind === "select" && field.options && !field.options.some((o) => o.value === text)) {
      error = `Choose a ${field.label.toLowerCase()}.`;
    }
    if (error) errors[field.name] = error;
    if (text) payload[field.name] = text;
    else if (field.nullable) payload[field.name] = null;
  }

  if (type === "experience") {
    if (!payload.title && !payload.organization) errors.title = "Enter a job title or an organization.";
    if (payload.is_current === true) payload.end = null;
  }
  if (type === "education" && !payload.institution && !payload.degree) {
    errors.institution = "Enter an institution or a degree.";
  }
  if (type === "experience" || type === "project" || type === "education") {
    const start = typeof payload.start === "string" ? payload.start : "";
    const end = typeof payload.end === "string" ? payload.end : "";
    if (!errors.start && !errors.end && endBeforeStart(start, end))
      errors.end = "End date is before start date.";
  }
  return { payload, errors };
}
