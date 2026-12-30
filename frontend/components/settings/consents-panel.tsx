"use client";

import { useConsents, useSetConsent } from "@/hooks/account";
import { CONSENT_INFO, currentConsents } from "@/lib/consents";
import { formatDate } from "@/lib/format";

import { ErrorState, MutationError } from "../common/query-state";
import { SkeletonList } from "../ui/skeleton";
import { Switch } from "../ui/switch";

export function ConsentsPanel() {
  const consents = useConsents();
  const setConsent = useSetConsent();
  if (consents.isPending) return <SkeletonList rows={3} label="Loading consents" />;
  if (consents.isError) return <ErrorState error={consents.error} onRetry={() => consents.refetch()} />;
  const states = currentConsents(consents.data);

  return (
    <div className="grid gap-3">
      <MutationError error={setConsent.error} title="Could not update consent" />
      <ul className="grid gap-2">
        {states.map((state) => {
          const info = CONSENT_INFO[state.purpose];
          const labelId = `consent-${state.purpose}`;
          const descId = `${labelId}-desc`;
          const locked = info.required && state.granted;
          const pending = setConsent.isPending && setConsent.variables?.purpose === state.purpose;
          return (
            <li
              key={state.purpose}
              className="flex items-start justify-between gap-4 rounded-xl border border-border p-4"
            >
              <div className="grid gap-1">
                <p id={labelId} className="text-sm font-medium">
                  {info.title}
                </p>
                <p id={descId} className="text-sm text-muted-foreground">
                  {info.description}
                </p>
                <p className="text-xs text-muted-foreground">
                  {state.since
                    ? `${state.granted ? "Given" : "Withdrawn"} ${formatDate(state.since)}`
                    : "Not given"}
                </p>
              </div>
              <Switch
                aria-labelledby={labelId}
                aria-describedby={descId}
                checked={state.granted}
                disabled={locked || pending}
                onCheckedChange={(granted) => setConsent.mutate({ purpose: state.purpose, granted })}
              />
            </li>
          );
        })}
      </ul>
    </div>
  );
}
