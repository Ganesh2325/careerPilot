"use client";

import Link from "next/link";
import { useId, useState, type FormEvent } from "react";

import { useJobSources, useStartJobSearch } from "@/hooks/jobs";
import { useSearchProfiles } from "@/hooks/preferences";
import { isApiError } from "@/lib/api/errors";
import { FRESHNESS_OPTIONS } from "@/lib/job-filters";
import type { JobSearchInput, SearchRun } from "@/lib/types";

import { MutationError } from "../common/query-state";
import { Alert } from "../ui/alert";
import { Button } from "../ui/button";
import { Checkbox } from "../ui/checkbox";
import { Dialog } from "../ui/dialog";
import { Field, Fieldset } from "../ui/field";
import { Select } from "../ui/select";
import { Skeleton } from "../ui/skeleton";
import { TagInput } from "../ui/tag-input";

type Mode = "profile" | "custom";

export function RunSearchDialog({
  open,
  onClose,
  onStarted,
}: {
  open: boolean;
  onClose: () => void;
  onStarted: (run: SearchRun) => void;
}) {
  const formId = useId();
  const profiles = useSearchProfiles();
  const sources = useJobSources();
  const start = useStartJobSearch();
  const list = profiles.data?.results ?? [];
  const available = (sources.data ?? []).filter((s) => s.available);
  const [mode, setMode] = useState<Mode | null>(null);
  const [profileId, setProfileId] = useState("");
  const [keywords, setKeywords] = useState<string[]>([]);
  const [locations, setLocations] = useState<string[]>([]);
  const [freshness, setFreshness] = useState("");
  const [selectedSources, setSelectedSources] = useState<string[] | null>(null);
  const [error, setError] = useState<string | undefined>();

  const effectiveMode: Mode = mode ?? (list.length ? "profile" : "custom");
  const effectiveProfile = profileId || list.find((p) => p.is_default)?.id || list[0]?.id || "";
  const chosenSources = selectedSources ?? available.map((s) => s.key);

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const body: JobSearchInput = {};
    if (effectiveMode === "profile") {
      if (!effectiveProfile) return setError("Choose a search profile.");
      body.search_profile_id = effectiveProfile;
    } else {
      if (!keywords.length) return setError("Add at least one keyword.");
      body.keywords = keywords;
      if (locations.length) body.locations = locations;
    }
    if (freshness) body.freshness_days = Number(freshness);
    if (!chosenSources.length) return setError("Choose at least one source.");
    if (chosenSources.length !== available.length) body.sources = chosenSources;
    setError(undefined);
    start.mutate(body, {
      onSuccess: (run) => {
        onStarted(run);
        onClose();
      },
    });
  }

  const notVerified = isApiError(start.error) && start.error.code === "email_not_verified";

  return (
    <Dialog
      open={open}
      onClose={onClose}
      busy={start.isPending}
      size="lg"
      title="Run a job search"
      description="CareerPilot searches each selected source and adds new jobs to your list. You can keep working while it runs."
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={start.isPending}>
            Cancel
          </Button>
          <Button type="submit" form={formId} loading={start.isPending}>
            Start search
          </Button>
        </>
      }
    >
      {profiles.isPending || sources.isPending ? (
        <Skeleton className="h-48" />
      ) : (
        <form id={formId} noValidate onSubmit={onSubmit} className="grid gap-5">
          {notVerified ? (
            <Alert tone="warning" live="assertive" title="Verify your email first">
              Job searches need a verified email address.{" "}
              <Link href="/settings/account" className="font-medium text-primary hover:underline">
                Open account settings
              </Link>
            </Alert>
          ) : (
            <MutationError error={start.error} title="Could not start the search" />
          )}
          {error ? (
            <p role="alert" className="text-sm font-medium text-danger">
              {error}
            </p>
          ) : null}
          <Fieldset legend="Search using">
            <div className="flex flex-wrap gap-4">
              <label className="flex items-center gap-2 text-sm">
                <input
                  type="radio"
                  name="search-mode"
                  className="accent-primary"
                  checked={effectiveMode === "profile"}
                  disabled={!list.length}
                  onChange={() => setMode("profile")}
                />
                A search profile
              </label>
              <label className="flex items-center gap-2 text-sm">
                <input
                  type="radio"
                  name="search-mode"
                  className="accent-primary"
                  checked={effectiveMode === "custom"}
                  onChange={() => setMode("custom")}
                />
                Keywords and locations
              </label>
            </div>
            {!list.length ? (
              <p className="text-xs text-muted-foreground">
                You have no search profiles yet.{" "}
                <Link href="/profile/preferences" className="text-primary hover:underline">
                  Create one
                </Link>{" "}
                to reuse your preferences.
              </p>
            ) : null}
          </Fieldset>
          {effectiveMode === "profile" ? (
            <Field label="Search profile">
              {(c) => (
                <Select {...c} value={effectiveProfile} onChange={(e) => setProfileId(e.target.value)}>
                  {list.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                      {p.is_default ? " (default)" : ""}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          ) : (
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Keywords" required hint="Press Enter to add each one.">
                {(c) => <TagInput control={c} value={keywords} onChange={setKeywords} maxItems={20} />}
              </Field>
              <Field label="Locations" optionalLabel hint="Press Enter to add each one.">
                {(c) => <TagInput control={c} value={locations} onChange={setLocations} maxItems={20} />}
              </Field>
            </div>
          )}
          <Field label="Posted within" optionalLabel>
            {(c) => (
              <Select
                {...c}
                value={freshness}
                onChange={(e) => setFreshness(e.target.value)}
                className="sm:max-w-xs"
              >
                <option value="">
                  {effectiveMode === "profile" ? "Use the search profile setting" : "Any time"}
                </option>
                {FRESHNESS_OPTIONS.map((d) => (
                  <option key={d} value={d}>
                    Last {d} day{d === 1 ? "" : "s"}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Fieldset legend="Sources">
            {available.length === 0 ? (
              <p className="text-sm text-muted-foreground">No job sources are available right now.</p>
            ) : (
              available.map((source) => (
                <Checkbox
                  key={source.key}
                  label={source.is_mock ? `${source.name} (demo data)` : source.name}
                  checked={chosenSources.includes(source.key)}
                  onChange={(e) =>
                    setSelectedSources(
                      e.target.checked
                        ? [...chosenSources, source.key]
                        : chosenSources.filter((k) => k !== source.key),
                    )
                  }
                />
              ))
            )}
          </Fieldset>
        </form>
      )}
    </Dialog>
  );
}
