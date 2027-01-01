"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";

import { useCreateApplication } from "@/hooks/applications";
import { isApiError } from "@/lib/api/errors";

import { MutationError } from "../common/query-state";
import { Alert } from "../ui/alert";
import { Button, type ButtonSize } from "../ui/button";

export function PrepareApplicationButton({
  jobId,
  company,
  size = "md",
}: {
  jobId: string;
  company: string;
  size?: ButtonSize;
}) {
  const router = useRouter();
  const create = useCreateApplication();
  const applied = isApiError(create.error) && create.error.code === "already_applied";

  return (
    <>
      <Button
        size={size}
        variant="outline"
        loading={create.isPending}
        onClick={() =>
          create.mutate(jobId, {
            onSuccess: (detail) => router.push(`/applications/${encodeURIComponent(detail.id)}`),
          })
        }
      >
        Prepare application
      </Button>
      {applied ? (
        <Alert tone="warning" title="You already applied to this job" live="assertive" className="w-full">
          <Link
            href={`/applications?view=list&q=${encodeURIComponent(company)}`}
            className="font-medium text-primary hover:underline"
          >
            Find the application
          </Link>
        </Alert>
      ) : create.error ? (
        <div className="w-full">
          <MutationError error={create.error} title="Could not start the application" />
        </div>
      ) : null}
    </>
  );
}
