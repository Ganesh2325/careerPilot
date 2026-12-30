import type { Metadata } from "next";

import { PageHeader } from "@/components/common/page-header";
import { AccountSettings } from "@/components/settings/account-settings";

export const metadata: Metadata = { title: "Account settings" };

export default function AccountSettingsPage() {
  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader title="Account" description="Your name, email verification, and sessions." />
      <AccountSettings />
    </div>
  );
}
