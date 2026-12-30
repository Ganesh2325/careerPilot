"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useId, useState, type FormEvent } from "react";

import { confirmPasswordReset } from "@/lib/api/auth";
import { errorMessage, flattenMessages, isApiError } from "@/lib/api/errors";
import { passwordError } from "@/lib/validation";

import { Alert } from "../ui/alert";
import { Button, buttonClasses } from "../ui/button";
import { Field } from "../ui/field";
import { Input } from "../ui/input";
import { AuthCard } from "./auth-card";
import { PasswordRules } from "./password-rules";

export function ResetPasswordForm() {
  const params = useSearchParams();
  const uid = params.get("uid") ?? "";
  const token = params.get("token") ?? "";
  const rulesId = useId();
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [errors, setErrors] = useState<{ password?: string; confirm?: string }>({});
  const [submitError, setSubmitError] = useState<unknown>(null);
  const [pending, setPending] = useState(false);
  const [done, setDone] = useState<string | null>(null);

  if (!uid || !token) {
    return (
      <AuthCard title="Reset your password">
        <div className="grid gap-4">
          <Alert tone="danger" live="assertive" title="This link is incomplete">
            Open the link from the email again, or request a new reset link.
          </Alert>
          <Link href="/forgot-password" className={buttonClasses("outline")}>
            Request a new link
          </Link>
        </div>
      </AuthCard>
    );
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const found = {
      password: passwordError(password),
      confirm: confirm === password ? undefined : "The passwords do not match.",
    };
    setErrors(found);
    setSubmitError(null);
    if (found.password || found.confirm) return;
    setPending(true);
    try {
      const response = await confirmPasswordReset(uid, token, password);
      setDone(response.detail);
    } catch (error) {
      if (isApiError(error) && error.code === "weak_password") {
        setErrors({ password: flattenMessages(error.details).join(" ") || error.message });
      }
      setSubmitError(error);
    } finally {
      setPending(false);
    }
  }

  if (done) {
    return (
      <AuthCard title="Password updated">
        <div className="grid gap-4">
          <Alert tone="success" live="polite">
            {done} You were signed out everywhere for safety.
          </Alert>
          <Link href="/sign-in" className={buttonClasses("primary")}>
            Sign in
          </Link>
        </div>
      </AuthCard>
    );
  }

  return (
    <AuthCard title="Choose a new password">
      <form noValidate onSubmit={onSubmit} className="grid gap-4">
        {submitError ? (
          <Alert tone="danger" live="assertive" title="Could not reset the password">
            {errorMessage(submitError)}
          </Alert>
        ) : null}
        <Field label="New password" error={errors.password} required>
          {(control) => (
            <>
              <Input
                {...control}
                aria-describedby={[control["aria-describedby"], rulesId].filter(Boolean).join(" ")}
                type="password"
                autoComplete="new-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
              <PasswordRules password={password} id={rulesId} />
            </>
          )}
        </Field>
        <Field label="Confirm new password" error={errors.confirm} required>
          {(control) => (
            <Input
              {...control}
              type="password"
              autoComplete="new-password"
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
            />
          )}
        </Field>
        <Button type="submit" loading={pending} className="w-full">
          Update password
        </Button>
      </form>
    </AuthCard>
  );
}
