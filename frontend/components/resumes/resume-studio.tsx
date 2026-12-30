"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { parseStudioTab, STUDIO_TABS, type StudioTab } from "@/lib/generation";

import { PageHeader } from "../common/page-header";
import { TabPanel, Tabs, type TabItem } from "../ui/tabs";
import { MasterResumeTab } from "./master-resume-tab";
import { TailoredTab } from "./tailored-tab";
import { UploadsTab } from "./uploads-tab";

const TAB_LABELS: Record<StudioTab, string> = {
  uploads: "Uploads",
  master: "Master resume",
  tailored: "Tailored",
};

const TABS: ReadonlyArray<TabItem<StudioTab>> = STUDIO_TABS.map((value) => ({
  value,
  label: TAB_LABELS[value],
}));

/** Resume Studio. The open tab is `?tab=uploads|master|tailored` (default uploads). */
export function ResumeStudio() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const tab = parseStudioTab(params.get("tab"));
  const focusVersionId = tab === "uploads" ? params.get("version") : null;

  function select(next: StudioTab) {
    router.replace(`${pathname}?tab=${next}`, { scroll: false });
  }

  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader
        title="Resume Studio"
        description="Upload resumes, preview the master resume built from your verified profile, and review job-specific tailored versions."
      />
      <Tabs
        items={TABS}
        value={tab}
        onChange={select}
        idBase="resume-studio"
        label="Resume Studio sections"
      />
      <TabPanel idBase="resume-studio" value={tab} className="pt-6">
        {tab === "uploads" ? (
          <UploadsTab focusVersionId={focusVersionId} />
        ) : tab === "master" ? (
          <MasterResumeTab />
        ) : (
          <TailoredTab />
        )}
      </TabPanel>
    </div>
  );
}
