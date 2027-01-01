"use client";

import { useState, type FormEvent } from "react";

import { useApplicationCommand } from "@/hooks/applications";
import { fromDateInput, toDateInput } from "@/lib/applications";
import type { ApplicationDetail } from "@/lib/types";

import { MutationError } from "../common/query-state";
import { Button } from "../ui/button";
import { Field } from "../ui/field";
import { Input } from "../ui/input";
import { Textarea } from "../ui/textarea";
import { Section } from "./section";

export function NotesPanel({ application: a }: { application: ApplicationDetail }) {
  const command = useApplicationCommand(a.id);
  const [notes, setNotes] = useState<string | null>(null);
  const [date, setDate] = useState<string | null>(null);
  const savedDate = toDateInput(a.next_followup_at);
  const notesChanged = notes !== null && notes !== a.user_notes;
  const dateChanged = date !== null && date !== savedDate;

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    command.mutate(
      {
        type: "notes",
        body: {
          ...(notesChanged ? { user_notes: notes } : {}),
          ...(dateChanged ? { next_followup_at: fromDateInput(date) } : {}),
        },
      },
      {
        onSuccess: () => {
          setNotes(null);
          setDate(null);
        },
      },
    );
  }

  return (
    <Section title="Notes and follow-up">
      <form onSubmit={onSubmit} className="grid gap-3">
        <Field label="Notes">
          {(c) => (
            <Textarea {...c} value={notes ?? a.user_notes} onChange={(e) => setNotes(e.target.value)} />
          )}
        </Field>
        <Field label="Follow-up date">
          {(c) => (
            <Input {...c} type="date" value={date ?? savedDate} onChange={(e) => setDate(e.target.value)} />
          )}
        </Field>
        <Button
          type="submit"
          variant="outline"
          size="sm"
          className="justify-self-start"
          disabled={!notesChanged && !dateChanged}
          loading={command.isPending}
        >
          Save notes
        </Button>
        <MutationError error={command.error} title="Could not save" />
      </form>
    </Section>
  );
}
