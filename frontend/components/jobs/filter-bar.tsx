"use client";

import { useState, type FormEvent } from "react";

import { useJobSources } from "@/hooks/jobs";
import { WORK_MODE_LABELS } from "@/lib/format";
import {
  activeFilterCount,
  EMPTY_FILTERS,
  FILTER_WORK_MODES,
  FRESHNESS_OPTIONS,
  JOB_ORDERINGS,
  ORDERING_LABELS,
  type JobFilters,
} from "@/lib/job-filters";
import { MIN_SCORE_OPTIONS } from "@/lib/match";
import { JOB_STATUSES, JOB_USER_STATES, type JobStatus, type JobUserState } from "@/lib/types";

import { Button } from "../ui/button";
import { Checkbox } from "../ui/checkbox";
import { Field, Fieldset } from "../ui/field";
import { Icon } from "../ui/icons";
import { Input } from "../ui/input";
import { Select } from "../ui/select";

const USER_STATE_LABELS: Record<JobUserState, string> = {
  discovered: "New to me",
  saved: "Saved",
  rejected: "Rejected",
};
const STATUS_LABELS: Record<JobStatus, string> = {
  active: "Active",
  stale: "Possibly stale",
  closed: "Closed",
  unknown: "Unknown",
};

function pick<T extends string>(value: string, allowed: readonly T[]): T | null {
  return (allowed as readonly string[]).includes(value) ? (value as T) : null;
}

/**
 * Text filters apply on submit (Enter or "Search") so typing does not fire a request per key;
 * selects and checkboxes apply immediately. Every change is written to the URL by the parent.
 */
export function FilterBar({
  filters,
  onChange,
}: {
  filters: JobFilters;
  onChange: (patch: Partial<JobFilters>) => void;
}) {
  const sources = useJobSources();
  const [q, setQ] = useState(filters.q);
  const [location, setLocation] = useState(filters.location);
  const [company, setCompany] = useState(filters.company);
  const [showMore, setShowMore] = useState(false);
  const active = activeFilterCount(filters);

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    onChange({ q: q.trim(), location: location.trim(), company: company.trim() });
  }

  function clear() {
    setQ("");
    setLocation("");
    setCompany("");
    onChange({ ...EMPTY_FILTERS, ordering: filters.ordering });
  }

  return (
    <form
      role="search"
      aria-label="Filter jobs"
      noValidate
      onSubmit={onSubmit}
      className="grid gap-4 rounded-xl border border-border bg-card p-4"
    >
      <div className="grid gap-3 md:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)_auto] md:items-end">
        <Field label="Keywords">
          {(c) => (
            <Input
              {...c}
              type="search"
              placeholder="Title, skill, or keyword"
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
          )}
        </Field>
        <Field label="Location">
          {(c) => (
            <Input
              {...c}
              placeholder="City or country"
              value={location}
              onChange={(e) => setLocation(e.target.value)}
            />
          )}
        </Field>
        <Field label="Company">
          {(c) => <Input {...c} value={company} onChange={(e) => setCompany(e.target.value)} />}
        </Field>
        <Button type="submit">
          <Icon name="search" /> Search
        </Button>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <Button
          variant="ghost"
          size="sm"
          aria-expanded={showMore}
          aria-controls="more-job-filters"
          onClick={() => setShowMore((v) => !v)}
        >
          <Icon name="chevronDown" className={showMore ? "rotate-180" : undefined} /> More filters
          {active ? (
            <span className="rounded-full bg-accent px-1.5 text-xs text-accent-foreground">
              {active} active
            </span>
          ) : null}
        </Button>
        <div className="ml-auto flex items-center gap-2">
          <label htmlFor="job-ordering" className="text-sm text-muted-foreground">
            Sort by
          </label>
          <Select
            id="job-ordering"
            className="h-9 w-auto"
            value={filters.ordering}
            onChange={(e) => {
              const ordering = pick(e.target.value, JOB_ORDERINGS);
              if (ordering) onChange({ ordering });
            }}
          >
            {JOB_ORDERINGS.map((o) => (
              <option key={o} value={o}>
                {ORDERING_LABELS[o]}
              </option>
            ))}
          </Select>
        </div>
        {active ? (
          <Button variant="link" size="sm" onClick={clear}>
            Clear filters
          </Button>
        ) : null}
      </div>

      <div
        id="more-job-filters"
        hidden={!showMore}
        className="grid gap-4 border-t border-border pt-4 sm:grid-cols-2 lg:grid-cols-4"
      >
        <Fieldset legend="Work mode">
          {FILTER_WORK_MODES.map((mode) => (
            <Checkbox
              key={mode}
              label={mode === "unknown" ? "Not stated" : WORK_MODE_LABELS[mode]}
              checked={filters.work_mode.includes(mode)}
              onChange={(e) =>
                onChange({
                  work_mode: e.target.checked
                    ? [...filters.work_mode, mode]
                    : filters.work_mode.filter((m) => m !== mode),
                })
              }
            />
          ))}
        </Fieldset>
        <div className="grid content-start gap-3">
          <Field label="Posted within">
            {(c) => (
              <Select
                {...c}
                value={filters.freshness_days ? String(filters.freshness_days) : ""}
                onChange={(e) => onChange({ freshness_days: e.target.value ? Number(e.target.value) : null })}
              >
                <option value="">Any time</option>
                {FRESHNESS_OPTIONS.map((d) => (
                  <option key={d} value={d}>
                    {d === 1 ? "Last 24 hours" : `Last ${d} days`}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Source">
            {(c) => (
              <Select {...c} value={filters.source} onChange={(e) => onChange({ source: e.target.value })}>
                <option value="">All sources</option>
                {(sources.data ?? []).map((s) => (
                  <option key={s.key} value={s.key}>
                    {s.name}
                    {s.is_mock ? " (demo data)" : ""}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        </div>
        <div className="grid content-start gap-3">
          <Field label="Your status">
            {(c) => (
              <Select
                {...c}
                value={filters.user_state ?? ""}
                onChange={(e) => onChange({ user_state: pick(e.target.value, JOB_USER_STATES) })}
              >
                <option value="">Any</option>
                {JOB_USER_STATES.map((s) => (
                  <option key={s} value={s}>
                    {USER_STATE_LABELS[s]}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Posting status">
            {(c) => (
              <Select
                {...c}
                value={filters.status ?? ""}
                onChange={(e) => onChange({ status: pick(e.target.value, JOB_STATUSES) })}
              >
                <option value="">Any</option>
                {JOB_STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {STATUS_LABELS[s]}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        </div>
        <div className="grid content-start gap-3">
          <Field label="Match score" hint="Only jobs the assistant has evaluated have a score.">
            {(c) => (
              <Select
                {...c}
                value={filters.min_score === null ? "" : String(filters.min_score)}
                onChange={(e) => onChange({ min_score: e.target.value ? Number(e.target.value) : null })}
              >
                <option value="">Any score</option>
                {MIN_SCORE_OPTIONS.map((score) => (
                  <option key={score} value={score}>
                    {score} or higher
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Checkbox
            label="Include rejected jobs"
            checked={filters.include_rejected}
            onChange={(e) => onChange({ include_rejected: e.target.checked })}
          />
        </div>
      </div>
    </form>
  );
}
