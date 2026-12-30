"use client";

import Link from "next/link";

import { useMasterDocument } from "@/hooks/resumes";
import { exportMasterDocument } from "@/lib/api/resumes";
import { isApiError } from "@/lib/api/errors";
import { PAGE_SIZE_LABELS } from "@/lib/generation";
import { sectionCounts } from "@/lib/resume-document";
import type { ResumeLayout } from "@/lib/types";

import { ErrorState } from "../common/query-state";
import { Alert } from "../ui/alert";
import { Badge } from "../ui/badge";
import { buttonClasses } from "../ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui/card";
import { EmptyState } from "../ui/empty-state";
import { Icon } from "../ui/icons";
import { Skeleton } from "../ui/skeleton";
import { ExportButtons } from "./export-buttons";
import { ResumePaper } from "./resume-paper";

export function LayoutFacts({ layout, pageSize }: { layout: ResumeLayout; pageSize?: string }) {
  const rows: Array<[string, string]> = [
    ["Pages", `${layout.page_count} of ${layout.page_limit} allowed`],
    ["Font size", `${layout.font_size_pt} pt`],
    ["Margins", `${layout.margin_in} in`],
  ];
  if (pageSize) rows.push(["Paper", pageSize]);
  return (
    <div className="grid gap-2">
      <dl className="grid grid-cols-2 gap-x-4 gap-y-1.5 text-sm">
        {rows.map(([label, value]) => (
          <div key={label} className="contents">
            <dt className="text-muted-foreground">{label}</dt>
            <dd className="font-medium tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
      {layout.fits ? (
        <Badge tone="success" className="w-fit">
          <Icon name="check" className="h-3 w-3" /> Fits the page limit
        </Badge>
      ) : (
        <Badge tone="warning" className="w-fit">
          <Icon name="alert" className="h-3 w-3" /> Longer than the page limit
        </Badge>
      )}
    </div>
  );
}

export function MasterResumeTab() {
  const master = useMasterDocument();

  if (master.isPending) {
    return (
      <div
        role="status"
        aria-label="Loading your master resume"
        className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_18rem]"
      >
        <Skeleton className="aspect-[8.5/11] w-full" />
        <Skeleton className="h-64" />
      </div>
    );
  }
  if (master.isError) {
    if (isApiError(master.error) && master.error.code === "no_verified_facts") {
      return (
        <EmptyState
          icon={<Icon name="resume" />}
          title="No verified profile items yet"
          description="Your master resume is built only from items you verified. Review what CareerPilot found in your uploads, or add items yourself."
          action={
            <>
              <Link href="/profile/review" className={buttonClasses("primary", "sm")}>
                Review profile items
              </Link>
              <Link href="/resumes?tab=uploads" className={buttonClasses("outline", "sm")}>
                Upload a resume
              </Link>
            </>
          }
        />
      );
    }
    return (
      <ErrorState
        error={master.error}
        title="Could not build your master resume"
        onRetry={() => master.refetch()}
        retrying={master.isFetching}
      />
    );
  }

  const { document: doc, layout, profile_version, verified_facts } = master.data;
  const counts = sectionCounts(doc).filter((c) => c.items > 0);

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_18rem]">
      <div className="grid content-start gap-3">
        <p className="text-sm text-muted-foreground">
          Preview of the master resume. It uses only your verified profile items; tailored versions start from
          it.
        </p>
        <div className="mx-auto w-full max-w-3xl">
          <ResumePaper document={doc} layout={layout} label="Master resume preview" side="original" />
        </div>
      </div>
      <aside className="grid content-start gap-4">
        <Card>
          <CardHeader>
            <CardTitle>Export</CardTitle>
            <CardDescription>Download the master resume.</CardDescription>
          </CardHeader>
          <CardContent>
            <ExportButtons fetchFile={exportMasterDocument} fileLabel={`${doc.contact.name ?? ""} resume`} />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Layout</CardTitle>
          </CardHeader>
          <CardContent>
            <LayoutFacts layout={layout} pageSize={PAGE_SIZE_LABELS[doc.page_size] ?? doc.page_size} />
            {!layout.fits ? (
              <Alert tone="warning" className="mt-3">
                Tailoring for a job can leave out less relevant items to fit. You can change the page limit in
                your profile.
              </Alert>
            ) : null}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Source</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-3 text-sm">
            <p>
              Built from <span className="font-semibold tabular-nums">{verified_facts}</span> verified item
              {verified_facts === 1 ? "" : "s"} · profile version {profile_version}
            </p>
            {counts.length ? (
              <ul className="grid gap-1 text-muted-foreground">
                {counts.map((c) => (
                  <li key={c.key} className="flex justify-between gap-2">
                    <span>{c.title}</span>
                    <span className="tabular-nums">
                      {c.key === "skills"
                        ? `${c.tags} skills`
                        : `${c.items} entr${c.items === 1 ? "y" : "ies"}`}
                    </span>
                  </li>
                ))}
              </ul>
            ) : null}
            <Link
              href="/profile/review"
              className="inline-flex items-center gap-1 font-medium text-primary hover:underline"
            >
              Review profile items <Icon name="chevronRight" className="h-3.5 w-3.5" />
            </Link>
          </CardContent>
        </Card>
      </aside>
    </div>
  );
}
