"use client";

import Link from "next/link";
import { useId, useState, type FormEvent } from "react";

import { isApiError } from "@/lib/api/errors";
import { PAGE_LIMIT_OPTIONS, PAGE_SIZE_LABELS, parsePageLimit } from "@/lib/generation";
import { PAGE_SIZES, type PageSize } from "@/lib/types";

import { MutationError } from "../common/query-state";
import { Alert } from "../ui/alert";
import { Button, buttonClasses } from "../ui/button";
import { Select } from "../ui/select";

export interface TailorChoice {
  page_limit?: number;
  page_size?: PageSize;
}

/**
 * Page limit (1-4) and page size for a tailoring request. With `allowDefault`, "Profile default"
 * leaves the value out so the server uses the profile's resume_page_limit and its default size.
 */
export function TailorOptionsForm({
  initialPageLimit,
  initialPageSize,
  allowDefault = false,
  submitLabel,
  pending,
  disabled = false,
  onSubmit,
}: {
  initialPageLimit: number | null;
  initialPageSize: PageSize | null;
  allowDefault?: boolean;
  submitLabel: string;
  pending: boolean;
  disabled?: boolean;
  onSubmit: (choice: TailorChoice) => void;
}) {
  const id = useId();
  const [pageLimit, setPageLimit] = useState(initialPageLimit ? String(initialPageLimit) : "");
  const [pageSize, setPageSize] = useState<PageSize | "">(initialPageSize ?? "");
  const [error, setError] = useState<string | null>(null);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const parsed = parsePageLimit(pageLimit);
    if (parsed.error) {
      setError(parsed.error);
      return;
    }
    setError(null);
    const choice: TailorChoice = {};
    if (parsed.value !== null) choice.page_limit = parsed.value;
    if (pageSize) choice.page_size = pageSize;
    onSubmit(choice);
  }

  return (
    <form noValidate onSubmit={submit} className="flex flex-wrap items-end gap-3">
      <div className="grid gap-1.5">
        <label htmlFor={`${id}-pages`} className="text-sm font-medium">
          Page limit
        </label>
        <Select
          id={`${id}-pages`}
          className="h-9 w-auto"
          value={pageLimit}
          disabled={pending || disabled}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? `${id}-error` : undefined}
          onChange={(e) => setPageLimit(e.target.value)}
        >
          {allowDefault || !initialPageLimit ? <option value="">Profile default</option> : null}
          {PAGE_LIMIT_OPTIONS.map((n) => (
            <option key={n} value={String(n)}>
              {n} page{n === 1 ? "" : "s"}
            </option>
          ))}
        </Select>
      </div>
      <div className="grid gap-1.5">
        <label htmlFor={`${id}-size`} className="text-sm font-medium">
          Page size
        </label>
        <Select
          id={`${id}-size`}
          className="h-9 w-auto"
          value={pageSize}
          disabled={pending || disabled}
          onChange={(e) => {
            const value = e.target.value;
            setPageSize((PAGE_SIZES as readonly string[]).includes(value) ? (value as PageSize) : "");
          }}
        >
          {allowDefault || !initialPageSize ? <option value="">Default</option> : null}
          {PAGE_SIZES.map((size) => (
            <option key={size} value={size}>
              {PAGE_SIZE_LABELS[size]}
            </option>
          ))}
        </Select>
      </div>
      <Button type="submit" size="sm" className="h-9" loading={pending} disabled={disabled}>
        {submitLabel}
      </Button>
      {error ? (
        <p id={`${id}-error`} className="basis-full text-xs font-medium text-danger">
          {error}
        </p>
      ) : null}
    </form>
  );
}

/** Tailoring errors with the next step: verify email (403) or verify profile items (422). */
export function TailorError({ error }: { error: unknown }) {
  if (!error) return null;
  if (isApiError(error) && error.code === "email_not_verified") {
    return (
      <Alert tone="warning" title="Verify your email first" live="assertive">
        Tailoring needs a verified email address. Use the link in the verification email, or resend it from
        the banner at the top of the page.
      </Alert>
    );
  }
  if (isApiError(error) && error.code === "no_verified_facts") {
    return (
      <Alert
        tone="warning"
        title="No verified profile items"
        live="assertive"
        action={
          <Link href="/profile/review" className={buttonClasses("outline", "sm")}>
            Review profile items
          </Link>
        }
      >
        Tailored resumes use only items you verified. Verify at least a few items in your profile first.
      </Alert>
    );
  }
  return <MutationError error={error} title="Could not tailor the resume" />;
}
