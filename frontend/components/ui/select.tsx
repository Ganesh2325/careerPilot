import type { ComponentProps } from "react";

import { cn } from "@/lib/cn";

import { controlClasses } from "./input";

/** Native <select>: keyboard, screen reader and mobile behavior come from the platform. */
export function Select({ className, children, ...props }: ComponentProps<"select">) {
  return (
    <select className={cn(controlClasses, "h-10 appearance-auto pr-8", className)} {...props}>
      {children}
    </select>
  );
}
