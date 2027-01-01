"use client";

import { useState, type FormEvent } from "react";

import { useJobSources } from "@/hooks/jobs";
import { APPLICATION_STATUS_LABELS, type ApplicationFilters } from "@/lib/applications";
import { MIN_SCORE_OPTIONS } from "@/lib/match";
import { APPLICATION_STATUSES } from "@/lib/types";

import { Button } from "../ui/button";
import { Checkbox } from "../ui/checkbox";
import { Field, Fieldset } from "../ui/field";
import { Input } from "../ui/input";
import { Select } from "../ui/select";

/** Text filters apply on submit; the other controls apply immediately. */
export function ApplicationFilterBar({
  filters,
  onChange,
  onClear,
}: {
  filters: ApplicationFilters;
  onChange: (patch: Partial<ApplicationFilters>) => void;
  onClear: () => void;
}) {
  const sources = useJobSources();
  const [q, setQ] = useState(filters.q);
  const [location, setLocation] = useState(filters.location);

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    onChange({ q: q.trim(), location: location.trim() });
  }

  return (
    <form
      role="search"
      aria-label="Filter applications"
      onSubmit={onSubmit}
      className="grid gap-3 rounded-xl border border-border bg-card p-4"
    >
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <Field label="Company or role">
          {(c) => <Input {...c} type="search" value={q} onChange={(e) => setQ(e.target.value)} />}
        </Field>
        <Field label="Location">
          {(c) => <Input {...c} value={location} onChange={(e) => setLocation(e.target.value)} />}
        </Field>
        <Field label="Source">
          {(c) => (
            <Select {...c} value={filters.source} onChange={(e) => onChange({ source: e.target.value })}>
              <option value="">All sources</option>
              {filters.source && !sources.data?.some((s) => s.key === filters.source) ? (
                <option value={filters.source}>{filters.source}</option>
              ) : null}
              {(sources.data ?? []).map((s) => (
                <option key={s.key} value={s.key}>
                  {s.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Minimum match score">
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
        <Field label="Created after">
          {(c) => (
            <Input
              {...c}
              type="date"
              value={filters.created_after}
              onChange={(e) => onChange({ created_after: e.target.value })}
            />
          )}
        </Field>
      </div>
      <details open={filters.status.length > 0 || undefined}>
        <summary className="cursor-pointer text-sm font-medium">
          Status{filters.status.length ? ` (${filters.status.length} selected)` : ""}
        </summary>
        <Fieldset legend={<span className="sr-only">Status</span>} className="mt-2">
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
            {APPLICATION_STATUSES.map((status) => (
              <Checkbox
                key={status}
                label={APPLICATION_STATUS_LABELS[status]}
                checked={filters.status.includes(status)}
                onChange={(e) =>
                  onChange({
                    status: e.target.checked
                      ? [...filters.status, status]
                      : filters.status.filter((s) => s !== status),
                  })
                }
              />
            ))}
          </div>
        </Fieldset>
      </details>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="sm">
          Search
        </Button>
        <Button variant="ghost" size="sm" onClick={onClear}>
          Clear filters
        </Button>
      </div>
    </form>
  );
}
