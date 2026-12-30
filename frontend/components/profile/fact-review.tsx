"use client";

import { useId, useMemo, useState } from "react";

import { useDeleteFact, useFacts, useReviewFacts } from "@/hooks/profile";
import { flattenMessages } from "@/lib/api/errors";
import { cn } from "@/lib/cn";
import { countByStatus, FACT_STATUS_LABELS, factSummary, groupFacts, sourceSpanLabel } from "@/lib/facts";
import { humanize } from "@/lib/format";
import type { Fact, FactReviewResult, FactStatus } from "@/lib/types";

import { ErrorState, MutationError } from "../common/query-state";
import { Alert } from "../ui/alert";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { Dialog } from "../ui/dialog";
import { EmptyState } from "../ui/empty-state";
import { Icon } from "../ui/icons";
import { SkeletonList } from "../ui/skeleton";
import { TabPanel, Tabs } from "../ui/tabs";
import { FactEditDialog } from "./fact-edit-dialog";

type Filter = "all" | FactStatus;

const STATUS_TONE = { unverified: "warning", verified: "success", rejected: "neutral" } as const;
const SEVERITY_TONE: Record<string, "warning" | "danger" | "info"> = {
  error: "danger",
  warning: "warning",
  info: "info",
};

function FactItem({
  fact,
  selected,
  onToggle,
  needsEdit,
  busy,
  onVerify,
  onReject,
  onEdit,
  onDelete,
}: {
  fact: Fact;
  selected: boolean;
  onToggle: (checked: boolean) => void;
  needsEdit: unknown;
  busy: boolean;
  onVerify: () => void;
  onReject: () => void;
  onEdit: () => void;
  onDelete: () => void;
}) {
  const checkboxId = useId();
  const summary = factSummary(fact);
  const span = sourceSpanLabel(fact.source_span);
  const editMessages = needsEdit ? flattenMessages(needsEdit) : [];
  const title = summary.title || "Untitled item";

  return (
    <li
      className={cn(
        "grid gap-3 rounded-xl border bg-card p-4 sm:grid-cols-[auto_minmax(0,1fr)_auto]",
        selected ? "border-primary" : "border-border",
        fact.status === "rejected" && "opacity-80",
      )}
    >
      <input
        id={checkboxId}
        type="checkbox"
        checked={selected}
        onChange={(e) => onToggle(e.target.checked)}
        className="mt-1 h-4 w-4 accent-primary"
        aria-label={`Select ${title}`}
      />
      <div className="grid min-w-0 gap-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <p
            className={cn(
              "font-medium break-words",
              fact.status === "rejected" && "line-through decoration-muted-foreground/60",
            )}
          >
            {title}
          </p>
          <Badge tone={STATUS_TONE[fact.status]}>{FACT_STATUS_LABELS[fact.status]}</Badge>
          {fact.origin === "user_entry" ? <Badge>Added by you</Badge> : null}
        </div>
        {summary.subtitle ? <p className="text-sm text-muted-foreground">{summary.subtitle}</p> : null}
        {summary.bullets.length ? (
          <ul className="list-disc space-y-0.5 pl-5 text-sm text-foreground/90">
            {summary.bullets.slice(0, 6).map((bullet, i) => (
              <li key={i}>{bullet}</li>
            ))}
            {summary.bullets.length > 6 ? (
              <li className="list-none text-muted-foreground">+{summary.bullets.length - 6} more</li>
            ) : null}
          </ul>
        ) : null}
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          {span ? (
            <span className="inline-flex items-center gap-1">
              <Icon name="resume" className="h-3.5 w-3.5" />
              {span}
              {fact.source_span?.section ? ` · ${humanize(fact.source_span.section)}` : ""}
            </span>
          ) : null}
        </div>
        {fact.issues.length ? (
          <ul className="grid gap-1">
            {fact.issues.map((issue) => (
              <li key={`${issue.code}-${issue.message}`} className="flex items-start gap-2 text-sm">
                <Badge tone={SEVERITY_TONE[issue.severity] ?? "warning"}>{humanize(issue.severity)}</Badge>
                <span>{issue.message}</span>
              </li>
            ))}
          </ul>
        ) : null}
        {editMessages.length ? (
          <Alert tone="danger" title="Needs an edit before it can be verified">
            <ul className="list-disc pl-5">
              {editMessages.map((m) => (
                <li key={m}>{m}</li>
              ))}
            </ul>
          </Alert>
        ) : null}
      </div>
      <div className="flex flex-wrap items-start gap-1.5 sm:flex-col sm:items-stretch">
        {fact.status !== "verified" ? (
          <Button size="sm" onClick={onVerify} disabled={busy}>
            Verify
          </Button>
        ) : null}
        {fact.status !== "rejected" ? (
          <Button size="sm" variant="outline" onClick={onReject} disabled={busy}>
            Reject
          </Button>
        ) : null}
        <Button size="sm" variant="ghost" onClick={onEdit}>
          Edit
        </Button>
        <Button size="sm" variant="ghost" onClick={onDelete} aria-label={`Delete ${title}`}>
          <Icon name="trash" />
        </Button>
      </div>
    </li>
  );
}

