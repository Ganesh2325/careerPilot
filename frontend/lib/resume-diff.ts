// Maps a generation's changes onto the original and tailored previews ("Highlight changes").
// Framework-free. Reverted changes are not highlighted: the server's document already undoes them.
import { findBullet, findItem } from "./resume-document.ts";
import type { ChangeType, NarrativeSource, ResumeChange, ResumeDocument } from "./types.ts";

export type HighlightKind = "removed" | "rephrased" | "moved";

/** Display precedence when several changes touch the same target. */
export const HIGHLIGHT_KIND_ORDER: readonly HighlightKind[] = ["removed", "rephrased", "moved"];

export interface Highlight {
  kinds: HighlightKind[];
  changeIds: string[];
  /** Wording before and after a rephrase. */
  before: string | null;
  after: string | null;
}

export interface PaneHighlights {
  sections: Map<string, Highlight>;
  items: Map<string, Highlight>;
  bullets: Map<string, Highlight>;
  summary: Highlight | null;
}

export interface DiffHighlights {
  original: PaneHighlights;
  tailored: PaneHighlights;
  counts: Record<HighlightKind, number>;
}

export const CHANGE_TYPE_LABELS: Record<ChangeType, string> = {
  section_reordered: "Section moved",
  item_reordered: "Entry moved",
  item_removed: "Entry left out",
  bullet_removed: "Bullet left out",
  bullet_reordered: "Bullet moved",
  bullet_rephrased: "Bullet rephrased",
  skills_reordered: "Skills reordered",
  summary_rephrased: "Summary rephrased",
};

const CHANGE_KINDS: Record<ChangeType, HighlightKind> = {
  section_reordered: "moved",
  item_reordered: "moved",
  item_removed: "removed",
  bullet_removed: "removed",
  bullet_reordered: "moved",
  bullet_rephrased: "rephrased",
  skills_reordered: "moved",
  summary_rephrased: "rephrased",
};

export function changeTypeLabel(type: string): string {
  return (CHANGE_TYPE_LABELS as Record<string, string>)[type] ?? "Change";
}

export function changeKind(type: string): HighlightKind {
  return (CHANGE_KINDS as Record<string, HighlightKind>)[type] ?? "moved";
}

export const HIGHLIGHT_LABELS: Record<HighlightKind, string> = {
  removed: "Left out",
  rephrased: "Rephrased",
  moved: "Moved",
};

/** "AI" for model-written changes, "Rule-based" for deterministic ones. */
export function changeSourceLabel(source: NarrativeSource): string {
  return source === "llm" ? "AI" : "Rule-based";
}

