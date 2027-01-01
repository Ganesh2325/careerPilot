import { checksFor } from "@/lib/application-review";
import { READINESS_LABELS } from "@/lib/applications";
import { formatDateTime } from "@/lib/format";
import type { ApplicationDetail } from "@/lib/types";

import { CheckList } from "./check-list";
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
          <CheckList checks={checksFor(a, "general")} label="Job and application checks" />
          <TextList title="Blocking findings" items={quality.blocking_findings} />
          <TextList title="Quality warnings" items={quality.warnings} />
        </>
      ) : (
        <p className="text-muted-foreground">Checks run when the application is prepared.</p>
      )}
    </Section>
  );
}
