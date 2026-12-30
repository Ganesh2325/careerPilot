import type { Metadata } from "next";

import { PageHeader } from "@/components/common/page-header";
import { AuditLog } from "@/components/settings/audit-log";

export const metadata: Metadata = { title: "Activity log" };

export default function AuditLogPage() {
  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader
        title="Activity log"
        description="Security and data events on your account, newest first."
      />
      <AuditLog />
    </div>
  );
}
