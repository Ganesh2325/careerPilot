import type { Metadata } from "next";
import Link from "next/link";

import { PageHeader } from "@/components/common/page-header";
import { AutomationPanel } from "@/components/settings/automation-panel";
import { ConsentsPanel } from "@/components/settings/consents-panel";
import { DeleteAccount } from "@/components/settings/delete-account";
import { ExportsPanel } from "@/components/settings/exports-panel";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

export const metadata: Metadata = { title: "Privacy and data" };

export default function PrivacySettingsPage() {
  return (
    <div className="mx-auto grid max-w-3xl gap-6">
      <PageHeader
        title="Privacy and data"
        description={
          <>
            Control what CareerPilot may do with your data. See every recorded event in the{" "}
            <Link href="/settings/audit-log" className="font-medium text-primary hover:underline">
              activity log
            </Link>
            .
          </>
        }
      />
      <Card>
        <CardHeader>
          <CardTitle>Consents</CardTitle>
          <CardDescription>
            Each purpose is separate. Withdrawing consent stops that processing from now on.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <ConsentsPanel />
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Automation permissions</CardTitle>
          <CardDescription>
            Everything is off by default. Turn on only what you want CareerPilot to do without asking.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <AutomationPanel />
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Export your data</CardTitle>
        </CardHeader>
        <CardContent>
          <ExportsPanel />
        </CardContent>
      </Card>
      <Card className="border-danger/40">
        <CardHeader>
          <CardTitle className="text-danger">Delete account</CardTitle>
        </CardHeader>
        <CardContent>
          <DeleteAccount />
        </CardContent>
      </Card>
    </div>
  );
}
