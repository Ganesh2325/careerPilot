import { intentChips } from "@/lib/agent-format";
import type { WorkflowSummary } from "@/lib/types";

import { IntentSourceBadge } from "./badges";

/** What the assistant understood from the request, as labelled chip groups. */
export function IntentSummary({
  intent,
  source,
}: {
  intent: WorkflowSummary["intent"];
  source: WorkflowSummary["intent_source"];
}) {
  const groups = intentChips(intent);
  if (!intent) {
    return <p className="text-sm text-muted-foreground">The request has not been interpreted yet.</p>;
  }
  return (
    <div className="grid gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold">What I understood</h3>
        <IntentSourceBadge source={source} />
      </div>
      {groups.length === 0 ? (
        <p className="text-sm text-muted-foreground">No specific roles, places, or skills were found.</p>
      ) : (
        <dl className="grid gap-1.5">
          {groups.map((group) => (
            <div key={group.group} className="flex flex-wrap items-baseline gap-1.5">
              <dt className="text-xs font-medium text-muted-foreground">{group.group}:</dt>
              {group.values.map((value) => (
                <dd key={value} className="rounded-md bg-muted px-2 py-0.5 text-xs text-foreground">
                  {value}
                </dd>
              ))}
            </div>
          ))}
        </dl>
      )}
      {intent.skip_applied ? (
        <p className="text-xs text-muted-foreground">Jobs you already applied to will be skipped.</p>
      ) : null}
      {intent.notes ? <p className="text-xs text-muted-foreground">Note: {intent.notes}</p> : null}
    </div>
  );
}
