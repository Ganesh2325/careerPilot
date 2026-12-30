"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";

import { errorMessage, isApiError } from "@/lib/api/errors";
import { safeNextPath } from "@/lib/navigation";
import { emailError, hasErrors, type FieldErrors } from "@/lib/validation";

import { useAuth } from "../providers/auth-provider";
import { Alert } from "../ui/alert";
import { Button } from "../ui/button";
import { Field } from "../ui/field";
import { Input } from "../ui/input";
import { AuthCard } from "./auth-card";

export function SignInForm() {
  const { signIn, status } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();
  const next = safeNextPath(searchParams.get("next"));
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [errors, setErrors] = useState<FieldErrors>({});
  const [submitError, setSubmitError] = useState<unknown>(null);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    if (status === "authenticated") router.replace(next);
  }, [status, next, router]);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const found: FieldErrors = {
      email: emailError(email),
      password: password ? undefined : "Enter your password.",
    };
    setErrors(found);
    setSubmitError(null);
    if (hasErrors(found)) return;
    setPending(true);
    try {
      await signIn(email.trim(), password);
      router.replace(next);
    } catch (error) {
      setSubmitError(error);
      setPending(false);
    }
  }

  const throttled = isApiError(submitError) && submitError.status === 429;

  return (
    <AuthCard
      title="Sign in"
      description="Welcome back. Sign in to your CareerPilot workspace."
      footer={
        <>
          New to CareerPilot?{" "}
          <Link href="/sign-up" className="font-medium text-primary hover:underline">
            Create an account
          </Link>
        </>
      }
    >
      {/* Google sign-in is not configured yet, so no button is shown. */}
      <form noValidate onSubmit={onSubmit} className="grid gap-4">
        {submitError ? (
          <Alert tone="danger" live="assertive" title={throttled ? "Too many attempts" : "Could not sign in"}>
            {errorMessage(submitError)}
          </Alert>
        ) : null}
        <Field label="Email" error={errors.email} required>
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
        <Field label="Password" error={errors.password} required>
          {(control) => (
            <Input
              {...control}
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          )}
        </Field>
        <div className="-mt-1 text-right text-sm">
          <Link href="/forgot-password" className="text-primary hover:underline">
            Forgot your password?
          </Link>
        </div>
        <Button type="submit" loading={pending} className="w-full">
          Sign in
        </Button>
      </form>
    </AuthCard>
  );
}