/** Review extracted profile items. Used on /profile/review and in onboarding step 4. */
export function FactReview() {
  const idBase = useId();
  const facts = useFacts();
  const review = useReviewFacts();
  const remove = useDeleteFact();
  const [filter, setFilter] = useState<Filter>("unverified");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [needsEdit, setNeedsEdit] = useState<FactReviewResult["needs_edit"]>({});
  const [lastResult, setLastResult] = useState<FactReviewResult | null>(null);
  const [editing, setEditing] = useState<Fact | null>(null);
  const [adding, setAdding] = useState(false);
  const [deleting, setDeleting] = useState<Fact | null>(null);

  const all = useMemo(() => facts.data ?? [], [facts.data]);
  const counts = useMemo(() => countByStatus(all), [all]);
  const visible = useMemo(
    () => (filter === "all" ? all : all.filter((f) => f.status === filter)),
    [all, filter],
  );
  const groups = useMemo(() => groupFacts(visible), [visible]);
  const unverifiedIds = useMemo(() => all.filter((f) => f.status === "unverified").map((f) => f.id), [all]);
  const allUnverifiedSelected = unverifiedIds.length > 0 && unverifiedIds.every((id) => selected.has(id));

  function toggle(id: string, checked: boolean) {
    setSelected((current) => {
      const next = new Set(current);
      if (checked) next.add(id);
      else next.delete(id);
      return next;
    });
  }

  function submitReview(body: { verify?: string[]; reject?: string[] }) {
    review.mutate(body, {
      onSuccess: (result) => {
        setLastResult(result);
        setNeedsEdit((current) => {
          const next = { ...current };
          for (const id of [...(body.verify ?? []), ...(body.reject ?? [])]) delete next[id];
          return { ...next, ...result.needs_edit };
        });
        // Keep only the items that still need an edit selected.
        setSelected(new Set(Object.keys(result.needs_edit)));
      },
    });
  }

  const tabs = [
    { value: "unverified" as const, label: "Needs review", count: counts.unverified },
    { value: "verified" as const, label: "Verified", count: counts.verified },
    { value: "rejected" as const, label: "Rejected", count: counts.rejected },
    { value: "all" as const, label: "All", count: all.length },
  ];

  if (facts.isPending) return <SkeletonList rows={5} label="Loading profile items" />;
  if (facts.isError) return <ErrorState error={facts.error} onRetry={() => facts.refetch()} />;

  const selectedIds = [...selected];
  const needsEditCount = Object.keys(lastResult?.needs_edit ?? {}).length;

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Tabs
          idBase={idBase}
          label="Filter by status"
          items={tabs}
          value={filter}
          onChange={setFilter}
          className="flex-1"
        />
        <Button variant="outline" size="sm" onClick={() => setAdding(true)}>
          <Icon name="plus" /> Add item
        </Button>
      </div>

      <div
        className="sticky top-16 z-10 flex flex-wrap items-center gap-3 rounded-xl border border-border bg-background/95 px-4 py-2.5 backdrop-blur"
        aria-label="Bulk actions"
        role="toolbar"
      >
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            className="h-4 w-4 accent-primary"
            checked={allUnverifiedSelected}
            disabled={unverifiedIds.length === 0}
            onChange={(e) =>
              setSelected(e.target.checked ? new Set([...selected, ...unverifiedIds]) : new Set())
            }
          />
          Select all needing review ({unverifiedIds.length})
        </label>
        <span className="text-sm text-muted-foreground" aria-live="polite">
          {selected.size} selected
        </span>
        <div className="ml-auto flex flex-wrap gap-2">
          <Button
            size="sm"
            disabled={!selected.size}
            loading={review.isPending}
            onClick={() => submitReview({ verify: selectedIds })}
          >
            Verify selected
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={!selected.size || review.isPending}
            onClick={() => submitReview({ reject: selectedIds })}
          >
            Reject selected
          </Button>
          {selected.size ? (
            <Button size="sm" variant="ghost" onClick={() => setSelected(new Set())}>
              Clear
            </Button>
          ) : null}
        </div>
      </div>

      <MutationError error={review.error} title="Could not save your review" />
      {lastResult && !review.isPending ? (
        <Alert tone={needsEditCount ? "warning" : "success"} live="polite">
          {lastResult.verified} verified, {lastResult.rejected} rejected.
          {needsEditCount
            ? ` ${needsEditCount} item${needsEditCount === 1 ? "" : "s"} need an edit before they can be verified.`
            : ""}
        </Alert>
      ) : null}

      <TabPanel idBase={idBase} value={filter} className="grid gap-6">
        {groups.length === 0 ? (
          <EmptyState
            icon={<Icon name="check" />}
            title={
              filter === "unverified"
                ? "Nothing left to review"
                : all.length
                  ? "No items here"
                  : "No profile items yet"
            }
            description={
              all.length
                ? "Switch tabs to see the rest of your profile."
                : "Upload a resume in Resume Studio, or add items yourself."
            }
          />
        ) : (
          groups.map((group) => (
            <section key={group.type} aria-labelledby={`${idBase}-${group.type}`} className="grid gap-2">
              <h3 id={`${idBase}-${group.type}`} className="text-sm font-semibold">
                {group.label}{" "}
                <span className="font-normal text-muted-foreground">({group.facts.length})</span>
              </h3>
              <ul className="grid gap-2">
                {group.facts.map((fact) => (
                  <FactItem
                    key={fact.id}
                    fact={fact}
                    selected={selected.has(fact.id)}
                    onToggle={(checked) => toggle(fact.id, checked)}
                    needsEdit={needsEdit[fact.id]}
                    busy={review.isPending}
                    onVerify={() => submitReview({ verify: [fact.id] })}
                    onReject={() => submitReview({ reject: [fact.id] })}
                    onEdit={() => setEditing(fact)}
                    onDelete={() => setDeleting(fact)}
                  />
                ))}
              </ul>
            </section>
          ))
        )}
      </TabPanel>

      {editing ? (
        <FactEditDialog
          key={editing.id}
          open
          fact={editing}
          onSaved={() =>
            setNeedsEdit((current) => {
              const next = { ...current };
              delete next[editing.id];
              return next;
            })
          }
          onClose={() => setEditing(null)}
        />
      ) : null}
      {adding ? <FactEditDialog open onClose={() => setAdding(false)} /> : null}
      <Dialog
        open={deleting !== null}
        onClose={() => {
          remove.reset();
          setDeleting(null);
        }}
        busy={remove.isPending}
        size="sm"
        title="Delete this item?"
        description="It is removed from your profile. This cannot be undone."
        footer={
          <>
            <Button variant="outline" onClick={() => setDeleting(null)} disabled={remove.isPending}>
              Cancel
            </Button>
            <Button
              variant="danger"
              loading={remove.isPending}
              onClick={() =>
                deleting &&
                remove.mutate(deleting.id, {
                  onSuccess: () => {
                    toggle(deleting.id, false);
                    setDeleting(null);
                  },
                })
              }
            >
              Delete
            </Button>
          </>
        }
      >
        <MutationError error={remove.error} title="Could not delete" />
        {deleting ? <p className="text-sm">{factSummary(deleting).title || "Untitled item"}</p> : null}
      </Dialog>
    </div>
  );
}
