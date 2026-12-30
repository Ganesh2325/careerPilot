"use client";

import { useRouter } from "next/navigation";
import { useId, useState, type FormEvent } from "react";

import { useCreateManualJob } from "@/hooks/jobs";
import { isApiError } from "@/lib/api/errors";
import { WORK_MODE_LABELS } from "@/lib/format";
import type { JobWorkMode, ManualJobInput } from "@/lib/types";
import {
  dateInputToIso,
  hasErrors,
  httpUrlError,
  maxLengthError,
  requiredError,
  todayInputValue,
  type FieldErrors,
} from "@/lib/validation";

import { MutationError } from "../common/query-state";
import { Button } from "../ui/button";
import { Dialog } from "../ui/dialog";
import { Field } from "../ui/field";
import { Input } from "../ui/input";
import { Select } from "../ui/select";
import { Textarea } from "../ui/textarea";

const MODES: JobWorkMode[] = ["unknown", "remote", "hybrid", "onsite"];

function isWorkMode(value: string): value is JobWorkMode {
  return (MODES as string[]).includes(value);
}

export function ManualJobDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const formId = useId();
  const router = useRouter();
  const create = useCreateManualJob();
  const [values, setValues] = useState({
    title: "",
    company_name: "",
    location_text: "",
    description_text: "",
    apply_url: "",
    posted_at: "",
  });
  const [workMode, setWorkMode] = useState<JobWorkMode>("unknown");
  const [errors, setErrors] = useState<FieldErrors>({});
  const set = (key: keyof typeof values, value: string) => setValues((v) => ({ ...v, [key]: value }));

  function close() {
    create.reset();
    setErrors({});
    onClose();
  }

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const found: FieldErrors = {
      title: requiredError(values.title, "Job title") ?? maxLengthError(values.title, 300, "Job title"),
      company_name:
        requiredError(values.company_name, "Company") ?? maxLengthError(values.company_name, 200, "Company"),
      location_text: maxLengthError(values.location_text, 200, "Location"),
      description_text: requiredError(values.description_text, "Description"),
      apply_url: httpUrlError(values.apply_url),
      posted_at:
        values.posted_at && (!dateInputToIso(values.posted_at) || values.posted_at > todayInputValue())
          ? "Use a date that is not in the future."
          : undefined,
    };
    setErrors(found);
    if (hasErrors(found)) return;
    const body: ManualJobInput = {
      title: values.title.trim(),
      company_name: values.company_name.trim(),
      description_text: values.description_text.trim(),
      work_mode: workMode,
    };
    if (values.location_text.trim()) body.location_text = values.location_text.trim();
    if (values.apply_url.trim()) body.apply_url = values.apply_url.trim();
    const postedAt = values.posted_at ? dateInputToIso(values.posted_at) : null;
    if (postedAt) body.posted_at = postedAt;
    create.mutate(body, {
      onSuccess: (job) => {
        close();
        router.push(`/jobs/${encodeURIComponent(job.id)}`);
      },
      onError: (error) => {
        if (isApiError(error))
          setErrors(Object.fromEntries(Object.entries(error.fieldErrors).map(([k, v]) => [k, v.join(" ")])));
      },
    });
  }

  return (
    <Dialog
      open={open}
      onClose={close}
      busy={create.isPending}
      size="lg"
      title="Add a job manually"
      description="For roles you found elsewhere, like a referral or a newsletter."
      footer={
        <>
          <Button variant="outline" onClick={close} disabled={create.isPending}>
            Cancel
          </Button>
          <Button type="submit" form={formId} loading={create.isPending}>
            Add job
          </Button>
        </>
      }
    >
      <form id={formId} noValidate onSubmit={onSubmit} className="grid gap-4 sm:grid-cols-2">
        <div className="sm:col-span-2">
          <MutationError error={create.error} title="Could not add the job" />
        </div>
        <Field label="Job title" error={errors.title} required>
          {(c) => <Input {...c} value={values.title} onChange={(e) => set("title", e.target.value)} />}
        </Field>
        <Field label="Company" error={errors.company_name} required>
          {(c) => (
            <Input {...c} value={values.company_name} onChange={(e) => set("company_name", e.target.value)} />
          )}
        </Field>
        <Field label="Location" error={errors.location_text} optionalLabel>
          {(c) => (
            <Input
              {...c}
              value={values.location_text}
              onChange={(e) => set("location_text", e.target.value)}
            />
          )}
        </Field>
        <Field label="Work mode" error={errors.work_mode}>
          {(c) => (
            <Select
              {...c}
              value={workMode}
              onChange={(e) => isWorkMode(e.target.value) && setWorkMode(e.target.value)}
            >
              {MODES.map((m) => (
                <option key={m} value={m}>
                  {WORK_MODE_LABELS[m]}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Application URL" error={errors.apply_url} optionalLabel>
          {(c) => (
            <Input
              {...c}
              type="url"
              placeholder="https://"
              value={values.apply_url}
              onChange={(e) => set("apply_url", e.target.value)}
            />
          )}
        </Field>
        <Field
          label="Posting date"
          error={errors.posted_at}
          optionalLabel
          hint="Leave empty if you do not know it."
        >
          {(c) => (
            <Input
              {...c}
              type="date"
              value={values.posted_at}
              onChange={(e) => set("posted_at", e.target.value)}
            />
          )}
        </Field>
        <Field label="Description" error={errors.description_text} required className="sm:col-span-2">
          {(c) => (
            <Textarea
              {...c}
              rows={8}
              value={values.description_text}
              onChange={(e) => set("description_text", e.target.value)}
            />
          )}
        </Field>
      </form>
    </Dialog>
  );
}
