import { Section } from "./sections";

// Agent catalog from docs/AGENT_ARCHITECTURE.md §5, grouped by what they do.
const GROUPS: Array<{ title: string; agents: Array<{ name: string; phase: number }> }> = [
  {
    title: "Understand you",
    agents: [
      { name: "Resume Intelligence", phase: 1 },
      { name: "Career Preference", phase: 1 },
      { name: "Interview Preparation", phase: 7 },
    ],
  },
  {
    title: "Find the right jobs",
    agents: [
      { name: "Job Discovery", phase: 2 },
      { name: "Job Deduplication", phase: 2 },
      { name: "Job Matching", phase: 3 },
      { name: "Company Intelligence", phase: 7 },
    ],
  },
  {
    title: "Prepare applications",
    agents: [
      { name: "Resume Tailoring", phase: 4 },
      { name: "Cover Letter", phase: 5 },
      { name: "Application Preparation", phase: 5 },
      { name: "Recruiter Outreach", phase: 7 },
      { name: "Application Tracking", phase: 5 },
    ],
  },
];

function Node({
  title,
  subtitle,
  emphasis = false,
}: {
  title: string;
  subtitle: string;
  emphasis?: boolean;
}) {
  return (
    <div
      className={
        emphasis
          ? "mx-auto w-full max-w-sm rounded-2xl border border-primary/40 bg-primary px-5 py-4 text-center text-primary-foreground shadow-lg shadow-primary/20"
          : "mx-auto w-full max-w-sm rounded-2xl border border-border bg-card px-5 py-4 text-center shadow-xs"
      }
    >
      <p className="font-semibold">{title}</p>
      <p className={emphasis ? "text-sm opacity-90" : "text-sm text-muted-foreground"}>{subtitle}</p>
    </div>
  );
}

function Connector() {
  return (
    <svg aria-hidden="true" viewBox="0 0 12 40" className="mx-auto h-10 w-3 text-border" focusable="false">
      <line x1="6" y1="0" x2="6" y2="32" stroke="currentColor" strokeWidth="2" strokeDasharray="4 4" />
      <path d="M1 30l5 8 5-8" fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" />
    </svg>
  );
}

export function ArchitectureDiagram() {
  return (
    <Section
      id="agents"
      eyebrow="Multi-agent architecture"
      title="One orchestrator, specialist agents, and you at the end"
      description="The orchestrator turns a request into a plan and hands each task to the agent built for it. Every output passes quality and compliance checks, then waits for your approval."
    >
      <figure aria-labelledby="architecture-caption" className="grid gap-0">
        <Node title="You" subtitle="Ask for something, like “find backend roles in Berlin”" />
        <Connector />
        <Node
          title="Orchestrator"
          subtitle="Plans the work, tracks every task, enforces your permissions"
          emphasis
        />
        <Connector />
        <div className="relative grid gap-4 md:grid-cols-3">
          <div aria-hidden="true" className="absolute inset-x-[16%] -top-2 hidden h-px bg-border md:block" />
          {GROUPS.map((group) => (
            <div key={group.title} className="rounded-2xl border border-border bg-subtle p-4">
              <h3 className="mb-3 text-center text-sm font-semibold">{group.title}</h3>
              <ul className="grid gap-2">
                {group.agents.map((agent) => (
                  <li
                    key={agent.name}
                    className="flex items-center justify-between gap-2 rounded-lg border border-border bg-card px-3 py-2 text-sm"
                  >
                    <span>{agent.name}</span>
                    <span className="rounded-full bg-muted px-2 text-xs text-muted-foreground">
                      Phase {agent.phase}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
        <Connector />
        <Node title="QA and Compliance" subtitle="Blocks unverified claims and unsafe output" />
        <Connector />
        <Node title="Your approval" subtitle="Nothing is sent or submitted until you say yes" />
        <figcaption id="architecture-caption" className="mt-6 text-center text-sm text-muted-foreground">
          The agents and the phase in which each one becomes available.
        </figcaption>
      </figure>
    </Section>
  );
}
