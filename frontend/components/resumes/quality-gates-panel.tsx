import { gateLabel, gateSummary, gateTone, severityLabel, sortGates } from "@/lib/gates";
import type { QualityReport } from "@/lib/types";

import { Alert } from "../ui/alert";
import { Badge } from "../ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui/card";
import { Icon } from "../ui/icons";

/** Prominent warning shown at the top of the page when quality checks block saving. */
export function QualityBlockAlert({ quality }: { quality: QualityReport }) {
  const summary = gateSummary(quality);
  if (!summary.blocked) return null;
  return (
    <Alert tone="danger" title="Quality checks blocked this resume" live="assertive">
      <p>{summary.message}</p>
      {summary.blocking.length ? (
        <ul className="mt-2 list-disc pl-5">
          {summary.blocking.map((gate) => (
            <li key={gate.key}>
              <span className="font-medium">{gateLabel(gate)}</span>
              {gate.findings[0] ? `: ${gate.findings[0]}` : ""}
            </li>
          ))}
        </ul>
      ) : null}
    </Alert>
  );
}

export function QualityGatesPanel({ quality }: { quality: QualityReport }) {
  const summary = gateSummary(quality);
  const gates = sortGates(quality.gates);
  return (
    <Card>
      <CardHeader>
        <CardTitle>Quality checks</CardTitle>
        <CardDescription>{summary.message}</CardDescription>
      </CardHeader>
      <CardContent>
        <ul className="grid gap-2">
          {gates.map((gate) => {
            const tone = gateTone(gate);
            return (
              <li key={gate.key} className="grid gap-1.5 rounded-lg border border-border p-3">
                <div className="flex flex-wrap items-center gap-2">
                  <Icon
                    name={gate.passed ? "check" : "alert"}
                    className={
                      gate.passed ? "text-success" : tone === "danger" ? "text-danger" : "text-warning"
                    }
                  />
                  <span className="text-sm font-medium">{gateLabel(gate)}</span>
                  <Badge tone={tone}>{gate.passed ? "Passed" : "Failed"}</Badge>
                  {!gate.passed ? <Badge>{severityLabel(gate.severity)}</Badge> : null}
                </div>
                {gate.findings.length ? (
                  <ul className="grid list-disc gap-0.5 pl-9 text-sm text-muted-foreground">
                    {gate.findings.map((finding, index) => (
                      <li key={`${index}-${finding}`}>{finding}</li>
                    ))}
                  </ul>
                ) : null}
              </li>
            );
          })}
        </ul>
      </CardContent>
    </Card>
  );
}
