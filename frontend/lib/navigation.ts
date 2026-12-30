// Sidebar items and the screens that arrive in later phases.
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
  /** Set when the screen is not built yet; the route shows the "coming in Phase N" page. */
  phase?: number;
}

export const NAV_ITEMS: readonly NavItem[] = [
  { label: "Dashboard", href: "/dashboard", icon: "dashboard" },
  { label: "AI Job Assistant", href: "/assistant", icon: "assistant", phase: 3 },
  { label: "Discover Jobs", href: "/jobs", icon: "jobs" },
  { label: "My Applications", href: "/applications", icon: "applications", phase: 5 },
  { label: "Resume Studio", href: "/resumes", icon: "resume" },
  { label: "Career Profile", href: "/profile", icon: "profile" },
  { label: "Company Intelligence", href: "/companies", icon: "companies", phase: 7 },
  { label: "Recruiter Outreach", href: "/outreach", icon: "outreach", phase: 7 },
  { label: "Interview Preparation", href: "/interviews", icon: "interviews", phase: 7 },
  { label: "Agent Activity", href: "/agents", icon: "agents", phase: 3 },
  { label: "Integrations", href: "/integrations", icon: "integrations" },
  { label: "Settings", href: "/settings", icon: "settings" },
];

export interface UpcomingFeature {
  title: string;
  phase: number;
  summary: string;
  bullets: string[];
}

export const UPCOMING_FEATURES = {
  assistant: {
    title: "AI Job Assistant",
    phase: 3,
    summary:
      "A conversational assistant that answers questions about your verified profile and discovered jobs, and explains why a role does or does not fit.",
    bullets: [
      "Ask about any job and get a fit explanation grounded in your verified facts.",
      "Match scores for discovered jobs, with the reasons behind each score.",
      "Suggestions are drafts: nothing is sent or submitted without your approval.",
    ],
  },
  applications: {
    title: "My Applications",
    phase: 5,
    summary: "A pipeline of the applications CareerPilot prepares for you, from draft to submitted.",
    bullets: [
      "Tailored resume and answers prepared for each shortlisted job.",
      "An approval queue: every application waits for you before it is sent.",
      "Status tracking for submitted applications and interviews.",
    ],
  },
  companies: {
    title: "Company Intelligence",
    phase: 7,
    summary: "Research summaries for companies you target, built from public sources with citations.",
    bullets: [
      "Company overview, teams, and recent public news with source links.",
      "Notes you can reuse when tailoring applications and preparing for interviews.",
    ],
  },
  outreach: {
    title: "Recruiter Outreach",
    phase: 7,
    summary: "Drafts of short, personal messages to recruiters and hiring managers.",
    bullets: [
      "Drafts based only on your verified facts and the job description.",
      "Messages are never sent automatically; you copy or send them yourself.",
    ],
  },
  interviews: {
    title: "Interview Preparation",
    phase: 7,
    summary: "Practice questions and talking points for each interview, tied to the job and your experience.",
    bullets: [
      "Likely questions for the role, with answers drawn from your verified experience.",
      "A checklist of what to review before each interview.",
    ],
  },
  agents: {
    title: "Agent Activity",
    phase: 3,
    summary: "A transparent log of what each CareerPilot agent did on your behalf and why.",
    bullets: [
      "Every agent step with its inputs, outputs, and the data it used.",
      "Pause or stop agents at any time.",
    ],
  },
} as const satisfies Record<string, UpcomingFeature>;

export type UpcomingFeatureKey = keyof typeof UPCOMING_FEATURES;

export function isNavItemActive(item: NavItem, pathname: string): boolean {
  if (item.href === "/dashboard") return pathname === "/dashboard";
  return pathname === item.href || pathname.startsWith(`${item.href}/`);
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
