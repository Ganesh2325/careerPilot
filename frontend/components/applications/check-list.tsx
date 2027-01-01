import type { ApplicationCheck } from "@/lib/types";

import { Badge } from "../ui/badge";

export function CheckList({ checks, label }: { checks: ApplicationCheck[]; label: string }) {
  if (!checks.length) return null;
  return (
    <ul aria-label={label} className="grid gap-2">
      {checks.map((check) => (
        <li key={check.key} className="grid gap-1">
          <span className="flex flex-wrap items-center gap-2">
            <Badge tone={check.passed ? "success" : check.severity === "block" ? "danger" : "warning"}>
              {check.passed ? "Passed" : check.severity === "block" ? "Blocking" : "Warning"}
            </Badge>
            {check.label}
          </span>
          {check.findings.length ? (
            <ul className="list-disc pl-5 text-muted-foreground">
              {check.findings.map((finding, index) => (
                <li key={`${index}-${finding}`} className="break-words">
                  {finding}
                </li>
              ))}
            </ul>
          ) : null}
        </li>
      ))}
    </ul>
  );
}
