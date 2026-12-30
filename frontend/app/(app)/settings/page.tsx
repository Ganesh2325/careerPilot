import type { Metadata } from "next";
import Link from "next/link";

import { PageHeader } from "@/components/common/page-header";
import { Icon, type IconName } from "@/components/ui/icons";

export const metadata: Metadata = { title: "Settings" };

const LINKS: Array<{ href: string; title: string; description: string; icon: IconName }> = [
  {
    href: "/settings/account",
    title: "Account",
    description: "Name, email verification, and sessions.",
    icon: "profile",
  },
  {
    href: "/settings/privacy",
    title: "Privacy and data",
    description: "Consents, automation permissions, data export, and account deletion.",
    icon: "shield",
  },
  {
    href: "/settings/audit-log",
    title: "Activity log",
    description: "Sign-ins, data changes, and exports on your account.",
    icon: "agents",
  },
  {
    href: "/agents/settings",
    title: "Orchestrator",
    description: "Agents, job sources, workflow limits, and AI usage and cost.",
    icon: "agents",
  },
  {
    href: "/integrations",
    title: "Integrations",
    description: "Job sources, company job boards, and AI provider status.",
    icon: "integrations",
  },
];

export default function SettingsPage() {
  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader title="Settings" />
      <ul className="grid gap-3 sm:grid-cols-2">
        {LINKS.map((link) => (
          <li key={link.href}>
            <Link
              href={link.href}
              className="flex h-full gap-4 rounded-xl border border-border bg-card p-5 hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring"
            >
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-accent text-accent-foreground">
                <Icon name={link.icon} className="h-5 w-5" />
              </span>
              <span className="grid gap-1">
                <span className="font-medium">{link.title}</span>
                <span className="text-sm text-muted-foreground">{link.description}</span>
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
