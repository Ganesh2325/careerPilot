import { groupByColumn } from "@/lib/applications";
import type { ApplicationSummary } from "@/lib/types";

import { ApplicationCard } from "./application-card";

export function BoardView({ applications }: { applications: ApplicationSummary[] }) {
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      {groupByColumn(applications).map((column) => (
        <section
          key={column.key}
          aria-labelledby={`column-${column.key}`}
          className="grid content-start gap-2 rounded-xl border border-border bg-subtle p-3"
        >
          <h2 id={`column-${column.key}`} className="flex justify-between text-sm font-semibold">
            {column.label}
            <span className="text-muted-foreground tabular-nums">{column.items.length}</span>
          </h2>
          {column.items.length === 0 ? (
            <p className="text-xs text-muted-foreground">None</p>
          ) : (
            <ul className="grid gap-2">
              {column.items.map((application) => (
                <li key={application.id}>
                  <ApplicationCard application={application} />
                </li>
              ))}
            </ul>
          )}
        </section>
      ))}
    </div>
  );
}
