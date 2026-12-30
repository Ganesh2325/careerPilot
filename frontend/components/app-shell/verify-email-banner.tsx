"use client";

import { useMutation } from "@tanstack/react-query";

import { resendVerification } from "@/lib/api/auth";
import { errorMessage } from "@/lib/api/errors";

import { Button } from "../ui/button";
import { Icon } from "../ui/icons";

export function VerifyEmailBanner() {
  const resend = useMutation({ mutationFn: resendVerification });
  return (
    <div className="border-b border-warning/30 bg-warning-soft px-4 py-2.5 sm:px-6">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
        <Icon name="alert" className="h-4 w-4 text-warning" />
        <p className="flex-1 text-foreground">
          Verify your email address to run job searches and use every feature. Check your inbox for the link.
        </p>
        <div role="status" aria-live="polite" className="text-sm">
          {resend.isSuccess ? <span className="text-success">{resend.data.detail}</span> : null}
          {resend.isError ? <span className="text-danger">{errorMessage(resend.error)}</span> : null}
        </div>
        {!resend.isSuccess ? (
          <Button size="sm" variant="outline" loading={resend.isPending} onClick={() => resend.mutate()}>
            Resend email
          </Button>
        ) : null}
      </div>
    </div>
  );
}
