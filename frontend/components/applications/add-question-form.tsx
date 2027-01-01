"use client";

import { useState, type FormEvent } from "react";

import { useApplicationCommand } from "@/hooks/applications";
import { humanize } from "@/lib/format";
import type { QuestionFieldType } from "@/lib/types";

import { MutationError } from "../common/query-state";
import { Button } from "../ui/button";
import { Checkbox } from "../ui/checkbox";
import { Field } from "../ui/field";
import { Input } from "../ui/input";
import { Select } from "../ui/select";
import { Textarea } from "../ui/textarea";

const TYPES: readonly QuestionFieldType[] = [
  "text",
  "textarea",
  "email",
  "phone",
  "url",
  "number",
  "date",
  "select",
  "radio",
  "checkbox",
  "file",
];

export function AddQuestionForm({ applicationId }: { applicationId: string }) {
  const command = useApplicationCommand(applicationId);
  const [label, setLabel] = useState("");
  const [type, setType] = useState<QuestionFieldType>("text");
  const [required, setRequired] = useState(false);
  const [options, setOptions] = useState("");
  const hasOptions = type === "select" || type === "radio" || type === "checkbox";
  const optionList = options
    .split("\n")
    .map((o) => o.trim())
    .filter(Boolean);
  const missingOptions = (type === "select" || type === "radio") && optionList.length === 0;

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!label.trim() || missingOptions) return;
    command.mutate(
      {
        type: "addQuestion",
        question: {
          label: label.trim(),
          field_type: type,
          required,
          ...(hasOptions && optionList.length ? { options: optionList } : {}),
        },
      },
      {
        onSuccess: () => {
          setLabel("");
          setOptions("");
          setRequired(false);
        },
      },
    );
  }

  return (
    <details>
      <summary className="cursor-pointer font-medium">Add a question from the employer&apos;s form</summary>
      <form onSubmit={onSubmit} className="mt-3 grid gap-3">
        <Field label="Question" required>
          {(c) => <Input {...c} value={label} onChange={(e) => setLabel(e.target.value)} />}
        </Field>
        <Field label="Field type" required>
          {(c) => (
            <Select {...c} value={type} onChange={(e) => setType(e.target.value as QuestionFieldType)}>
              {TYPES.map((t) => (
                <option key={t} value={t}>
                  {humanize(t)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        {hasOptions ? (
          <Field label="Choices" required={type !== "checkbox"} hint="One per line.">
            {(c) => <Textarea {...c} rows={3} value={options} onChange={(e) => setOptions(e.target.value)} />}
          </Field>
        ) : null}
        <Checkbox
          label="The employer requires an answer"
          checked={required}
          onChange={(e) => setRequired(e.target.checked)}
        />
        <MutationError error={command.error} title="Could not add the question" />
        <Button
          type="submit"
          size="sm"
          variant="outline"
          className="justify-self-start"
          loading={command.isPending}
          disabled={!label.trim() || missingOptions}
        >
          Add question
        </Button>
      </form>
    </details>
  );
}
