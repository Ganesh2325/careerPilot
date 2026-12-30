"use client";

import { useState } from "react";

import { useDeleteResume } from "@/hooks/resumes";
import type { Resume } from "@/lib/types";

import { MutationError } from "../common/query-state";
import { Button } from "../ui/button";
import { Checkbox } from "../ui/checkbox";
import { Dialog } from "../ui/dialog";

export function DeleteResumeDialog({
  resume,
  open,
  onClose,
  onDeleted,
}: {
  resume: Resume;
  open: boolean;
  onClose: () => void;
  onDeleted: () => void;
}) {
  const [permanent, setPermanent] = useState(false);
  const remove = useDeleteResume();

  function close() {
    setPermanent(false);
    remove.reset();
    onClose();
  }

  return (
    <Dialog
      open={open}
      onClose={close}
      busy={remove.isPending}
      title={`Delete “${resume.title}”?`}
      description="The resume and all of its versions are removed from your workspace."
      footer={
        <>
          <Button variant="outline" onClick={close} disabled={remove.isPending}>
            Cancel
          </Button>
          <Button
            variant="danger"
            loading={remove.isPending}
            onClick={() =>
              remove.mutate(
                { id: resume.id, permanent },
                {
                  onSuccess: () => {
                    close();
                    onDeleted();
                  },
                },
              )
            }
          >
            {permanent ? "Delete permanently" : "Delete"}
          </Button>
        </>
      }
    >
      <div className="grid gap-4">
        <MutationError error={remove.error} title="Could not delete the resume" />
        <p className="text-sm text-muted-foreground">
          By default the files are kept for 30 days and then removed. Profile items you already verified stay
          in your profile.
        </p>
        <Checkbox
          checked={permanent}
          onChange={(e) => setPermanent(e.target.checked)}
          label="Delete the files now"
          description="This cannot be undone."
        />
      </div>
    </Dialog>
  );
}
