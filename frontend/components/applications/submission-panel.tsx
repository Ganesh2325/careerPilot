"use client";

import { useState, type FormEvent } from "react";

import { useApplicationCommand } from "@/hooks/applications";
import { APPLICATION_STATUS_LABELS, can, REPORTABLE_STATUSES } from "@/lib/applications";
import type { ApplicationDetail, ReportableStatus } from "@/lib/types";

import { MutationError } from "../common/query-state";
import { Alert } from "../ui/alert";
import { Button } from "../ui/button";
import { Field } from "../ui/field";
import { Input } from "../ui/input";
import { Select } from "../ui/select";
import { Section } from "./section";

function MarkSubmitted({ applicationId }: { applicationId: string }) {
  const command = useApplicationCommand(applicationId);
  const [reference, setReference] = useState("");
  return (
    <form
      className="grid gap-2"
      onSubmit={(event) => {
        event.preventDefault();
        command.mutate({ type: "markSubmitted", reference: reference.trim() || undefined });
      }}
    >
      <p>
        CareerPilot does not submit applications for you. Submit on the employer&apos;s site, then record it
        here.
      </p>
      <Field
        label="Confirmation reference"
        hint="Without a reference, the application is recorded as submission unconfirmed."
      >
        {(c) => <Input {...c} value={reference} onChange={(e) => setReference(e.target.value)} />}
      </Field>
      <Button type="submit" className="justify-self-start" loading={command.isPending}>
        I submitted it on the employer site
      </Button>
      <MutationError error={command.error} title="Could not record the submission" />
    </form>
  );
}

function StatusForm({ application }: { application: ApplicationDetail }) {
  const command = useApplicationCommand(application.id);
  const [status, setStatus] = useState<ReportableStatus | "">("");
  const [note, setNote] = useState("");

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!status) return;
    command.mutate(
      { type: "status", status, note: note.trim() || undefined },
      {
        onSuccess: () => {
          setStatus("");
          setNote("");
        },
      },
    );
  }

  return (
    <form onSubmit={onSubmit} className="grid gap-2">
      <Field label="New status" required>
        {(c) => (
          <Select {...c} value={status} onChange={(e) => setStatus(e.target.value as ReportableStatus | "")}>
            <option value="">Choose a status</option>
            {REPORTABLE_STATUSES.filter((s) => s !== application.status).map((s) => (
              <option key={s} value={s}>
                {APPLICATION_STATUS_LABELS[s]}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field label="Note">
        {(c) => <Input {...c} value={note} onChange={(e) => setNote(e.target.value)} />}
      </Field>
      <Button
        type="submit"
        variant="outline"
        className="justify-self-start"
        disabled={!status}
        loading={command.isPending}
      >
        Update status
      </Button>
      <MutationError error={command.error} title="Could not update the status" />
    </form>
  );
}

export function SubmissionPanel({ application }: { application: ApplicationDetail }) {
  const mark = can(application, "mark_submitted");
  const update = can(application, "update_status");
  const unconfirmed = application.status === "submission_unconfirmed";
  if (!mark && !update && !unconfirmed) return null;
  return (
    <Section title="Submission and progress">
      {unconfirmed ? (
        <Alert tone="warning" title="Submission unconfirmed">
          You reported submitting this application, but no confirmation reference was recorded.
        </Alert>
      ) : null}
      {mark ? <MarkSubmitted applicationId={application.id} /> : null}
      {update ? <StatusForm application={application} /> : null}
    </Section>
  );
}
