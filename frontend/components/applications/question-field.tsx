import { CLASSIFICATION_LABELS, needsConfirmation, type AnswerDraft } from "@/lib/applications";
import { formatDateTime } from "@/lib/format";
import type { ApplicationQuestion, QuestionFieldType } from "@/lib/types";

import { Badge } from "../ui/badge";
import { Checkbox } from "../ui/checkbox";
import { Field } from "../ui/field";
import { Input } from "../ui/input";
import { Select } from "../ui/select";
import { Textarea } from "../ui/textarea";

const INPUT_TYPES: Partial<Record<QuestionFieldType, string>> = {
  email: "email",
  phone: "tel",
  url: "url",
  number: "number",
  date: "date",
};

const CHOICE_TYPES: readonly QuestionFieldType[] = ["select", "radio", "checkbox"];

/** A date or number input would blank out a saved value it cannot parse, so fall back to text. */
function inputType(type: QuestionFieldType, saved: string): string {
  if (type === "date" && saved && !/^\d{4}-\d{2}-\d{2}$/.test(saved)) return "text";
  if (type === "number" && saved && !Number.isFinite(Number(saved))) return "text";
  return INPUT_TYPES[type] ?? "text";
}

export function QuestionField({
  question: q,
  draft,
  error,
  editable,
  onChange,
}: {
  question: ApplicationQuestion;
  draft: AnswerDraft | undefined;
  error?: string;
  editable: boolean;
  onChange: (draft: AnswerDraft) => void;
}) {
  const value = draft?.text ?? q.answer.text;
  const badge = <Badge tone="neutral">{CLASSIFICATION_LABELS[q.answer.classification]}</Badge>;
  // Changing the value clears the tick: a confirmation applies to the text the user saw.
  const setText = (text: string) => onChange({ text, confirm: false });
  const options = q.options.length ? q.options : ["Yes", "No"];

  if (!editable || q.field_type === "file") {
    return (
      <div className="grid justify-items-start gap-1">
        <p className="font-medium">
          {q.label}
          {q.required ? <span className="text-danger"> *</span> : null}
        </p>
        <p className="whitespace-pre-wrap break-words">
          {q.field_type === "file" ? "Attach this file on the employer site." : q.answer.text || "No answer"}
        </p>
        {badge}
      </div>
    );
  }

  return (
    <div className="grid gap-2">
      <Field label={q.label} required={q.required} error={error}>
        {(c) =>
          q.field_type === "textarea" ? (
            <Textarea {...c} value={value} onChange={(e) => setText(e.target.value)} />
          ) : CHOICE_TYPES.includes(q.field_type) ? (
            <Select {...c} value={value} onChange={(e) => setText(e.target.value)}>
              <option value="">Choose an answer</option>
              {value && !options.includes(value) ? <option value={value}>{value}</option> : null}
              {options.map((option) => (
                <option key={option} value={option}>
                  {option}
                </option>
              ))}
            </Select>
          ) : (
            <Input
              {...c}
              type={inputType(q.field_type, q.answer.text)}
              value={value}
              onChange={(e) => setText(e.target.value)}
            />
          )
        }
      </Field>
      <div className="flex flex-wrap items-center gap-2">
        {badge}
        {q.answer.confirmed_at ? (
          <span className="text-xs text-muted-foreground">
            Confirmed {formatDateTime(q.answer.confirmed_at)}
          </span>
        ) : null}
      </div>
      {needsConfirmation(q) ? (
        <Checkbox
          label={`I confirm this answer for "${q.label}"`}
          checked={draft?.confirm ?? false}
          onChange={(e) => onChange({ ...draft, confirm: e.target.checked })}
        />
      ) : null}
    </div>
  );
}
