"use client";

import Link from "next/link";
import { useId, useState, type FormEvent } from "react";

import { register } from "@/lib/api/auth";
import { errorMessage, flattenMessages, isApiError } from "@/lib/api/errors";
import type { ConsentPurpose } from "@/lib/types";
import { emailError, hasErrors, maxLengthError, passwordError, type FieldErrors } from "@/lib/validation";

import { Alert } from "../ui/alert";
import { Button } from "../ui/button";
import { Checkbox } from "../ui/checkbox";
import { Field, Fieldset } from "../ui/field";
import { Input } from "../ui/input";
import { AuthCard } from "./auth-card";
import { PasswordRules } from "./password-rules";

export function SignUpForm() {
  const rulesId = useId();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [consents, setConsents] = useState<Record<ConsentPurpose, boolean>>({
    terms_and_privacy: false,
    resume_processing: false,
    ai_processing: false,
  });
  const [errors, setErrors] = useState<FieldErrors>({});
  const [submitError, setSubmitError] = useState<unknown>(null);
  const [pending, setPending] = useState(false);
  const [sentTo, setSentTo] = useState<string | null>(null);

  function toggle(purpose: ConsentPurpose, value: boolean) {
    setConsents((c) => ({ ...c, [purpose]: value }));
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const found: FieldErrors = {
      full_name:
        maxLengthError(fullName, 150, "Full name") ?? (fullName.trim() ? undefined : "Enter your full name."),
      email: emailError(email),
      password: passwordError(password),
      consents:
        consents.terms_and_privacy && consents.resume_processing
          ? undefined
          : "Accept the terms and allow resume processing to create an account.",
    };
    setErrors(found);
    setSubmitError(null);
    if (hasErrors(found)) return;
    setPending(true);
    try {
      await register({
        email: email.trim(),
        password,
        full_name: fullName.trim(),
        consents: (Object.keys(consents) as ConsentPurpose[]).filter((p) => consents[p]),
      });
      setSentTo(email.trim());
    } catch (error) {
      if (isApiError(error)) {
        const fields = error.fieldErrors;
        if (error.code === "weak_password") {
          setErrors((e) => ({ ...e, password: flattenMessages(error.details).join(" ") || error.message }));
        } else if (fields.email || fields.password || fields.full_name) {
          setErrors((e) => ({
            ...e,
            email: fields.email?.join(" "),
            password: fields.password?.join(" "),
            full_name: fields.full_name?.join(" "),
          }));
        }
      }
      setSubmitError(error);
    } finally {
      setPending(false);
    }
  }

  if (sentTo) {
    return (
      <AuthCard title="Check your email" description="One more step to finish creating your account.">
        <div role="status" className="grid gap-4 text-sm">
          <p>
            If <strong className="font-medium">{sentTo}</strong> can be registered, a verification link is on
            its way. Open it to verify your address.
          </p>
          <p className="text-muted-foreground">
            The link expires in one hour. If you already have an account with this email, the message explains
            how to sign in or reset your password instead.
          </p>
          <Link href="/sign-in" className="font-medium text-primary hover:underline">
            Go to sign in
          </Link>
        </div>
      </AuthCard>
    );
  }

  return (
    <AuthCard
      title="Create your account"
      description="Start with your resume. You can verify everything before CareerPilot uses it."
      footer={
        <>
          Already have an account?{" "}
          <Link href="/sign-in" className="font-medium text-primary hover:underline">
            Sign in
          </Link>
        </>
      }
    >
      <form noValidate onSubmit={onSubmit} className="grid gap-4">
        {submitError ? (
          <Alert tone="danger" live="assertive" title="Could not create the account">
            {errorMessage(submitError)}
          </Alert>
        ) : null}
        <Field label="Full name" error={errors.full_name} required>
          {(control) => (
            <Input
              {...control}
              autoComplete="name"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
            />
          )}
        </Field>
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
        <Fieldset legend="Consent" error={errors.consents}>
          <Checkbox
            checked={consents.terms_and_privacy}
            onChange={(e) => toggle("terms_and_privacy", e.target.checked)}
            label={<>I accept the terms of service and privacy notice (required)</>}
          />
          <Checkbox
            checked={consents.resume_processing}
            onChange={(e) => toggle("resume_processing", e.target.checked)}
            label="Store and analyze the resumes I upload (required)"
            description="Needed to build your profile from your resume."
          />
          <Checkbox
            checked={consents.ai_processing}
            onChange={(e) => toggle("ai_processing", e.target.checked)}
            label="Send minimized profile data to AI providers (optional)"
            description="Used by AI features such as matching and tailoring. You can change this later in Privacy settings."
          />
        </Fieldset>
        <Button type="submit" loading={pending} className="w-full">
          Create account
        </Button>
      </form>
    </AuthCard>
  );
}
