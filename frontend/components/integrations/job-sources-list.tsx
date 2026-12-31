"use client";

import { useJobSources } from "@/hooks/jobs";
import { formatDate, humanize } from "@/lib/format";
import type { JobSource } from "@/lib/types";

import { ExternalLink } from "../common/external-link";
import { ErrorState } from "../common/query-state";
import { Badge } from "../ui/badge";
import { EmptyState } from "../ui/empty-state";
import { SkeletonList } from "../ui/skeleton";

function SourceRow({ source }: { source: JobSource }) {
  return (
    <li className="grid gap-2 rounded-xl border border-border bg-card p-4">
      <div className="flex flex-wrap items-center gap-2">
        <p className="font-medium">{source.name}</p>
        {source.is_mock ? <Badge tone="warning">Demo data</Badge> : null}
        {source.available ? <Badge tone="success">On</Badge> : <Badge tone="warning">Needs a free key</Badge>}
      </div>
      <dl className="grid gap-x-6 gap-y-1 text-sm text-muted-foreground sm:grid-cols-2">
        <div>
          <dt className="inline">Access: </dt>
          <dd className="inline text-foreground">{humanize(source.access_method)}</dd>
        </div>
        <div>
          <dt className="inline">Type: </dt>
          <dd className="inline text-foreground">{humanize(source.source_type)}</dd>
        </div>
        {source.rate_limit_per_minute ? (
          <div>
            <dt className="inline">Rate limit: </dt>
            <dd className="inline text-foreground">{source.rate_limit_per_minute} requests per minute</dd>
          </div>
        ) : null}
        {source.terms_reviewed_at ? (
          <div>
            <dt className="inline">Terms reviewed: </dt>
            <dd className="inline text-foreground">{formatDate(source.terms_reviewed_at)}</dd>
          </div>
        ) : null}
        {source.requires_board_token ? (
          <div className="sm:col-span-2">
            <dt className="sr-only">Setup</dt>
            <dd>
              Needs a company board name (for example, the part after the slash in the company’s jobs URL).
            </dd>
          </div>
        ) : null}
      </dl>
      {!source.available && source.setup_hint ? (
        <p className="text-sm text-foreground">{source.setup_hint}</p>
      ) : null}
      {source.docs_url || source.terms_url ? (
        <div className="flex flex-wrap gap-4 text-sm">
          {source.docs_url ? <ExternalLink href={source.docs_url}>API documentation</ExternalLink> : null}
          {source.terms_url ? <ExternalLink href={source.terms_url}>Terms of use</ExternalLink> : null}
        </div>
      ) : null}
    </li>
  );
}

export function JobSourcesList() {
  const sources = useJobSources();
  if (sources.isPending) return <SkeletonList rows={3} label="Loading job sources" />;
  if (sources.isError) return <ErrorState error={sources.error} onRetry={() => sources.refetch()} />;
  const usable = sources.data.filter((source) => source.available || source.setup_hint);
  if (!usable.length)
    return (
      <EmptyState
        title="No job sources configured"
        description="Your administrator has not enabled any job sources yet."
      />
    );
  return (
    <ul className="grid gap-3">
      {usable.map((source) => (
        <SourceRow key={source.key} source={source} />
      ))}
    </ul>
  );
}
