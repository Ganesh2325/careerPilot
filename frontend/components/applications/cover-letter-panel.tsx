"use client";

import { useState } from "react";

import { useApplicationCommand } from "@/hooks/applications";
import { exportCoverLetter } from "@/lib/api/applications";
import { checksFor, letterParagraphs } from "@/lib/application-review";
import { can } from "@/lib/applications";
import { humanize } from "@/lib/format";
import type { ApplicationDetail, CoverLetterLength, CoverLetterTone } from "@/lib/types";

import { MutationError } from "../common/query-state";
import { ExportButtons } from "../resumes/export-buttons";
import { Alert } from "../ui/alert";
import { Button } from "../ui/button";
import { Field } from "../ui/field";
import { Select } from "../ui/select";
import { Textarea } from "../ui/textarea";
import { CheckList } from "./check-list";
import { Section, TextList } from "./section";

const TONES: readonly CoverLetterTone[] = ["professional", "enthusiastic", "direct"];
const LENGTHS: readonly CoverLetterLength[] = ["short", "standard"];

/** The letter laid out as a page. Text is rendered as React text, never HTML. */
function LetterPreview({ text }: { text: string }) {
  return (
    <article
      aria-label="Cover letter preview"
      className="grid max-h-[32rem] content-start gap-3 overflow-auto rounded-sm bg-white p-5 font-serif leading-relaxed text-zinc-900 shadow-md ring-1 ring-black/10 [color-scheme:light]"
      tabIndex={0}
    >
      {letterParagraphs(text).map((paragraph, index) => (
        <p key={index} className="whitespace-pre-wrap break-words">
          {paragraph}
        </p>
      ))}
    </article>
  );
}

export function CoverLetterPanel({
  application,
  draft,
  onDraftChange,
}: {
  application: ApplicationDetail;
  /** Unsaved text, or null when the saved letter is shown. */
  draft: string | null;
  onDraftChange: (draft: string | null) => void;
}) {
  const command = useApplicationCommand(application.id);
  const letter = application.cover_letter;
  const editable = can(application, "edit_cover_letter");
  const [tone, setTone] = useState<CoverLetterTone>(letter?.tone ?? "professional");
  const [length, setLength] = useState<CoverLetterLength>(letter?.length ?? "standard");
  const text = draft ?? letter?.text ?? "";
  const dirty = draft !== null && draft !== (letter?.text ?? "");
  const pending = command.isPending ? command.variables?.type : null;

  return (
    <Section title="Cover letter">
      {letter ? (
        <p className="text-muted-foreground">
          Version {letter.version} · {humanize(letter.tone)} · {humanize(letter.length)} ·{" "}
          {letter.source === "user" ? "Edited by you" : "Generated draft"}
        </p>
      ) : (
        <p className="text-muted-foreground">No cover letter yet.</p>
      )}
      {letter && !letter.quality_passed ? (
        <Alert tone="warning" title="Factuality check did not pass">
          Review the findings below before approving.
        </Alert>
      ) : null}
      <TextList title="Factuality findings" items={letter?.findings ?? []} />
      <CheckList checks={checksFor(application, "cover_letter")} label="Cover letter checks" />
      {editable ? (
        <>
          <div className="grid items-start gap-3 xl:grid-cols-2">
            <Field label="Letter text">
              {(c) => (
                <Textarea {...c} rows={14} value={text} onChange={(e) => onDraftChange(e.target.value)} />
              )}
            </Field>
            {text.trim() ? (
              <div className="grid min-w-0 gap-1.5">
                <p className="text-sm font-medium">{dirty ? "Preview of unsaved text" : "Preview"}</p>
                <LetterPreview text={text} />
              </div>
            ) : null}
          </div>
          <div className="flex flex-wrap gap-2">
            <Button
              size="sm"
              disabled={!dirty || !text.trim() || command.isPending}
              loading={pending === "editCoverLetter"}
              onClick={() =>
                command.mutate({ type: "editCoverLetter", text }, { onSuccess: () => onDraftChange(null) })
              }
            >
              Save letter
            </Button>
            {dirty ? (
              <Button size="sm" variant="ghost" onClick={() => onDraftChange(null)}>
                Discard changes
              </Button>
            ) : null}
          </div>
          <div className="flex flex-wrap items-end gap-3">
            <Field label="Tone">
              {(c) => (
                <Select {...c} value={tone} onChange={(e) => setTone(e.target.value as CoverLetterTone)}>
                  {TONES.map((t) => (
                    <option key={t} value={t}>
                      {humanize(t)}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Field label="Length">
              {(c) => (
                <Select
                  {...c}
                  value={length}
                  onChange={(e) => setLength(e.target.value as CoverLetterLength)}
                >
                  {LENGTHS.map((l) => (
                    <option key={l} value={l}>
                      {humanize(l)}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Button
              variant="outline"
              disabled={dirty || command.isPending}
              loading={pending === "regenerate"}
              onClick={() =>
                command.mutate(
                  { type: "regenerate", options: { tone, length } },
                  { onSuccess: () => onDraftChange(null) },
                )
              }
            >
              Regenerate
            </Button>
          </div>
          {dirty ? <p className="text-xs text-muted-foreground">Save or discard changes first.</p> : null}
        </>
      ) : letter ? (
        <LetterPreview text={letter.text} />
      ) : null}
      <MutationError error={command.error} title="Could not update the cover letter" />
      {letter ? (
        <ExportButtons
          fetchFile={(format) => exportCoverLetter(application.id, format)}
          fileLabel={`cover letter ${application.company_name}`}
          disabled={dirty}
          disabledReason="Save your changes before exporting."
        />
      ) : null}
    </Section>
  );
}
