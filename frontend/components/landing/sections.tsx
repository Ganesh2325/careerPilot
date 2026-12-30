import type { ReactNode } from "react";

import { Icon, type IconName } from "../ui/icons";

export function Section({
  id,
  eyebrow,
  title,
  description,
  children,
  muted = false,
}: {
  id?: string;
  eyebrow: string;
  title: string;
  description?: ReactNode;
  children: ReactNode;
  muted?: boolean;
}) {
  const headingId = id ? `${id}-heading` : undefined;
  return (
    <section
      id={id}
      aria-labelledby={headingId}
      className={muted ? "border-y border-border bg-subtle" : undefined}
    >
      <div className="mx-auto max-w-6xl scroll-mt-20 px-6 py-20">
        <div className="mx-auto mb-12 grid max-w-2xl gap-3 text-center">
          <p className="text-sm font-medium text-primary">{eyebrow}</p>
          <h2 id={headingId} className="text-3xl font-semibold tracking-tight text-balance sm:text-4xl">
            {title}
          </h2>
          {description ? <p className="text-muted-foreground text-pretty">{description}</p> : null}
        </div>
        {children}
      </div>
    </section>
  );
}

export function ProductExplanation() {
  const points: Array<{ icon: IconName; title: string; body: string }> = [
    {
      icon: "profile",
      title: "Starts from facts you confirm",
      body: "Every claim CareerPilot uses comes from your resume or your own edits, and you verify it first. Nothing is invented.",
    },
    {
      icon: "jobs",
      title: "Searches sources it is allowed to use",
      body: "Jobs come from official job-board APIs and pages you import yourself, each with its source, posting date, and when it was last checked.",
    },
    {
      icon: "shield",
      title: "Waits for your approval",
      body: "Applications are prepared as drafts. Submitting always needs your explicit approval for that application.",
    },
  ];
  return (
    <Section
      eyebrow="What CareerPilot is"
      title="A job-search workspace with an agent that does the legwork"
      description="Searching, sorting, tailoring, and tracking take hours every week. CareerPilot handles the repetitive parts and shows its work, so you spend your time on decisions."
    >
      <div className="grid gap-6 md:grid-cols-3">
        {points.map((point) => (
          <div key={point.title} className="rounded-2xl border border-border bg-card p-6">
            <div className="mb-4 flex h-10 w-10 items-center justify-center rounded-xl bg-accent text-accent-foreground">
              <Icon name={point.icon} className="h-5 w-5" />
            </div>
            <h3 className="mb-2 font-semibold">{point.title}</h3>
            <p className="text-sm leading-relaxed text-muted-foreground">{point.body}</p>
          </div>
        ))}
      </div>
    </Section>
  );
}

const STEPS = [
  {
    title: "Upload your resume",
    body: "CareerPilot reads the text, lists your experience, skills, and education, and links each item to the lines it came from.",
  },
  {
    title: "Verify your profile",
    body: "Confirm, correct, or reject each item. Only verified items are used in anything the agent writes.",
  },
  {
    title: "Set your targets",
    body: "Roles, locations, work modes, salary, companies to target or avoid. Keep several search profiles if you are exploring more than one path.",
  },
  {
    title: "Discover jobs",
    body: "Run searches across connected sources. Duplicates are grouped, stale postings are flagged, and every job shows where it came from.",
  },
  {
    title: "Approve applications",
    body: "The agent drafts tailored materials. You review, edit, and approve each one before anything is sent.",
  },
];

export function HowItWorks() {
  return (
    <Section id="how-it-works" muted eyebrow="How it works" title="Five steps, with you deciding at each one">
      <ol className="grid gap-4 md:grid-cols-5">
        {STEPS.map((step, index) => (
          <li key={step.title} className="relative rounded-2xl border border-border bg-card p-5">
            <span
              aria-hidden="true"
              className="mb-4 flex h-8 w-8 items-center justify-center rounded-full bg-primary text-sm font-semibold text-primary-foreground"
            >
              {index + 1}
            </span>
            <h3 className="mb-2 text-sm font-semibold">
              <span className="sr-only">Step {index + 1}: </span>
              {step.title}
            </h3>
            <p className="text-sm leading-relaxed text-muted-foreground">{step.body}</p>
          </li>
        ))}
      </ol>
    </Section>
  );
}

