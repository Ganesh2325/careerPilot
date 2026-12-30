import type { ComponentProps } from "react";

import { cn } from "@/lib/cn";

export const controlClasses =
  "w-full rounded-lg border border-input bg-background px-3 text-sm text-foreground shadow-xs placeholder:text-muted-foreground/80 motion-safe:transition-colors focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring disabled:cursor-not-allowed disabled:opacity-60 aria-[invalid=true]:border-danger";

export function Input({ className, ...props }: ComponentProps<"input">) {
  return <input className={cn(controlClasses, "h-10", className)} {...props} />;
}
