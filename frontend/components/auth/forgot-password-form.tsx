"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";

import { requestPasswordReset } from "@/lib/api/auth";
import { errorMessage } from "@/lib/api/errors";
import { emailError } from "@/lib/validation";

import { Alert } from "../ui/alert";
import { Button } from "../ui/button";
import { Field } from "../ui/field";
import { Input } from "../ui/input";
import { AuthCard } from "./auth-card";

export function ForgotPasswordForm() {
  const [email, setEmail] = useState("");
  const [error, setError] = useState<string | undefined>();
  const [submitError, setSubmitError] = useState<unknown>(null);
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const found = emailError(email);
    setError(found);
    setSubmitError(null);
    if (found) return;
    setPending(true);
    try {
      const response = await requestPasswordReset(email.trim());
      setMessage(response.detail);
    } catch (e) {
      setSubmitError(e);
    } finally {
      setPending(false);
    }
  }

  return (
    <AuthCard
      title="Reset your password"
      description="Enter the email you signed up with and we will send you a reset link."
      footer={
        <Link href="/sign-in" className="font-medium text-primary hover:underline">
          Back to sign in
        </Link>
      }
    >
      {message ? (
        <Alert tone="success" live="polite" title="Check your email">
          {message}
        </Alert>
      ) : (
        <form noValidate onSubmit={onSubmit} className="grid gap-4">
          {submitError ? (
            <Alert tone="danger" live="assertive">
              {errorMessage(submitError)}
            </Alert>
          ) : null}
          <Field label="Email" error={error} required>
            {(control) => (
              <Input
                {...control}
                type="email"
                autoComplete="email"
                inputMode="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            )}
          </Field>
          <Button type="submit" loading={pending} className="w-full">
            Send reset link
          </Button>
        </form>
      )}
    </AuthCard>
  );
}
