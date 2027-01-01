import { READINESS_LABELS } from "@/lib/applications";
import { formatDateTime } from "@/lib/format";
import type { ApplicationDetail } from "@/lib/types";

import { Badge } from "../ui/badge";
import { Section, TextList } from "./section";

export function ReadinessPanel({ application: a }: { application: ApplicationDetail }) {
  return (
    <Section title="Readiness">
      <p className="font-medium">{READINESS_LABELS[a.readiness]}</p>
      <TextList title="Missing fields" items={a.missing_fields} />
      <TextList title="Blockers" items={a.blockers} />
      <TextList title="Warnings" items={a.warnings} />
    </Section>
  );
}

export function QualityPanel({ application: a }: { application: ApplicationDetail }) {
  const { quality } = a;
  return (
    <Section title="Quality checks">
      {quality ? (
        <>
          <p className="text-muted-foreground">Checked {formatDateTime(quality.validated_at)}</p>
          <ul className="grid gap-2">
            {quality.checks.map((check) => (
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
                      <li key={`${index}-${finding}`}>{finding}</li>
                    ))}
                  </ul>
                ) : null}
              </li>
            ))}
          </ul>
          <TextList title="Blocking findings" items={quality.blocking_findings} />
          <TextList title="Quality warnings" items={quality.warnings} />
        </>
      ) : (
        <p className="text-muted-foreground">Checks run when the application is prepared.</p>
      )}
    </Section>
  );
}
