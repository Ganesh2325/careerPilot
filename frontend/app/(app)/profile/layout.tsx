import type { ReactNode } from "react";

import { PageHeader } from "@/components/common/page-header";
import { ProfileNav } from "@/components/profile/profile-tabs";

export default function ProfileLayout({ children }: { children: ReactNode }) {
  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader
        title="Career Profile"
        description="The verified facts and preferences CareerPilot works from. Only verified items are ever used in generated content."
      />
      <ProfileNav />
      {children}
    </div>
  );
}
