import type { ReactNode } from "react";

import { cn } from "@/lib/cn";
import { safeExternalUrl } from "@/lib/urls";

import { Icon } from "../ui/icons";

/**
 * Link to another site. Opens in a new tab with rel="noopener noreferrer". Non-http(s)
 * URLs render as plain text, so a javascript: URL from any source can never become a link.
 */
export function ExternalLink({
  href,
  children,
  className,
  showIcon = true,
}: {
  href: string | null | undefined;
  children: ReactNode;
  className?: string;
  showIcon?: boolean;
}) {
  const safe = safeExternalUrl(href);
  if (!safe) return <span className={className}>{children}</span>;
  return (
    <a
      href={safe}
      target="_blank"
      rel="noopener noreferrer"
      className={cn(
        "inline-flex items-center gap-1 text-primary underline-offset-4 hover:underline",
        className,
      )}
    >
      {children}
      {showIcon ? <Icon name="external" className="h-3.5 w-3.5" /> : null}
      <span className="sr-only"> (opens in a new tab)</span>
    </a>
  );
}
