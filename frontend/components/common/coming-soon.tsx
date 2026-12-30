import Link from "next/link";

import { UPCOMING_FEATURES, type UpcomingFeatureKey } from "@/lib/navigation";

import { buttonClasses } from "../ui/button";
import { Badge } from "../ui/badge";
import { Card, CardContent } from "../ui/card";
import { Icon } from "../ui/icons";
import { PageHeader } from "./page-header";

/** Shared page for screens that arrive in a later phase. Explains the feature; no fake data or actions. */
export function ComingSoon({ feature }: { feature: UpcomingFeatureKey }) {
  const info = UPCOMING_FEATURES[feature];
  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader
        title={info.title}
        eyebrow={<Badge tone="primary">Coming in Phase {info.phase}</Badge>}
        description={info.summary}
      />
      <Card>
        <CardContent className="grid gap-4 pt-5">
          <h2 className="text-sm font-semibold">What this screen will do</h2>
          <ul className="grid gap-3">
            {info.bullets.map((bullet) => (
              <li key={bullet} className="flex gap-3 text-sm text-muted-foreground">
                <Icon name="check" className="mt-0.5 h-4 w-4 text-primary" />
                <span>{bullet}</span>
              </li>
            ))}
          </ul>
          <p className="text-sm text-muted-foreground">
            It is not available yet. Nothing on this page collects data or runs in the background.
          </p>
          <div>
            <Link href="/dashboard" className={buttonClasses("outline", "sm")}>
              Back to dashboard
            </Link>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
