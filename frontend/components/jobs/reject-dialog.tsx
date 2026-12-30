"use client";

import { useState } from "react";

import { maxLengthError } from "@/lib/validation";

import { MutationError } from "../common/query-state";
import { Button } from "../ui/button";
import { Dialog } from "../ui/dialog";
import { Field } from "../ui/field";
import { Textarea } from "../ui/textarea";

export function RejectDialog({
  open,
  jobTitle,
  onClose,
  onConfirm,
  pending,
  error,
}: {
  open: boolean;
  jobTitle: string;
  onClose: () => void;
  onConfirm: (reason: string | undefined) => void;
  pending: boolean;
  error: unknown;
}) {
  const [reason, setReason] = useState("");
  const tooLong = maxLengthError(reason, 500, "Reason");
  return (
    <Dialog
      open={open}
      onClose={onClose}
      busy={pending}
      size="sm"
      title="Not interested?"
      description={`“${jobTitle}” moves out of your results. You can restore it later.`}
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={pending}>
            Cancel
          </Button>
          <Button
            variant="danger"
            loading={pending}
            disabled={Boolean(tooLong)}
            onClick={() => onConfirm(reason.trim() || undefined)}
          >
            Reject job
          </Button>
        </>
      }
    >
      <div className="grid gap-3">
        <MutationError error={error} title="Could not reject the job" />
        <Field
          label="Reason"
          optionalLabel
          error={tooLong}
          hint="Helps CareerPilot learn what to skip in later phases."
        >
          {(c) => <Textarea {...c} rows={3} value={reason} onChange={(e) => setReason(e.target.value)} />}
        </Field>
      </div>
    </Dialog>
  );
}
