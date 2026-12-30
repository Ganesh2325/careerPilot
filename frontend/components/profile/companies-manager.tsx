"use client";

import { useState, type FormEvent } from "react";

import { useAddCompany, useCompanies, useDeleteCompany, useSearchProfiles } from "@/hooks/preferences";
import { isApiError } from "@/lib/api/errors";
import type { CompanyKind, CompanyPreference } from "@/lib/types";
import { maxLengthError, requiredError } from "@/lib/validation";

import { ErrorState, MutationError } from "../common/query-state";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { Field } from "../ui/field";
import { Icon } from "../ui/icons";
import { Input } from "../ui/input";
import { Select } from "../ui/select";
import { SkeletonList } from "../ui/skeleton";

function CompanyList({
  title,
  description,
  items,
  profileNames,
  onDelete,
  deletingId,
}: {
  title: string;
  description: string;
  items: CompanyPreference[];
  profileNames: Map<string, string>;
  onDelete: (id: string) => void;
  deletingId: string | null;
}) {
  return (
    <section className="grid content-start gap-2 rounded-xl border border-border p-4">
      <div>
        <h3 className="text-sm font-semibold">
          {title} <span className="font-normal text-muted-foreground">({items.length})</span>
        </h3>
        <p className="text-xs text-muted-foreground">{description}</p>
      </div>
      {items.length === 0 ? (
        <p className="text-sm text-muted-foreground">None yet.</p>
      ) : (
        <ul className="grid gap-1.5">
          {items.map((company) => (
            <li
              key={company.id}
              className="flex items-center justify-between gap-2 rounded-lg bg-muted px-3 py-2 text-sm"
            >
              <span className="min-w-0">
                <span className="font-medium">{company.name}</span>
                {company.search_profile ? (
                  <Badge className="ml-2">{profileNames.get(company.search_profile) ?? "One profile"}</Badge>
                ) : null}
                {company.reason ? (
                  <span className="block truncate text-xs text-muted-foreground">{company.reason}</span>
                ) : null}
              </span>
              <Button
                size="icon"
                variant="ghost"
                aria-label={`Remove ${company.name}`}
                loading={deletingId === company.id}
                onClick={() => onDelete(company.id)}
              >
                {deletingId === company.id ? null : <Icon name="x" />}
              </Button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function CompaniesManager() {
  const companies = useCompanies();
  const profiles = useSearchProfiles();
  const add = useAddCompany();
  const remove = useDeleteCompany();
  const [kind, setKind] = useState<CompanyKind>("target");
  const [name, setName] = useState("");
  const [reason, setReason] = useState("");
  const [profileId, setProfileId] = useState("");
  const [errors, setErrors] = useState<{ name?: string; reason?: string }>({});

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const found = {
      name: requiredError(name, "Company name") ?? maxLengthError(name, 150, "Company name"),
      reason: maxLengthError(reason, 200, "Reason"),
    };
    setErrors(found);
    if (found.name || found.reason) return;
    add.mutate(
      { kind, name: name.trim(), reason: reason.trim() || undefined, search_profile: profileId || null },
      {
        onSuccess: () => {
          setName("");
          setReason("");
        },
        onError: (error) => {
          if (isApiError(error) && error.code === "duplicate_company") setErrors({ name: error.message });
        },
      },
    );
  }

  const list = companies.data?.results ?? [];
  const profileNames = new Map((profiles.data?.results ?? []).map((p) => [p.id, p.name]));

  return (
    <div className="grid gap-4">
      <form
        noValidate
        onSubmit={onSubmit}
        className="grid gap-3 rounded-xl border border-border bg-subtle p-4 sm:grid-cols-[9rem_minmax(0,1fr)_minmax(0,1fr)_auto] sm:items-start"
      >
        <Field label="List">
          {(c) => (
            <Select
              {...c}
              value={kind}
              onChange={(e) => setKind(e.target.value === "excluded" ? "excluded" : "target")}
            >
              <option value="target">Target</option>
              <option value="excluded">Exclude</option>
            </Select>
          )}
        </Field>
        <Field label="Company name" error={errors.name} required>
          {(c) => <Input {...c} value={name} maxLength={150} onChange={(e) => setName(e.target.value)} />}
        </Field>
        <Field label="Reason" error={errors.reason} optionalLabel>
          {(c) => <Input {...c} value={reason} maxLength={200} onChange={(e) => setReason(e.target.value)} />}
        </Field>
        <div className="grid gap-1.5 sm:pt-6">
          <Button type="submit" loading={add.isPending}>
            Add
          </Button>
        </div>
        <Field
          label="Applies to"
          className="sm:col-span-4"
          hint="Leave as all search profiles unless this only matters for one."
        >
          {(c) => (
            <Select
              {...c}
              value={profileId}
              onChange={(e) => setProfileId(e.target.value)}
              className="sm:max-w-xs"
            >
              <option value="">All search profiles</option>
              {(profiles.data?.results ?? []).map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
      </form>
      <MutationError
        error={
          add.error && !(isApiError(add.error) && add.error.code === "duplicate_company") ? add.error : null
        }
        title="Could not add the company"
      />
      <MutationError error={remove.error} title="Could not remove the company" />
      {companies.isPending ? (
        <SkeletonList rows={2} label="Loading companies" />
      ) : companies.isError ? (
        <ErrorState error={companies.error} onRetry={() => companies.refetch()} />
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          <CompanyList
            title="Target companies"
            description="Searches look at these first."
            items={list.filter((c) => c.kind === "target")}
            profileNames={profileNames}
            onDelete={(id) => remove.mutate(id)}
            deletingId={remove.isPending ? (remove.variables ?? null) : null}
          />
          <CompanyList
            title="Excluded companies"
            description="Jobs from these are flagged and never prepared for applications."
            items={list.filter((c) => c.kind === "excluded")}
            profileNames={profileNames}
            onDelete={(id) => remove.mutate(id)}
            deletingId={remove.isPending ? (remove.variables ?? null) : null}
          />
        </div>
      )}
    </div>
  );
}