export function Features() {
  const features: Array<{ icon: IconName; title: string; body: string; items: string[] }> = [
    {
      icon: "resume",
      title: "Resume intelligence",
      body: "Structured extraction from PDF, DOCX, and TXT with line-level sources.",
      items: [
        "Experience, projects, skills, education",
        "Issues flagged for review",
        "Version history for every upload",
      ],
    },
    {
      icon: "jobs",
      title: "Job discovery",
      body: "Search official job-board APIs and import postings by URL.",
      items: [
        "Posting date and discovery date shown separately",
        "Duplicate and stale detection",
        "Target and excluded companies",
      ],
    },
    {
      icon: "applications",
      title: "Application automation, with approval",
      body: "Tailored drafts prepared for you; submitted only when you say so.",
      items: [
        "Per-application approval, always",
        "Automation permissions off by default",
        "Disable everything with one switch",
      ],
    },
  ];
  return (
    <Section id="features" eyebrow="Features" title="Built for a careful, effective job search">
      <div className="grid gap-6 md:grid-cols-3">
        {features.map((feature) => (
          <div key={feature.title} className="flex flex-col rounded-2xl border border-border bg-card p-6">
            <div className="mb-4 flex h-10 w-10 items-center justify-center rounded-xl bg-accent text-accent-foreground">
              <Icon name={feature.icon} className="h-5 w-5" />
            </div>
            <h3 className="mb-1 font-semibold">{feature.title}</h3>
            <p className="mb-4 text-sm text-muted-foreground">{feature.body}</p>
            <ul className="mt-auto grid gap-2">
              {feature.items.map((item) => (
                <li key={item} className="flex gap-2 text-sm">
                  <Icon name="check" className="mt-0.5 text-primary" />
                  {item}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </Section>
  );
}

export function SecuritySection() {
  const items: Array<{ title: string; body: string }> = [
    {
      title: "You approve every submission",
      body: "Automatic submission is not available. Each application needs your explicit approval.",
    },
    {
      title: "Automation is opt-in",
      body: "Every automation permission starts off. Turn each one on separately, or switch them all off at once.",
    },
    {
      title: "Your data, exportable and deletable",
      body: "Download a full export of your data or delete your account and everything in it from Settings.",
    },
    {
      title: "Consent you can change",
      body: "Resume processing and AI processing each need your consent, which you can withdraw at any time.",
    },
    {
      title: "No third-party passwords",
      body: "CareerPilot never asks for your job-board or email passwords. Sources connect through official APIs.",
    },
    {
      title: "A record of what happened",
      body: "An activity log lists sign-ins, data changes, and exports on your account.",
    },
  ];
  return (
    <Section
      id="security"
      muted
      eyebrow="Security and control"
      title="Designed so the agent cannot get ahead of you"
    >
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {items.map((item) => (
          <div key={item.title} className="rounded-2xl border border-border bg-card p-5">
            <div className="mb-3 flex items-center gap-2">
              <Icon name="shield" className="h-4 w-4 text-primary" />
              <h3 className="text-sm font-semibold">{item.title}</h3>
            </div>
            <p className="text-sm leading-relaxed text-muted-foreground">{item.body}</p>
          </div>
        ))}
      </div>
    </Section>
  );
}

const FAQ = [
  {
    q: "Will CareerPilot apply to jobs without asking me?",
    a: "No. Automatic submission is not available. CareerPilot prepares drafts and every application waits for your approval.",
  },
  {
    q: "Where do the jobs come from?",
    a: "From job sources CareerPilot is permitted to use, such as official job-board APIs for company career pages, plus any posting you import by URL or add yourself. Each job shows its source.",
  },
  {
    q: "Does the agent make things up on my resume?",
    a: "It only uses profile items you have verified. Extracted items start as unverified and you confirm, edit, or reject each one.",
  },
  {
    q: "What happens to my resume file?",
    a: "It is scanned, stored, and analyzed only with your resume-processing consent. You can delete a resume at any time, or delete your account and all of its data.",
  },
  {
    q: "Do I need to connect my email or job-board accounts?",
    a: "No. CareerPilot never asks for third-party passwords. Optional connections, such as reading job-alert emails, will each need your separate permission.",
  },
];

export function Faq() {
  return (
    <Section id="faq" eyebrow="FAQ" title="Questions people ask first">
      <div className="mx-auto grid max-w-3xl gap-3">
        {FAQ.map((item) => (
          <details
            key={item.q}
            className="group rounded-xl border border-border bg-card px-5 py-4 open:shadow-xs"
          >
            <summary className="flex list-none items-center justify-between gap-4 rounded-md font-medium focus-visible:outline-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden">
              {item.q}
              <Icon
                name="chevronDown"
                className="h-4 w-4 text-muted-foreground motion-safe:transition-transform group-open:rotate-180"
              />
            </summary>
            <p className="mt-3 text-sm leading-relaxed text-muted-foreground">{item.a}</p>
          </details>
        ))}
      </div>
    </Section>
  );
}
