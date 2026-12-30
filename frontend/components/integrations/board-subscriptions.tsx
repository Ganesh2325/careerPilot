"use client";

import { useState, type FormEvent } from "react";

import {
  useAddBoardSubscription,
  useBoardSubscriptions,
  useDeleteBoardSubscription,
  useJobSources,
} from "@/hooks/jobs";
import { isApiError } from "@/lib/api/errors";
import { formatDate } from "@/lib/format";
import { boardTokenError, maxLengthError } from "@/lib/validation";

import { ErrorState, MutationError } from "../common/query-state";
import { Button } from "../ui/button";
import { EmptyState } from "../ui/empty-state";
import { Field } from "../ui/field";
import { Icon } from "../ui/icons";
import { Input } from "../ui/input";
import { Select } from "../ui/select";
import { SkeletonList } from "../ui/skeleton";

/** Company job boards (Greenhouse, Lever, Ashby, ...) to include in searches. No passwords are ever needed. */
export function BoardSubscriptions() {
  const sources = useJobSources();
  const subs = useBoardSubscriptions();
  const add = useAddBoardSubscription();
  const remove = useDeleteBoardSubscription();
  const boardSources = (sources.data ?? []).filter((s) => s.requires_board_token && s.available);
  const [sourceKey, setSourceKey] = useState("");
  const [token, setToken] = useState("");
  const [company, setCompany] = useState("");
  const [errors, setErrors] = useState<Record<string, string | undefined>>({});
  const selectedSource = sourceKey || boardSources[0]?.key || "";
  const addHasFieldErrors = isApiError(add.error) && Object.keys(add.error.fieldErrors).length > 0;
  const sourceNames = new Map((sources.data ?? []).map((s) => [s.key, s.name]));

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const found = {
      source_key: selectedSource ? undefined : "Choose a job board.",
      board_token: boardTokenError(token),
      company_name: maxLengthError(company, 150, "Company name"),
    };
    setErrors(found);
    if (Object.values(found).some(Boolean)) return;
    add.mutate(
      { source_key: selectedSource, board_token: token.trim(), company_name: company.trim() || undefined },
      {
        onSuccess: () => {
          setToken("");
          setCompany("");
        },
        onError: (error) => {
          if (isApiError(error)) {
            const f = error.fieldErrors;
            setErrors({
              board_token: f.board_token?.join(" "),
              company_name: f.company_name?.join(" "),
              source_key: f.source_key?.join(" "),
            });
          }
        },
      },
    );
  }

  if (sources.isPending || subs.isPending) return <SkeletonList rows={2} label="Loading company boards" />;
  if (sources.isError) return <ErrorState error={sources.error} onRetry={() => sources.refetch()} />;
  if (subs.isError) return <ErrorState error={subs.error} onRetry={() => subs.refetch()} />;

  return (
    <div className="grid gap-4">
      {boardSources.length ? (
        <form
          noValidate
          onSubmit={onSubmit}
          className="grid gap-3 rounded-xl border border-border bg-subtle p-4 sm:grid-cols-[10rem_minmax(0,1fr)_minmax(0,1fr)_auto] sm:items-start"
        >
          <Field label="Job board" error={errors.source_key}>
            {(c) => (
              <Select {...c} value={selectedSource} onChange={(e) => setSourceKey(e.target.value)}>
                {boardSources.map((s) => (
                  <option key={s.key} value={s.key}>
                    {s.name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field
            label="Board name"
            error={errors.board_token}
            required
            hint="For example “acme” in boards.greenhouse.io/acme"
          >
            {(c) => (
              <Input
                {...c}
                value={token}
                autoCapitalize="none"
                spellCheck={false}
                onChange={(e) => setToken(e.target.value)}
              />
            )}
          </Field>
          <Field label="Company" error={errors.company_name} optionalLabel>
            {(c) => <Input {...c} value={company} onChange={(e) => setCompany(e.target.value)} />}
          </Field>
          <div className="sm:pt-6">
            <Button type="submit" loading={add.isPending}>
              Add board
            </Button>
          </div>
        </form>
      ) : (
        <p className="text-sm text-muted-foreground">No company job boards are available to add right now.</p>
      )}
      <MutationError error={addHasFieldErrors ? null : add.error} title="Could not add the board" />
      <MutationError error={remove.error} title="Could not remove the board" />
      {subs.data.results.length === 0 ? (
        <EmptyState
          title="No company boards added"
          description="Add the job boards of companies you want CareerPilot to check in every search."
        />
      ) : (
        <ul className="grid gap-1.5">
          {subs.data.results.map((sub) => (
            <li
              key={sub.id}
              className="flex items-center justify-between gap-3 rounded-lg border border-border px-3 py-2 text-sm"
            >
              <span className="min-w-0">
                <span className="font-medium">{sub.company_name || sub.board_token}</span>
                <span className="text-muted-foreground">
                  {" "}
                  · {sourceNames.get(sub.source_key) ?? sub.source_key} / {sub.board_token} · added{" "}
                  {formatDate(sub.created_at)}
                </span>
              </span>
              <Button
                size="icon"
                variant="ghost"
                aria-label={`Remove ${sub.company_name || sub.board_token}`}
                loading={remove.isPending && remove.variables === sub.id}
                onClick={() => remove.mutate(sub.id)}
              >
                {remove.isPending && remove.variables === sub.id ? null : <Icon name="trash" />}
              </Button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
