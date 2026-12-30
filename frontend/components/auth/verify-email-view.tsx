"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { verifyEmail } from "@/lib/api/auth";
import { errorMessage } from "@/lib/api/errors";
import type { User } from "@/lib/types";

import { useAuth } from "../providers/auth-provider";
import { Alert } from "../ui/alert";
import { buttonClasses } from "../ui/button";
import { Spinner } from "../ui/spinner";
import { AuthCard } from "./auth-card";

type State =
  | { kind: "missing" }
  | { kind: "pending" }
  | { kind: "done"; user: User }
  | { kind: "failed"; error: unknown };

export function VerifyEmailView() {
  const params = useSearchParams();
  const uid = params.get("uid") ?? "";
  const token = params.get("token") ?? "";
  const { status } = useAuth();
  const [state, setState] = useState<State>(uid && token ? { kind: "pending" } : { kind: "missing" });
  // Verification links are single use: make sure the request is sent once, even if effects re-run.
  const sent = useRef(false);

  useEffect(() => {
    if (!uid || !token || sent.current) return;
    sent.current = true;
    verifyEmail(uid, token)
      .then((user) => setState({ kind: "done", user }))
      .catch((error: unknown) => setState({ kind: "failed", error }));
  }, [uid, token]);

  const continueHref = status === "authenticated" ? "/dashboard" : "/sign-in";

  return (
    <AuthCard title="Verify your email">
      {state.kind === "pending" ? (
        <div className="flex items-center gap-3 text-sm text-muted-foreground">
          <Spinner label="" />
          <p role="status">Verifying your email address…</p>
        </div>
      ) : null}
      {state.kind === "missing" ? (
        <Alert tone="danger" live="assertive" title="This link is incomplete">
          Open the link from the email again, or request a new one from your account settings after signing
          in.
        </Alert>
      ) : null}
      {state.kind === "done" ? (
        <div className="grid gap-4">
          <Alert tone="success" live="polite" title="Email verified">
            {state.user.email} is verified. You can now use every CareerPilot feature.
          </Alert>
          <Link href={continueHref} className={buttonClasses("primary")}>
            {status === "authenticated" ? "Go to dashboard" : "Sign in"}
          </Link>
        </div>
      ) : null}
      {state.kind === "failed" ? (
        <div className="grid gap-4">
          <Alert tone="danger" live="assertive" title="Could not verify your email">
            {errorMessage(state.error)} The link may have expired or already been used.
          </Alert>
          <p className="text-sm text-muted-foreground">
            Sign in and use “Resend email” on the banner or in Account settings to get a new link.
          </p>
          <Link
            href={status === "authenticated" ? "/settings/account" : "/sign-in"}
            className={buttonClasses("outline")}
          >
            {status === "authenticated" ? "Open account settings" : "Sign in"}
          </Link>
        </div>
      ) : null}
    </AuthCard>
  );
}
