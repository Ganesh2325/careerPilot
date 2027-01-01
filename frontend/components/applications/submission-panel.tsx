"use client";

import { useState, type FormEvent } from "react";

import { useApplicationCommand } from "@/hooks/applications";
import { APPLICATION_STATUS_LABELS, can, REPORTABLE_STATUSES } from "@/lib/applications";
import type { ApplicationDetail, ReportableStatus } from "@/lib/types";

import { Alert } from "../ui/alert";
import { Button } from "../ui/button";
import { Checkbox } from "../ui/checkbox";
import { Field } from "../ui/field";
import { Input } from "../ui/input";
import { Select } from "../ui/select";
import { CommandError } from "./command-error";
import { Section } from "./section";

type Command = ReturnType<typeof useApplicationCommand>;

function MarkSubmitted({ command }: { command: Command }) {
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
    </form>
  );
}

function PastSubmission({ command }: { command: Command }) {
  const [open, setOpen] = useState(false);
  const [reference, setReference] = useState("");
  const [confirmed, setConfirmed] = useState(false);

  if (!open) {
    return (
      <Button variant="outline" className="justify-self-start" onClick={() => setOpen(true)}>
        I had already submitted this
      </Button>
    );
  }
  return (
    <form
      aria-label="Record an earlier submission"
      className="grid gap-2 rounded-lg border border-border p-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (!confirmed) return;
        command.mutate({
          type: "markSubmitted",
          reference: reference.trim() || undefined,
          alreadySubmitted: true,
        });
      }}
    >
      <h3 className="font-medium">Record an earlier submission</h3>
      <p>
        Use this only to record something you did earlier on the employer&apos;s site. It is not approval to
        submit now, and CareerPilot sends nothing to the employer.
      </p>
      <Field
        label="Earlier confirmation reference"
        hint="It counts as confirmed only with a confirmation reference. Without one, it is recorded as submission unconfirmed."
      >
        {(c) => <Input {...c} value={reference} onChange={(e) => setReference(e.target.value)} />}
      </Field>
      <Checkbox
        label="I already submitted this application myself"
        checked={confirmed}
        onChange={(e) => setConfirmed(e.target.checked)}
      />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={!confirmed} loading={command.isPending}>
          Record my earlier submission
        </Button>
        <Button
          variant="ghost"
          disabled={command.isPending}
          onClick={() => {
            setOpen(false);
            setConfirmed(false);
          }}
        >
          Cancel
        </Button>
      </div>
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
      <CommandError error={command.error} title="Could not update the status" />
    </form>
  );
}

export function SubmissionPanel({ application }: { application: ApplicationDetail }) {
  const mark = can(application, "mark_submitted");
  const update = can(application, "update_status");
  const past = can(application, "report_past_submission");
  const unconfirmed = application.status === "submission_unconfirmed";
  // Held here so that an error stays visible when a refetch removes the form that caused it.
  const record = useApplicationCommand(application.id);
  if (!mark && !update && !past && !unconfirmed && !record.error) return null;
  return (
    <Section title="Submission and progress">
      {unconfirmed ? (
        <Alert tone="warning" title="Submission unconfirmed">
          You reported submitting this application, but no confirmation reference was recorded.
        </Alert>
      ) : null}
      {mark ? <MarkSubmitted command={record} /> : null}
      {past ? <PastSubmission command={record} /> : null}
      <CommandError error={record.error} title="Could not record the submission" />
      {update ? <StatusForm application={application} /> : null}
    </Section>
  );
}