/** Changes in the server's `order`, ties broken by id so the list never reshuffles. */
export function orderedChanges(changes: readonly ResumeChange[]): ResumeChange[] {
  return [...changes].sort((a, b) => a.order - b.order || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
}

export function activeChanges(changes: readonly ResumeChange[]): ResumeChange[] {
  return orderedChanges(changes).filter((c) => !c.reverted);
}

function emptyPane(): PaneHighlights {
  return { sections: new Map(), items: new Map(), bullets: new Map(), summary: null };
}

function merge(existing: Highlight | null | undefined, change: ResumeChange, kind: HighlightKind): Highlight {
  const kinds = new Set(existing?.kinds ?? []);
  kinds.add(kind);
  const rephrase = kind === "rephrased";
  return {
    kinds: HIGHLIGHT_KIND_ORDER.filter((k) => kinds.has(k)),
    changeIds: [...(existing?.changeIds ?? []), change.id],
    before: rephrase ? change.before : (existing?.before ?? null),
    after: rephrase ? change.after : (existing?.after ?? null),
  };
}

function mark(map: Map<string, Highlight>, id: string, change: ResumeChange, kind: HighlightKind): void {
  map.set(id, merge(map.get(id), change, kind));
}

/** Highlight sets for both panes. Removed targets only exist in the original pane. */
export function buildHighlights(changes: readonly ResumeChange[]): DiffHighlights {
  const original = emptyPane();
  const tailored = emptyPane();
  const counts: Record<HighlightKind, number> = { removed: 0, rephrased: 0, moved: 0 };

  for (const change of activeChanges(changes)) {
    const kind = changeKind(change.type);
    const target = change.target_id;
    let applied = true;
    switch (change.type) {
      case "section_reordered": {
        const key = change.section ?? target;
        if (!key) {
          applied = false;
          break;
        }
        mark(original.sections, key, change, kind);
        mark(tailored.sections, key, change, kind);
        break;
      }
      case "skills_reordered": {
        if (target) {
          mark(original.items, target, change, kind);
          mark(tailored.items, target, change, kind);
        } else {
          const key = change.section ?? "skills";
          mark(original.sections, key, change, kind);
          mark(tailored.sections, key, change, kind);
        }
        break;
      }
      case "item_reordered":
        if (!target) applied = false;
        else {
          mark(original.items, target, change, kind);
          mark(tailored.items, target, change, kind);
        }
        break;
      case "item_removed":
        if (!target) applied = false;
        else mark(original.items, target, change, kind);
        break;
      case "bullet_removed":
        if (!target) applied = false;
        else mark(original.bullets, target, change, kind);
        break;
      case "bullet_reordered":
      case "bullet_rephrased":
        if (!target) applied = false;
        else {
          mark(original.bullets, target, change, kind);
          mark(tailored.bullets, target, change, kind);
        }
        break;
      case "summary_rephrased":
        original.summary = merge(original.summary, change, kind);
        tailored.summary = merge(tailored.summary, change, kind);
        break;
      default:
        applied = false;
    }
    if (applied) counts[kind] += 1;
  }
  return { original, tailored, counts };
}

/**
 * The highlight for one bullet in a pane. A tailored bullet marked `source: "rephrased"` without a
 * matching change still shows as rephrased, with its verified wording as "before".
 */
export function bulletHighlight(
  pane: PaneHighlights,
  bullet: { id: string; text: string; source: string; original_text: string | null },
  side: "original" | "tailored",
): Highlight | null {
  const marked = pane.bullets.get(bullet.id);
  if (marked) return marked;
  if (side === "tailored" && bullet.source === "rephrased") {
    return { kinds: ["rephrased"], changeIds: [], before: bullet.original_text, after: bullet.text };
  }
  return null;
}

/** "Left out", "Rephrased and moved". */
export function highlightLabel(kinds: readonly HighlightKind[]): string {
  const labels = HIGHLIGHT_KIND_ORDER.filter((k) => kinds.includes(k)).map((k) => HIGHLIGHT_LABELS[k]);
  if (labels.length <= 1) return labels[0] ?? "";
  return `${labels.slice(0, -1).join(", ")} and ${labels[labels.length - 1]?.toLowerCase()}`;
}

/**
 * What a change refers to, for the change list ("Experience · Backend Intern at Acme"). Looks in
 * the tailored document first and falls back to the original (removed targets exist only there).
 */
export function changeTargetLabel(
  change: Pick<ResumeChange, "type" | "target_id" | "section">,
  docs: { original: ResumeDocument | null; tailored: ResumeDocument | null },
): string | null {
  const sectionTitle = (key: string | null): string | null => {
    if (!key) return null;
    const section =
      docs.tailored?.sections.find((s) => s.key === key) ??
      docs.original?.sections.find((s) => s.key === key);
    return section?.title ?? null;
  };
  if (change.type === "summary_rephrased") return "Summary";
  const id = change.target_id;
  if (id && change.type.startsWith("bullet_")) {
    const found = findBullet(docs.tailored, id) ?? findBullet(docs.original, id);
    if (found) return `${found.section.title} · ${found.item.heading}`;
  }
  if (id) {
    const found = findItem(docs.tailored, id) ?? findItem(docs.original, id);
    if (found) return `${found.section.title} · ${found.item.heading}`;
  }
  return sectionTitle(change.section ?? (change.type === "section_reordered" ? id : null));
}
