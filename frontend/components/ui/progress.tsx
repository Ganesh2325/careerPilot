import { cn } from "@/lib/cn";

export function Progress({
  value,
  label,
  className,
}: {
  /** 0-100, or null for an indeterminate bar. */
  value: number | null;
  label: string;
  className?: string;
}) {
  const clamped = value === null ? null : Math.min(100, Math.max(0, value));
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={clamped ?? undefined}
      className={cn("h-2 w-full overflow-hidden rounded-full bg-muted", className)}
    >
      <div
        className={cn(
          "h-full rounded-full bg-primary motion-safe:transition-[width] motion-safe:duration-500",
          clamped === null && "w-1/3 motion-safe:animate-pulse",
        )}
        style={clamped === null ? undefined : { width: `${clamped}%` }}
      />
    </div>
  );
}
