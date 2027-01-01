"use client";

import { useState, type FormEvent } from "react";

import { useApplicationCommand } from "@/hooks/applications";
import { checksFor } from "@/lib/application-review";
import { buildAnswers, can, type AnswerDraft } from "@/lib/applications";
import type { ApplicationDetail } from "@/lib/types";

import { MutationError } from "../common/query-state";
import { Button } from "../ui/button";
import { AddQuestionForm } from "./add-question-form";
import { CheckList } from "./check-list";
import { QuestionField } from "./question-field";
import { Section } from "./section";

export type AnswerDrafts = Record<string, AnswerDraft | undefined>;

export function QuestionsPanel({
  application,
  drafts,
  onDraftsChange,
}: {
  application: ApplicationDetail;
  drafts: AnswerDrafts;
  onDraftsChange: (drafts: AnswerDrafts) => void;
}) {
  const save = useApplicationCommand(application.id);
  const remove = useApplicationCommand(application.id);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const editable = can(application, "edit_answers");
  const questions = [...application.questions].sort((a, b) => a.order - b.order);
  const pendingChanges = buildAnswers(questions, drafts);
  const dirty = pendingChanges.answers.length > 0 || Object.keys(pendingChanges.errors).length > 0;

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setErrors(pendingChanges.errors);
    if (Object.keys(pendingChanges.errors).length || !pendingChanges.answers.length) return;
    save.mutate(
      { type: "answers", answers: pendingChanges.answers },
      { onSuccess: () => onDraftsChange({}) },
    );
  }

  return (
    <Section title="Questions and answers">
      <CheckList checks={checksFor(application, "answers")} label="Answer checks" />
      {questions.length === 0 ? <p className="text-muted-foreground">No questions yet.</p> : null}
      <form noValidate onSubmit={onSubmit} className="grid gap-4">
        {questions.map((q) => (
          <div key={q.id} className="grid gap-2 border-b border-border pb-4">
            <QuestionField
              question={q}
              draft={drafts[q.id]}
              error={errors[q.id]}
              editable={editable}
              onChange={(draft) => {
                onDraftsChange({ ...drafts, [q.id]: draft });
                setErrors((current) => ({ ...current, [q.id]: "" }));
              }}
            />
            {/* The contract has no "user added" flag; the server rejects deleting built-in questions. */}
            {editable && q.key.startsWith("user_") ? (
              <Button
                size="sm"
                variant="ghost"
                className="justify-self-start"
                disabled={remove.isPending}
                onClick={() => remove.mutate({ type: "deleteQuestion", questionId: q.id })}
              >
                Delete question<span className="sr-only">: {q.label}</span>
              </Button>
            ) : null}
          </div>
        ))}
        {editable && questions.length ? (
          <Button
            type="submit"
            size="sm"
            className="justify-self-start"
            disabled={!dirty}
            loading={save.isPending}
          >
            Save answers
          </Button>
        ) : null}
      </form>
      <MutationError error={save.error} title="Could not save your answers" />
      <MutationError error={remove.error} title="Could not delete the question" />
      {editable ? <AddQuestionForm applicationId={application.id} /> : null}
    </Section>
  );
}
