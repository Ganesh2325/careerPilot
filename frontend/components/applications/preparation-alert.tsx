"use client";

import { useApplicationCommand } from "@/hooks/applications";
import { preparationProblem } from "@/lib/application-review";
import { can } from "@/lib/applications";
import type { ApplicationDetail } from "@/lib/types";

import { MutationError } from "../common/query-state";
import { Alert } from "../ui/alert";
import { Button } from "../ui/button";

export function PreparationAlert({ application: a }: { application: ApplicationDetail }) {
  const command = useApplicationCommand(a.id);
  const problem = preparationProblem(a);
  if (!problem) return null;
  return (
    <>
      <Alert
        tone="warning"
        title={problem.title}
        live="polite"
        action={
          can(a, "prepare") ? (
            <Button
              size="sm"
              variant="outline"
              loading={command.isPending}
              onClick={() => command.mutate({ type: "prepare" })}
            >
              Retry preparation
            </Button>
          ) : null
        }
      >
        <p>{problem.message}</p>
        {problem.attempts > 1 ? (
          <p className="text-muted-foreground">Attempts so far: {problem.attempts}</p>
        ) : null}
      </Alert>
      <MutationError error={command.error} title="Could not prepare the application" />
    </>
  );
}
