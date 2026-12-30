"use client";

import Link from "next/link";
import { useEffect, useRef } from "react";

import { cn } from "@/lib/cn";
import { isNavItemActive, NAV_ITEMS } from "@/lib/navigation";

import { Icon } from "../ui/icons";

export function Sidebar({ pathname, autoFocus = false }: { pathname: string; autoFocus?: boolean }) {
  const firstLink = useRef<HTMLAnchorElement>(null);
  useEffect(() => {
    if (autoFocus) firstLink.current?.focus();
  }, [autoFocus]);

  return (
    <nav aria-label="Main" className="flex-1 overflow-y-auto px-3 pb-6">
      <ul className="grid gap-0.5">
        {NAV_ITEMS.map((item, index) => {
          const active = isNavItemActive(item, pathname);
          return (
            <li key={item.href}>
              <Link
                ref={index === 0 ? firstLink : undefined}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "group flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium motion-safe:transition-colors",
                  "focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring",
                  active
                    ? "bg-accent text-accent-foreground"
                    : "text-muted-foreground hover:bg-muted hover:text-foreground",
                )}
              >
                <Icon name={item.icon} className="h-[18px] w-[18px]" />
                <span className="flex-1 truncate">{item.label}</span>
                {item.phase ? (
                  <span className="rounded-full border border-border px-1.5 text-[11px] font-medium text-muted-foreground">
                    <span className="sr-only">Coming in </span>Phase {item.phase}
                  </span>
                ) : null}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
