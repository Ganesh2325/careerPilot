"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { useApplicationCommand, useDeleteApplication } from "@/hooks/applications";
import { can } from "@/lib/applications";
import type { ApplicationDetail } from "@/lib/types";

import { Button } from "../ui/button";
import { ConfirmDialog } from "./confirm-dialog";

type Kind = "reject" | "withdraw" | "delete";

const COPY: Record<Kind, { button: string; title: string; description: string }> = {
  reject: {
    button: "Decide not to apply",
    title: "Decide not to apply?",
    description: "The application moves to withdrawn.",
  },
  withdraw: {
    button: "Withdraw",
    title: "Withdraw this application?",
    description: "This records it as withdrawn in CareerPilot. It does not contact the employer.",
  },
  delete: {
    button: "Delete",
    title: "Delete this application?",
    description: "This removes the application from CareerPilot and cannot be undone.",
  },
};

export function CloseActions({ application }: { application: ApplicationDetail }) {
  const router = useRouter();
  const command = useApplicationCommand(application.id);
  const remove = useDeleteApplication();
  const [open, setOpen] = useState<Kind | null>(null);
  const kinds = (["reject", "withdraw", "delete"] as const).filter((kind) => can(application, kind));

  function close() {
    command.reset();
    remove.reset();
    setOpen(null);
  }

  function confirm(kind: Kind, reason: string | undefined) {
    if (kind === "delete") {
      remove.mutate(application.id, { onSuccess: () => router.replace("/applications") });
    } else {
      command.mutate({ type: kind, reason }, { onSuccess: close });
    }
  }

  return (
    <>
      {kinds.length ? (
        <div className="flex flex-wrap gap-2">
          {kinds.map((kind) => (
            <Button key={kind} size="sm" variant="outline" onClick={() => setOpen(kind)}>
              {COPY[kind].button}
            </Button>
          ))}
        </div>
      ) : null}
      {open ? (
        <ConfirmDialog
          title={COPY[open].title}
          description={COPY[open].description}
          confirmLabel={COPY[open].button}
          withReason={open !== "delete"}
          pending={command.isPending || remove.isPending}
          error={command.error ?? remove.error}
          onClose={close}
          onConfirm={(reason) => confirm(open, reason)}
        />
      ) : null}
    </>
  );
}
