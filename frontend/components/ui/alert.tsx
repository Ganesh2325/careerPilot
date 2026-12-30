import type { ReactNode } from "react";

import { cn } from "@/lib/cn";
import type { Tone } from "@/lib/format";

const TONES: Record<Tone, string> = {
  neutral: "border-border bg-muted text-foreground",
  info: "border-info/30 bg-info-soft text-foreground",
  success: "border-success/30 bg-success-soft text-foreground",
  warning: "border-warning/35 bg-warning-soft text-foreground",
  danger: "border-danger/30 bg-danger-soft text-foreground",
};

const TITLE_TONES: Record<Tone, string> = {
  neutral: "text-foreground",
  info: "text-info",
  success: "text-success",
  warning: "text-warning",
  danger: "text-danger",
};

export function Alert({
  tone = "info",
  title,
  children,
  action,
  className,
  live,
}: {
  tone?: Tone;
  title?: ReactNode;
  children?: ReactNode;
  action?: ReactNode;
  className?: string;
  /** "assertive" for errors that need attention now; "polite" for status updates. */
  live?: "polite" | "assertive";
}) {
  const role = live === "assertive" ? "alert" : live === "polite" ? "status" : undefined;
  return (
    <div
      role={role}
      className={cn(
        "flex flex-col gap-3 rounded-lg border p-4 text-sm sm:flex-row sm:items-start",
        TONES[tone],
        className,
      )}
    >
      <div className="grid flex-1 gap-1">
        {title ? <p className={cn("font-semibold", TITLE_TONES[tone])}>{title}</p> : null}
        {children ? <div className="text-foreground/90">{children}</div> : null}
      </div>
      {action ? <div className="shrink-0">{action}</div> : null}
    </div>
  );
}
