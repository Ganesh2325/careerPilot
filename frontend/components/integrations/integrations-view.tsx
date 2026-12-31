import type { ReactNode } from "react";

import { ProviderStatusPanel } from "../agents/usage-panel";
import { PageHeader } from "../common/page-header";
import { Badge } from "../ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui/card";
import { BoardSubscriptions } from "./board-subscriptions";
import { JobSourcesList } from "./job-sources-list";

function Category({
  title,
  description,
  badge,
  children,
}: {
  title: string;
  description: string;
  badge: ReactNode;
  children?: ReactNode;
}) {
  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-start justify-between gap-3">
        <div className="grid gap-1">
          <CardTitle>{title}</CardTitle>
          <CardDescription>{description}</CardDescription>
        </div>
        {badge}
      </CardHeader>
      {children ? <CardContent className="grid gap-6">{children}</CardContent> : null}
    </Card>
  );
}

export function IntegrationsView() {
  return (
    <div className="mx-auto grid max-w-4xl gap-6">
      <PageHeader
        title="Integrations"
        description="Where CareerPilot gets jobs and stores your files. CareerPilot never asks for passwords to other services."
      />
      <Category
        title="Job discovery"
        description="Sources CareerPilot searches, with their permission status and terms."
        badge={<Badge tone="success">Active</Badge>}
      >
        <section className="grid gap-3">
          <h3 className="text-sm font-semibold">Sources</h3>
          <JobSourcesList />
        </section>
        <section className="grid gap-3">
          <h3 className="text-sm font-semibold">Company job boards</h3>
          <BoardSubscriptions />
        </section>
      </Category>
      <Category
        title="Resume storage"
        description="Resumes are stored by CareerPilot itself, scanned on upload, and deleted when you delete them. No external storage account is needed."
        badge={<Badge tone="success">Built in</Badge>}
      />
      <Category
        title="AI providers"
        description="Match explanations and report summaries use the AI provider configured on the server, only with your AI-processing consent and with minimized data. Keys are set in the server environment, never here."
        badge={<Badge tone="success">Active</Badge>}
      >
        <ProviderStatusPanel />
      </Category>
      <Category
        title="Email job alerts"
        description="Read job-alert emails from a connected inbox to discover more roles, with its own permission."
        badge={<Badge tone="primary">Coming soon</Badge>}
      />
      <Category
        title="Browser extension"
        description="Save jobs from any site and fill application forms you have approved."
        badge={<Badge tone="primary">Coming soon</Badge>}
      />
    </div>
  );
}
