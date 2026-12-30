"use client";

import {
  useAutomationPermissions,
  useDisableAllAutomation,
  useSetAutomationPermission,
} from "@/hooks/preferences";

import { ErrorState, MutationError } from "../common/query-state";
import { Alert } from "../ui/alert";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { SkeletonList } from "../ui/skeleton";
import { Switch } from "../ui/switch";

/** Per-scope automation permissions. All are off by default; auto_submit can never be granted. */
export function AutomationPanel() {
  const permissions = useAutomationPermissions();
  const setPermission = useSetAutomationPermission();
  const disableAll = useDisableAllAutomation();
  if (permissions.isPending) return <SkeletonList rows={4} label="Loading automation permissions" />;
  if (permissions.isError)
    return <ErrorState error={permissions.error} onRetry={() => permissions.refetch()} />;
  const anyGranted = permissions.data.some((p) => p.granted);

  return (
    <div className="grid gap-3">
      <MutationError error={setPermission.error ?? disableAll.error} title="Could not update automation" />
      {disableAll.isSuccess && !anyGranted ? (
        <Alert tone="success" live="polite">
          Every automation permission is off.
        </Alert>
      ) : null}
      <ul className="grid gap-2">
        {permissions.data.map((permission) => {
          const labelId = `automation-${permission.scope}`;
          const descId = `${labelId}-desc`;
          const pending = setPermission.isPending && setPermission.variables?.scope === permission.scope;
          return (
            <li
              key={permission.scope}
              className="flex items-start justify-between gap-4 rounded-xl border border-border p-4"
            >
              <div className="grid gap-1">
                <p id={labelId} className="flex flex-wrap items-center gap-2 text-sm font-medium">
                  {permission.description}
                  {!permission.available ? <Badge>Not available</Badge> : null}
                </p>
                <p id={descId} className="text-sm text-muted-foreground">
                  {permission.available
                    ? permission.granted
                      ? "On. You can turn it off at any time."
                      : "Off."
                    : "Every application needs your approval before it is sent, so automatic submission cannot be turned on."}
                </p>
              </div>
              <Switch
                aria-labelledby={labelId}
                aria-describedby={descId}
                checked={permission.granted}
                disabled={!permission.available || pending}
                onCheckedChange={(granted) => setPermission.mutate({ scope: permission.scope, granted })}
              />
            </li>
          );
        })}
      </ul>
      <div>
        <Button
          variant="outline"
          disabled={!anyGranted}
          loading={disableAll.isPending}
          onClick={() => disableAll.mutate()}
        >
          Turn off all automation
        </Button>
      </div>
    </div>
  );
}
