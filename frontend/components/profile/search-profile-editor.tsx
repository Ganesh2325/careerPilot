"use client";

import { useId, useState, type FormEvent, type ReactNode } from "react";

import { useSaveSearchProfile } from "@/hooks/preferences";
import { isApiError } from "@/lib/api/errors";
import { humanize } from "@/lib/format";
import {
  emptySearchProfile,
  toSearchProfileInput,
  validateSearchProfile,
  type EditorSections,
} from "@/lib/search-profile";
import {
  EMPLOYMENT_TYPES,
  EXPERIENCE_LEVELS,
  WORK_MODES,
  type SearchProfile,
  type SearchProfileInput,
} from "@/lib/types";
import { hasErrors, parseOptionalInt, type FieldErrors } from "@/lib/validation";

import { MutationError } from "../common/query-state";
import { Button } from "../ui/button";
import { Checkbox } from "../ui/checkbox";
import { Field, Fieldset } from "../ui/field";
import { Input } from "../ui/input";
import { Select } from "../ui/select";
import { TagInput } from "../ui/tag-input";
import { EXPERIENCE_LEVEL_LABELS } from "./basic-details-form";

type ListKey = {
  [K in keyof SearchProfileInput]: SearchProfileInput[K] extends string[] ? K : never;
}[keyof SearchProfileInput];

type NumberKey =
  | "min_salary"
  | "preferred_salary"
  | "posting_freshness_days"
  | "max_applications_per_run"
  | "notice_period_days";

const NUMBER_RULES: Record<NumberKey, { min: number; max: number; label: string }> = {
  min_salary: { min: 0, max: 2_147_483_647, label: "Minimum salary" },
  preferred_salary: { min: 0, max: 2_147_483_647, label: "Preferred salary" },
  posting_freshness_days: { min: 1, max: 90, label: "Posting freshness" },
  max_applications_per_run: { min: 1, max: 50, label: "Applications per run" },
  notice_period_days: { min: 0, max: 32_767, label: "Notice period" },
};

function numberText(value: number | null): string {
  return value === null ? "" : String(value);
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="grid gap-4">
      <h3 className="text-sm font-semibold text-foreground">{title}</h3>
      <div className="grid gap-4 sm:grid-cols-2">{children}</div>
    </section>
  );
}

/**
 * Create or edit a career search profile. `sections` limits the fields shown (onboarding
 * splits preferences and industries across two steps); the full input is always saved.
 */
