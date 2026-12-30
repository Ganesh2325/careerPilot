"use client";

import { useUsage } from "@/hooks/agent";
import { budgetUsage, formatDay, formatTokens, formatUsd } from "@/lib/agent-format";
import type { AgentUsage } from "@/lib/types";

import { ErrorState } from "../common/query-state";
import { Alert } from "../ui/alert";
import { Badge } from "../ui/badge";
import { Progress } from "../ui/progress";
import { SkeletonList } from "../ui/skeleton";

const KEY_NOTE =
  "API keys are never entered or shown in CareerPilot. The provider key is a server environment variable set by whoever runs the backend.";

/** Provider status: configured, or mock mode with the server-side fix. */
export function ProviderStatus({ provider }: { provider: AgentUsage["provider"] }) {
  const name = provider.name ? provider.name.charAt(0).toUpperCase() + provider.name.slice(1) : "AI provider";
  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <p className="font-medium">{name}</p>
        {provider.is_mock ? (
          <Badge tone="warning">Mock mode</Badge>
        ) : provider.configured ? (
          <Badge tone="success">{name} configured</Badge>
        ) : (
          <Badge tone="danger">Not configured</Badge>
        )}
      </div>
      {provider.is_mock || !provider.configured ? (
        <Alert tone="warning">
          Mock mode — set <code className="rounded bg-muted px-1 font-mono text-xs">GEMINI_API_KEY</code> on
          the server to use real AI. Until then, explanations and summaries come from a built-in demo
          provider.
        </Alert>
      ) : null}
      <dl className="grid gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
        <div>
          <dt className="inline text-muted-foreground">Fast model: </dt>
          <dd className="inline font-mono text-xs">{provider.model_fast || "—"}</dd>
        </div>
        <div>
          <dt className="inline text-muted-foreground">Standard model: </dt>
          <dd className="inline font-mono text-xs">{provider.model_standard || "—"}</dd>
        </div>
      </dl>
      <p className="text-xs text-muted-foreground">{KEY_NOTE}</p>
    </div>
  );
}

/** Provider card content for the integrations page. */
export function ProviderStatusPanel() {
  const usage = useUsage(7);
  if (usage.isPending) return <SkeletonList rows={1} label="Loading AI provider status" />;
  if (usage.isError)
    return (
      <ErrorState
        error={usage.error}
        title="Could not load AI provider status"
        onRetry={() => usage.refetch()}
      />
    );
  return <ProviderStatus provider={usage.data.provider} />;
}

export function UsagePanel({ days = 7 }: { days?: number }) {
  const usage = useUsage(days);
  if (usage.isPending) return <SkeletonList rows={3} label="Loading AI usage" />;
  if (usage.isError)
    return <ErrorState error={usage.error} title="Could not load AI usage" onRetry={() => usage.refetch()} />;
  const data = usage.data;
  const budget = budgetUsage(data.today_tokens, data.daily_token_budget);
  const maxDay = Math.max(1, ...data.by_day.map((d) => d.input_tokens + d.output_tokens));

  return (
    <div className="grid gap-6">
      <ProviderStatus provider={data.provider} />

      <section className="grid gap-2" aria-labelledby="usage-today">
        <h3 id="usage-today" className="text-sm font-semibold">
          Today
        </h3>
        {budget.percent === null ? (
          <p className="text-sm text-muted-foreground">
            {formatTokens(data.today_tokens)} tokens used. No daily budget is set.
          </p>
        ) : (
          <>
            <div className="flex justify-between text-sm">
              <span>
                {formatTokens(data.today_tokens)} of {formatTokens(data.daily_token_budget)} tokens
              </span>
              <span className="text-muted-foreground tabular-nums">{budget.percent}%</span>
            </div>
            <Progress value={budget.percent} label="Tokens used today against the daily budget" />
            {budget.over ? (
              <p className="text-sm font-medium text-danger">
                Over today’s budget. New AI calls may be refused until tomorrow.
              </p>
            ) : null}
          </>
        )}
      </section>

      <section className="grid gap-2" aria-labelledby="usage-totals">
        <h3 id="usage-totals" className="text-sm font-semibold">
          Last {days} days
        </h3>
        <dl className="grid grid-cols-3 gap-3">
          <div className="rounded-lg border border-border p-3">
            <dt className="text-xs text-muted-foreground">Input tokens</dt>
            <dd className="text-lg font-semibold tabular-nums">{formatTokens(data.totals.input_tokens)}</dd>
          </div>
          <div className="rounded-lg border border-border p-3">
            <dt className="text-xs text-muted-foreground">Output tokens</dt>
            <dd className="text-lg font-semibold tabular-nums">{formatTokens(data.totals.output_tokens)}</dd>
          </div>
          <div className="rounded-lg border border-border p-3">
            <dt className="text-xs text-muted-foreground">Estimated cost</dt>
            <dd className="text-lg font-semibold tabular-nums">
              {formatUsd(data.totals.estimated_cost_usd)}
            </dd>
          </div>
        </dl>
        <p className="text-xs text-muted-foreground">Costs are estimates from published per-token prices.</p>
      </section>

      {data.by_day.length ? (
        <section className="grid gap-2" aria-labelledby="usage-days">
          <h3 id="usage-days" className="text-sm font-semibold">
            By day
          </h3>
          <ul className="grid gap-1.5">
            {data.by_day.map((day) => {
              const total = day.input_tokens + day.output_tokens;
              return (
                <li
                  key={day.date}
                  className="grid grid-cols-[6.5rem_minmax(0,1fr)_7rem] items-center gap-3 text-sm"
                >
                  <span className="text-muted-foreground">{formatDay(day.date)}</span>
                  <span className="h-3 overflow-hidden rounded bg-muted" aria-hidden="true">
                    <span
                      className="block h-full rounded bg-primary"
                      style={{ width: `${Math.round((total / maxDay) * 100)}%` }}
                    />
                  </span>
                  <span className="text-right text-xs tabular-nums">
                    {formatTokens(total)} · {formatUsd(day.estimated_cost_usd)}
                  </span>
                </li>
              );
            })}
          </ul>
        </section>
      ) : null}

      <section className="grid gap-2" aria-labelledby="usage-agents">
        <h3 id="usage-agents" className="text-sm font-semibold">
          By agent
        </h3>
        {data.by_agent.length === 0 ? (
          <p className="text-sm text-muted-foreground">No AI calls in this period.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[30rem] text-left text-sm">
              <thead className="text-xs text-muted-foreground">
                <tr className="border-b border-border">
                  <th scope="col" className="py-2 pr-3 font-medium">
                    Agent
                  </th>
                  <th scope="col" className="py-2 pr-3 text-right font-medium">
                    Calls
                  </th>
                  <th scope="col" className="py-2 pr-3 text-right font-medium">
                    Input
                  </th>
                  <th scope="col" className="py-2 pr-3 text-right font-medium">
                    Output
                  </th>
                  <th scope="col" className="py-2 text-right font-medium">
                    Cost
                  </th>
                </tr>
              </thead>
              <tbody>
                {data.by_agent.map((row) => (
                  <tr key={row.agent_name} className="border-b border-border last:border-0">
                    <td className="py-2 pr-3 font-mono text-xs">{row.agent_name}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{formatTokens(row.calls)}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{formatTokens(row.input_tokens)}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{formatTokens(row.output_tokens)}</td>
                    <td className="py-2 text-right tabular-nums">{formatUsd(row.estimated_cost_usd)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
