"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { cn } from "@/lib/cn";

const LINKS = [
  { href: "/profile", label: "Basic details" },
  { href: "/profile/review", label: "Review items" },
  { href: "/profile/preferences", label: "Preferences" },
];

/** Section navigation for the Career Profile pages (links, not ARIA tabs, because each is a route). */
export function ProfileNav() {
  const pathname = usePathname();
  return (
    <nav aria-label="Career profile sections" className="mb-6 border-b border-border">
      <ul className="flex gap-1 overflow-x-auto">
        {LINKS.map((link) => {
          const active = pathname === link.href;
          return (
            <li key={link.href}>
              <Link
                href={link.href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "-mb-px inline-flex border-b-2 px-3 py-2 text-sm font-medium whitespace-nowrap focus-visible:outline-2 focus-visible:outline-ring",
                  active
                    ? "border-primary text-foreground"
                    : "border-transparent text-muted-foreground hover:text-foreground",
                )}
              >
                {link.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
