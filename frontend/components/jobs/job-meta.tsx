import {
  experienceLabel,
  formatDateTime,
  formatSalary,
  freshnessBadge,
  postedLabel,
  verifiedLabel,
  WORK_MODE_LABELS,
} from "@/lib/format";
import type { Job } from "@/lib/types";

import { Badge } from "../ui/badge";
import { Icon } from "../ui/icons";

/** Badges shown on both the card and the detail page. */
export function JobBadges({ job }: { job: Job }) {
  const fresh = freshnessBadge(job);
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <Badge tone={fresh.tone}>{fresh.label}</Badge>
      {job.user_state === "saved" ? (
        <Badge tone="primary">
          <Icon name="star" className="h-3 w-3" /> Saved
        </Badge>
      ) : null}
      {job.user_state === "rejected" ? <Badge>Rejected</Badge> : null}
      {job.source.is_mock ? <Badge tone="warning">Demo data</Badge> : null}
      {job.excluded_company ? (
        <Badge tone="danger">
          <Icon name="ban" className="h-3 w-3" /> Excluded company
        </Badge>
      ) : null}
      {job.has_probable_duplicates ? <Badge tone="info">Possible duplicate</Badge> : null}
    </div>
  );
}

/** Location, work mode, salary (only when published), experience, and the separate date facts. */
export function JobFacts({ job }: { job: Job }) {
  const salary = formatSalary(job.salary);
  const experience = experienceLabel(job.experience);
  const items: Array<{ label: string; value: string; title?: string }> = [];
  if (job.location_text) items.push({ label: "Location", value: job.location_text });
  items.push({ label: "Work mode", value: WORK_MODE_LABELS[job.work_mode] });
  if (job.employment_type) items.push({ label: "Employment", value: job.employment_type });
  if (salary) items.push({ label: "Salary", value: salary });
  if (experience) items.push({ label: "Experience", value: experience });
  items.push({
    label: job.posted_at ? "Posted" : "Discovered",
    value: postedLabel(job),
    title: job.posted_at ? formatDateTime(job.posted_at) : formatDateTime(job.first_discovered_at),
  });
  items.push({
    label: "Last verified",
    value: verifiedLabel(job),
    title: job.last_verified_at ? formatDateTime(job.last_verified_at) : undefined,
  });
  return (
    <dl className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted-foreground">
      {items.map((item) => (
        <div key={item.label} className="flex items-center gap-1" title={item.title}>
          <dt className="sr-only">{item.label}</dt>
          <dd>{item.value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function SkillChips({ skills, limit = 8 }: { skills: string[]; limit?: number }) {
  if (!skills.length) return null;
  const shown = skills.slice(0, limit);
  return (
    <ul className="flex flex-wrap gap-1.5" aria-label="Skills mentioned">
      {shown.map((skill) => (
        <li key={skill} className="rounded-md bg-muted px-2 py-0.5 text-xs text-foreground">
          {skill}
        </li>
      ))}
      {skills.length > limit ? (
        <li className="px-1 text-xs text-muted-foreground">+{skills.length - limit} more</li>
      ) : null}
    </ul>
  );
}

export function MatchPlaceholder() {
  return (
    <div className="rounded-lg border border-dashed border-border px-3 py-2 text-xs text-muted-foreground">
      <span className="font-medium text-foreground">Match score</span> · Matching arrives in Phase 3
    </div>
  );
}
