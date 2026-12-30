"use client";

import Link from "next/link";
import { useState } from "react";

import { useGenerations } from "@/hooks/resumes";
import {
  GENERATION_STATUS_LABELS,
  generationListQuery,
  isGenerationStatus,
  type GenerationFilters,
} from "@/lib/generation";
import { GENERATION_STATUSES } from "@/lib/types";

import { ErrorState } from "../common/query-state";
import { Button, buttonClasses } from "../ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui/card";
import { EmptyState } from "../ui/empty-state";
import { Icon } from "../ui/icons";
import { Select } from "../ui/select";
import { SkeletonList } from "../ui/skeleton";
import { Spinner } from "../ui/spinner";
import { GenerationList } from "./generation-badges";

const ACCEPTED_OPTIONS = [
  { value: "", label: "All" },
  { value: "yes", label: "Saved as version" },
  { value: "no", label: "Not saved" },
] as const;

export function TailoredTab() {
  const [filters, setFilters] = useState<GenerationFilters>({ status: "", accepted: "", page: 1 });
  const generations = useGenerations(generationListQuery(filters));
  const filtered = Boolean(filters.status || filters.accepted);
  const updating = generations.isFetching && generations.isPlaceholderData;

  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-end justify-between gap-3">
        <div className="grid gap-1">
          <CardTitle>Tailored resumes</CardTitle>
          <CardDescription>
            Job-specific versions built from your verified profile. Open one to compare it with the original,
            check its quality, and export it.
          </CardDescription>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-2">
            <label htmlFor="generation-status-filter" className="text-sm text-muted-foreground">
              Status
            </label>
            <Select
              id="generation-status-filter"
              className="h-9 w-auto"
              value={filters.status}
              onChange={(e) => {
                const value = e.target.value;
                setFilters((f) => ({ ...f, status: isGenerationStatus(value) ? value : "", page: 1 }));
              }}
            >
              <option value="">All</option>
              {GENERATION_STATUSES.map((s) => (
                <option key={s} value={s}>
                  {GENERATION_STATUS_LABELS[s]}
                </option>
              ))}
            </Select>
          </div>
          <div className="flex items-center gap-2">
            <label htmlFor="generation-accepted-filter" className="text-sm text-muted-foreground">
              Saved
            </label>
            <Select
              id="generation-accepted-filter"
              className="h-9 w-auto"
              value={filters.accepted}
              onChange={(e) => {
                const value = e.target.value;
                setFilters((f) => ({
                  ...f,
                  accepted: value === "yes" || value === "no" ? value : "",
                  page: 1,
                }));
              }}
            >
              {ACCEPTED_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </Select>
          </div>
          {updating ? <Spinner size="sm" label="Updating the list" /> : null}
        </div>
      </CardHeader>
      <CardContent className="grid gap-3">
        {generations.isPending ? (
          <SkeletonList rows={3} label="Loading tailored resumes" />
        ) : generations.isError ? (
          <ErrorState
            error={generations.error}
            onRetry={() => generations.refetch()}
            retrying={generations.isFetching}
          />
        ) : generations.data.results.length === 0 ? (
          <EmptyState
            icon={<Icon name="resume" />}
            title={filtered ? "No tailored resumes match these filters" : "No tailored resumes yet"}
            description={
              filtered
                ? "Choose other filters."
                : "Open a job and choose “Tailor resume for this job”, or ask the assistant to prepare resumes for your top matches."
            }
            action={
              filtered ? null : (
                <>
                  <Link href="/jobs" className={buttonClasses("outline", "sm")}>
                    Discover jobs
                  </Link>
                  <Link href="/assistant" className={buttonClasses("outline", "sm")}>
                    Ask the assistant
                  </Link>
                </>
              )
            }
          />
        ) : (
          <>
            <GenerationList items={generations.data.results} label="Tailored resumes" />
            {generations.data.previous || generations.data.next ? (
              <nav
                aria-label="Tailored resume pages"
                className="flex items-center justify-between gap-3 text-sm"
              >
                <Button
                  variant="outline"
                  size="sm"
                  disabled={!generations.data.previous || generations.isFetching}
                  onClick={() => setFilters((f) => ({ ...f, page: Math.max(1, f.page - 1) }))}
                >
                  <Icon name="chevronLeft" /> Previous
                </Button>
                <span className="text-muted-foreground">
                  Page {filters.page} · {generations.data.count} total
                </span>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={!generations.data.next || generations.isFetching}
                  onClick={() => setFilters((f) => ({ ...f, page: f.page + 1 }))}
                >
                  Next <Icon name="chevronRight" />
                </Button>
              </nav>
            ) : null}
          </>
        )}
      </CardContent>
    </Card>
  );
}
