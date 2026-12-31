// Sidebar items and the screens that are not built yet.
export type NavIcon =
  | "dashboard"
  | "assistant"
  | "jobs"
  | "applications"
  | "resume"
  | "profile"
  | "companies"
  | "outreach"
  | "interviews"
  | "agents"
  | "integrations"
  | "settings";

export interface NavItem {
  label: string;
  href: string;
  icon: NavIcon;
  /** Set when the screen is not built yet; the route shows the "coming soon" page. */
  soon?: boolean;
}

export const NAV_ITEMS: readonly NavItem[] = [
  { label: "Dashboard", href: "/dashboard", icon: "dashboard" },
  { label: "AI Job Assistant", href: "/assistant", icon: "assistant" },
  { label: "Discover Jobs", href: "/jobs", icon: "jobs" },
  { label: "My Applications", href: "/applications", icon: "applications", soon: true },
  { label: "Resume Studio", href: "/resumes", icon: "resume" },
  { label: "Career Profile", href: "/profile", icon: "profile" },
  { label: "Company Intelligence", href: "/companies", icon: "companies", soon: true },
  { label: "Recruiter Outreach", href: "/outreach", icon: "outreach", soon: true },
  { label: "Interview Preparation", href: "/interviews", icon: "interviews", soon: true },
  { label: "Agent Activity", href: "/agents", icon: "agents" },
  { label: "Integrations", href: "/integrations", icon: "integrations" },
  { label: "Settings", href: "/settings", icon: "settings" },
];

export interface UpcomingFeature {
  title: string;
  summary: string;
  bullets: string[];
}

export const UPCOMING_FEATURES = {
  applications: {
    title: "My Applications",
    summary: "A pipeline of the applications CareerPilot prepares for you, from draft to submitted.",
    bullets: [
      "Tailored resume and answers prepared for each shortlisted job.",
      "An approval queue: every application waits for you before it is sent.",
      "Status tracking for submitted applications and interviews.",
    ],
  },
  companies: {
    title: "Company Intelligence",
    summary: "Research summaries for companies you target, built from public sources with citations.",
    bullets: [
      "Company overview, teams, and recent public news with source links.",
      "Notes you can reuse when tailoring applications and preparing for interviews.",
    ],
  },
  outreach: {
    title: "Recruiter Outreach",
    summary: "Drafts of short, personal messages to recruiters and hiring managers.",
    bullets: [
      "Drafts based only on your verified facts and the job description.",
      "Messages are never sent automatically; you copy or send them yourself.",
    ],
  },
  interviews: {
    title: "Interview Preparation",
    summary: "Practice questions and talking points for each interview, tied to the job and your experience.",
    bullets: [
      "Likely questions for the role, with answers drawn from your verified experience.",
      "A checklist of what to review before each interview.",
    ],
  },
} as const satisfies Record<string, UpcomingFeature>;

export type UpcomingFeatureKey = keyof typeof UPCOMING_FEATURES;

export function isNavItemActive(item: NavItem, pathname: string): boolean {
  if (item.href === "/dashboard") return pathname === "/dashboard";
  return pathname === item.href || pathname.startsWith(`${item.href}/`);
}

/** Settings stay reachable so an account can be managed or deleted before onboarding is done. */
export function needsOnboarding(completed: boolean, pathname: string): boolean {
  if (completed) return false;
  return !["/onboarding", "/settings"].some((path) => pathname === path || pathname.startsWith(`${path}/`));
}

/**
 * Only same-origin relative paths are allowed as a post-sign-in destination, so a crafted
 * `?next=` cannot send the user to another site (open redirect).
 */
export function safeNextPath(value: string | null | undefined, fallback = "/dashboard"): string {
  if (!value) return fallback;
  if (!value.startsWith("/") || value.startsWith("//") || value.startsWith("/\\")) return fallback;
  if (/[\u0000-\u001f]/.test(value)) return fallback;
  if (value.startsWith("/sign-in") || value.startsWith("/sign-up")) return fallback;
  return value;
}

export function signInPath(nextPath: string): string {
  const next = safeNextPath(nextPath, "");
  return next ? `/sign-in?next=${encodeURIComponent(next)}` : "/sign-in";
}
