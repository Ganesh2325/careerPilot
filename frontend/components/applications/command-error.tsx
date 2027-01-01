import { isConflict } from "@/lib/application-integrity";

import { MutationError } from "../common/query-state";
import { Alert } from "../ui/alert";

/** A failed change to an application. The hook has already started a refetch after a 409. */
export function CommandError({ error, title }: { error: unknown; title: string }) {
  if (isConflict(error)) {
    return (
      <Alert tone="warning" title="This application changed elsewhere" live="assertive">
        Your change was not saved. The latest version is being loaded. Check it, then try again.
      </Alert>
    );
  }
  return <MutationError error={error} title={title} />;
}
