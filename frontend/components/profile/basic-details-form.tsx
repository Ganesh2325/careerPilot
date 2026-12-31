"use client";

import { useState, type FormEvent } from "react";

import { useMe, useUpdateMe } from "@/hooks/account";
import { useProfile, useUpdateProfile } from "@/hooks/profile";
import { isApiError } from "@/lib/api/errors";
import {
  EXPERIENCE_LEVELS,
  type CandidateProfile,
  type CandidateProfileUpdate,
  type ExperienceLevel,
  type User,
} from "@/lib/types";
import {
  hasErrors,
  maxLengthError,
  parseOptionalInt,
  requiredError,
  type FieldErrors,
} from "@/lib/validation";

import { ErrorState, MutationError } from "../common/query-state";
import { Alert } from "../ui/alert";
import { Button } from "../ui/button";
import { Field } from "../ui/field";
import { Input } from "../ui/input";
import { Select } from "../ui/select";
import { Skeleton } from "../ui/skeleton";

export const EXPERIENCE_LEVEL_LABELS: Record<ExperienceLevel, string> = {
  fresher: "Fresher (under 1 year)",
  early_career: "Early career (1 to 3 years)",
  mid_level: "Mid level (3 to 7 years)",
  senior: "Senior (7+ years)",
};

function isExperienceLevel(value: string): value is ExperienceLevel {
  return (EXPERIENCE_LEVELS as readonly string[]).includes(value);
}

function Form({
  user,
  profile,
  onSaved,
  submitLabel,
}: {
  user: User;
  profile: CandidateProfile;
  onSaved?: () => void;
  submitLabel: string;
}) {
  const updateMe = useUpdateMe();
  const updateProfile = useUpdateProfile();
  const [fullName, setFullName] = useState(user.full_name);
  const [headline, setHeadline] = useState(profile.headline);
  const [location, setLocation] = useState(profile.location);
  const [phone, setPhone] = useState(profile.phone);
  const [level, setLevel] = useState<ExperienceLevel | "">(profile.experience_level);
  const [pageLimit, setPageLimit] = useState(
    profile.resume_page_limit ? String(profile.resume_page_limit) : "",
  );
  const [errors, setErrors] = useState<FieldErrors>({});
  const [saved, setSaved] = useState(false);
  const pending = updateMe.isPending || updateProfile.isPending;

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaved(false);
    const pages = parseOptionalInt(pageLimit, { min: 1, max: 4, label: "Page limit" });
    const found: FieldErrors = {
      full_name: requiredError(fullName, "Full name") ?? maxLengthError(fullName, 150, "Full name"),
      headline: requiredError(headline, "Headline") ?? maxLengthError(headline, 200, "Headline"),
      location: requiredError(location, "Location") ?? maxLengthError(location, 120, "Location"),
      phone: requiredError(phone, "Phone") ?? maxLengthError(phone, 32, "Phone"),
      experience_level: requiredError(level, "Experience level"),
      resume_page_limit: pages.error,
    };
    setErrors(found);
    if (hasErrors(found)) return;

    const patch: CandidateProfileUpdate = {};
    if (headline !== profile.headline) patch.headline = headline.trim();
    if (location !== profile.location) patch.location = location.trim();
    if (phone !== profile.phone) patch.phone = phone.trim();
    if (level !== profile.experience_level) patch.experience_level = level;
    if (pages.value !== profile.resume_page_limit) patch.resume_page_limit = pages.value;
    try {
      if (fullName.trim() !== user.full_name) await updateMe.mutateAsync({ full_name: fullName.trim() });
      if (Object.keys(patch).length) await updateProfile.mutateAsync(patch);
      setSaved(true);
      onSaved?.();
    } catch (error) {
      if (isApiError(error)) {
        const fields = error.fieldErrors;
        setErrors(Object.fromEntries(Object.entries(fields).map(([k, v]) => [k, v.join(" ")])));
      }
    }
  }

  return (
    <form noValidate onSubmit={onSubmit} className="grid gap-4">
      <MutationError error={updateMe.error ?? updateProfile.error} title="Could not save your details" />
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Full name" error={errors.full_name} required>
          {(c) => (
            <Input
              {...c}
              autoComplete="name"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
            />
          )}
        </Field>
        <Field label="Email" hint="Your sign-in email cannot be changed here.">
          {(c) => <Input {...c} value={user.email} readOnly disabled />}
        </Field>
        <Field
          label="Headline"
          required
          error={errors.headline}
          hint="For example: Backend engineer focused on payments"
          className="sm:col-span-2"
        >
          {(c) => (
            <Input {...c} value={headline} maxLength={200} onChange={(e) => setHeadline(e.target.value)} />
          )}
        </Field>
        <Field label="Location" error={errors.location} required>
          {(c) => (
            <Input
              {...c}
              autoComplete="address-level2"
              value={location}
              maxLength={120}
              onChange={(e) => setLocation(e.target.value)}
            />
          )}
        </Field>
        <Field label="Phone" error={errors.phone} required>
          {(c) => (
            <Input
              {...c}
              type="tel"
              autoComplete="tel"
              value={phone}
              maxLength={32}
              onChange={(e) => setPhone(e.target.value)}
            />
          )}
        </Field>
        <Field
          label="Experience level"
          required
          error={errors.experience_level}
          hint={
            profile.experience_level_source === "derived" && profile.experience_level_reason
              ? `Estimated from your resume: ${profile.experience_level_reason}`
              : profile.experience_level_source === "user"
                ? "Set by you. New resumes will not change it."
                : "Choosing a level stops later resumes from changing it."
          }
        >
          {(c) => (
            <Select
              {...c}
              value={level}
              onChange={(e) => {
                const value = e.target.value;
                setLevel(isExperienceLevel(value) ? value : "");
              }}
            >
              <option value="">Select your level</option>
              {EXPERIENCE_LEVELS.map((l) => (
                <option key={l} value={l}>
                  {EXPERIENCE_LEVEL_LABELS[l]}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field
          label="Resume page limit"
          error={errors.resume_page_limit}
          hint="1 to 4 pages, used when tailoring resumes."
        >
          {(c) => (
            <Input
              {...c}
              inputMode="numeric"
              value={pageLimit}
              onChange={(e) => setPageLimit(e.target.value)}
            />
          )}
        </Field>
      </div>
      {saved ? (
        <Alert tone="success" live="polite">
          Your details are saved.
        </Alert>
      ) : null}
      <div>
        <Button type="submit" loading={pending}>
          {submitLabel}
        </Button>
      </div>
    </form>
  );
}

export function BasicDetailsForm({
  onSaved,
  submitLabel = "Save details",
}: {
  onSaved?: () => void;
  submitLabel?: string;
}) {
  const me = useMe();
  const profile = useProfile();
  if (me.isPending || profile.isPending) return <Skeleton className="h-72" />;
  if (me.isError) return <ErrorState error={me.error} onRetry={() => me.refetch()} />;
  if (profile.isError) return <ErrorState error={profile.error} onRetry={() => profile.refetch()} />;
  return <Form user={me.data} profile={profile.data} onSaved={onSaved} submitLabel={submitLabel} />;
}