export function SearchProfileEditor({
  profile,
  sections = "all",
  onSaved,
  onCancel,
  submitLabel,
  formId: formIdProp,
  hideActions = false,
}: {
  profile?: SearchProfile | null;
  sections?: EditorSections;
  onSaved?: (profile: SearchProfile) => void;
  onCancel?: () => void;
  submitLabel?: string;
  formId?: string;
  hideActions?: boolean;
}) {
  const autoId = useId();
  const formId = formIdProp ?? autoId;
  const save = useSaveSearchProfile();
  const [input, setInput] = useState<SearchProfileInput>(() =>
    profile ? toSearchProfileInput(profile) : emptySearchProfile(),
  );
  const [numbers, setNumbers] = useState<Record<NumberKey, string>>(() => {
    const source = profile ? toSearchProfileInput(profile) : emptySearchProfile();
    return {
      min_salary: numberText(source.min_salary),
      preferred_salary: numberText(source.preferred_salary),
      posting_freshness_days: numberText(source.posting_freshness_days),
      max_applications_per_run: numberText(source.max_applications_per_run),
      notice_period_days: numberText(source.notice_period_days),
    };
  });
  const [errors, setErrors] = useState<FieldErrors>({});
  const showPrefs = sections === "all" || sections === "preferences";
  const showIndustries = sections === "all" || sections === "industries";

  const set = <K extends keyof SearchProfileInput>(key: K, value: SearchProfileInput[K]) =>
    setInput((current) => ({ ...current, [key]: value }));

  function toggleIn<T extends string>(list: readonly T[], value: T, on: boolean): T[] {
    return on ? [...new Set([...list, value])] : list.filter((v) => v !== value);
  }

  function tags(
    key: ListKey,
    label: string,
    opts: { hint?: string; required?: boolean; wide?: boolean; max?: number; length?: number } = {},
  ) {
    return (
      <Field
        label={label}
        hint={opts.hint ?? "Press Enter or comma to add."}
        error={errors[key]}
        required={opts.required}
        className={opts.wide ? "sm:col-span-2" : undefined}
      >
        {(control) => (
          <TagInput
            control={control}
            value={input[key]}
            onChange={(next) => set(key, next)}
            maxItems={opts.max}
            maxLength={opts.length}
          />
        )}
      </Field>
    );
  }

  function numberField(key: NumberKey, hint?: string) {
    return (
      <Field label={NUMBER_RULES[key].label} hint={hint} error={errors[key]}>
        {(control) => (
          <Input
            {...control}
            inputMode="numeric"
            value={numbers[key]}
            onChange={(e) => setNumbers((n) => ({ ...n, [key]: e.target.value }))}
          />
        )}
      </Field>
    );
  }

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const numberErrors: FieldErrors = {};
    const parsed = { ...input };
    for (const key of Object.keys(NUMBER_RULES) as NumberKey[]) {
      const result = parseOptionalInt(numbers[key], NUMBER_RULES[key]);
      if (result.error) numberErrors[key] = result.error;
      if (key === "max_applications_per_run") parsed.max_applications_per_run = result.value ?? 10;
      else parsed[key] = result.value;
    }
    parsed.name = parsed.name.trim();
    parsed.salary_currency = parsed.salary_currency.trim().toUpperCase();
    const found = { ...validateSearchProfile(parsed, sections), ...numberErrors };
    setErrors(found);
    if (hasErrors(found)) return;
    save.mutate(
      { id: profile?.id, input: parsed },
      {
        onSuccess: (saved) => onSaved?.(saved),
        onError: (error) => {
          if (isApiError(error)) {
            setErrors(
              Object.fromEntries(Object.entries(error.fieldErrors).map(([k, v]) => [k, v.join(" ")])),
            );
          }
        },
      },
    );
  }

  return (
    <form id={formId} noValidate onSubmit={onSubmit} className="grid gap-6">
      <MutationError error={save.error} title="Could not save the search profile" />
      {errors._form ? <p className="text-sm font-medium text-danger">{errors._form}</p> : null}

      {showPrefs ? (
        <>
          <Section title="Basics">
            <Field
              label="Profile name"
              error={errors.name}
              required
              hint="For example: Java Backend, AI Engineer"
            >
              {(control) => (
                <Input
                  {...control}
                  value={input.name}
                  maxLength={80}
                  onChange={(e) => set("name", e.target.value)}
                />
              )}
            </Field>
            <div className="grid content-end gap-2 pb-1">
              <Checkbox
                label="Default search profile"
                checked={input.is_default}
                onChange={(e) => set("is_default", e.target.checked)}
              />
              <Checkbox
                label="Active"
                description="Inactive profiles are not used for searches."
                checked={input.is_active}
                onChange={(e) => set("is_active", e.target.checked)}
              />
            </div>
          </Section>
          <Section title="Roles and places">
            {tags("target_titles", "Target titles", { required: true, wide: true, length: 100 })}
            {tags("alternative_titles", "Alternative titles", { wide: true })}
            {tags("locations", "Locations", { required: true })}
            {tags("countries", "Countries", { max: 20, length: 60 })}
          </Section>
          <Section title="Work arrangement">
            <Fieldset required legend="Work modes" error={errors.work_modes}>
              {WORK_MODES.map((mode) => (
                <Checkbox
                  key={mode}
                  label={mode === "onsite" ? "On-site" : humanize(mode)}
                  checked={input.work_modes.includes(mode)}
                  onChange={(e) => set("work_modes", toggleIn(input.work_modes, mode, e.target.checked))}
                />
              ))}
            </Fieldset>
            <Fieldset required legend="Employment types" error={errors.employment_types}>
              {EMPLOYMENT_TYPES.map((type) => (
                <Checkbox
                  key={type}
                  label={humanize(type)}
                  checked={input.employment_types.includes(type)}
                  onChange={(e) =>
                    set("employment_types", toggleIn(input.employment_types, type, e.target.checked))
                  }
                />
              ))}
            </Fieldset>
            <Fieldset
              required
              legend="Experience levels"
              error={errors.experience_levels}
              className="sm:col-span-2"
            >
              <div className="grid gap-2 sm:grid-cols-2">
                {EXPERIENCE_LEVELS.map((level) => (
                  <Checkbox
                    key={level}
                    label={EXPERIENCE_LEVEL_LABELS[level]}
                    checked={input.experience_levels.includes(level)}
                    onChange={(e) =>
                      set("experience_levels", toggleIn(input.experience_levels, level, e.target.checked))
                    }
                  />
                ))}
              </div>
            </Fieldset>
          </Section>
          <Section title="Skills">
            {tags("required_skills", "Required skills", { required: true, max: 50, length: 80 })}
            {tags("optional_skills", "Nice-to-have skills", { max: 50, length: 80 })}
            {tags("excluded_technologies", "Technologies to avoid", { max: 50, length: 80, wide: true })}
          </Section>
          <Section title="Salary">
            <Field label="Currency" error={errors.salary_currency} hint="Three-letter code, like USD or INR.">
              {(control) => (
                <Input
                  {...control}
                  value={input.salary_currency}
                  maxLength={3}
                  onChange={(e) => set("salary_currency", e.target.value.toUpperCase())}
                />
              )}
            </Field>
            <div />
            {numberField("min_salary", "Per year, in the currency above.")}
            {numberField("preferred_salary")}
          </Section>
          <Section title="Search settings">
            {numberField("posting_freshness_days", "Only jobs posted within this many days (1 to 90).")}
            {numberField(
              "max_applications_per_run",
              "Upper limit for prepared applications per run (1 to 50).",
            )}
          </Section>
          <Section title="Eligibility (only what you enter here is used)">
            <Field
              label="Work authorization"
              error={errors.work_authorization}
              hint="For example: EU citizen, US H-1B"
            >
              {(control) => (
                <Input
                  {...control}
                  value={input.work_authorization}
                  maxLength={200}
                  onChange={(e) => set("work_authorization", e.target.value)}
                />
              )}
            </Field>
            <Field label="Requires visa sponsorship" error={errors.requires_sponsorship}>
              {(control) => (
                <Select
                  {...control}
                  value={input.requires_sponsorship === null ? "" : input.requires_sponsorship ? "yes" : "no"}
                  onChange={(e) =>
                    set("requires_sponsorship", e.target.value === "" ? null : e.target.value === "yes")
                  }
                >
                  <option value="">Prefer not to say</option>
                  <option value="yes">Yes</option>
                  <option value="no">No</option>
                </Select>
              )}
            </Field>
            {numberField("notice_period_days", "Days before you can start.")}
            <Field label="Schedule preference" error={errors.schedule_preference}>
              {(control) => (
                <Input
                  {...control}
                  value={input.schedule_preference}
                  maxLength={120}
                  onChange={(e) => set("schedule_preference", e.target.value)}
                />
              )}
            </Field>
          </Section>
        </>
      ) : null}

      {showIndustries ? (
        <Section title="Industries and company types">
          {tags("industries", "Industries", {
            required: true,
            hint: "For example: fintech, healthcare. Press Enter to add.",
          })}
          {tags("company_categories", "Company categories", {
            hint: "For example: startup, enterprise, non-profit.",
          })}
          {sections === "industries" && (errors.name || errors.target_titles) ? (
            <p className="text-sm text-danger sm:col-span-2">
              Complete the career preferences step first:{" "}
              {[errors.name, errors.target_titles].filter(Boolean).join(" ")}
            </p>
          ) : null}
        </Section>
      ) : null}

      {!hideActions ? (
        <div className="flex flex-wrap gap-2">
          <Button type="submit" loading={save.isPending}>
            {submitLabel ?? (profile ? "Save changes" : "Create search profile")}
          </Button>
          {onCancel ? (
            <Button variant="outline" onClick={onCancel} disabled={save.isPending}>
              Cancel
            </Button>
          ) : null}
        </div>
      ) : null}
    </form>
  );
}
