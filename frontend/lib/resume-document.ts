// ResumeDocument helpers: plain text, lookups by id, counts, and paper geometry. Framework-free.
import type {
  PageSize,
  ResumeBullet,
  ResumeContact,
  ResumeDocument,
  ResumeItem,
  ResumeLayout,
  ResumeSection,
} from "./types.ts";

/** Paper width and height in inches. */
export const PAGE_DIMENSIONS_IN: Record<PageSize, { width: number; height: number }> = {
  A4: { width: 8.27, height: 11.69 },
  LETTER: { width: 8.5, height: 11 },
};

/** CSS aspect-ratio value for a page. */
export function pageAspectRatio(size: PageSize): string {
  const { width, height } = PAGE_DIMENSIONS_IN[size] ?? PAGE_DIMENSIONS_IN.LETTER;
  return `${width} / ${height}`;
}

/** Margin as a percentage of the page width (CSS percentage padding is relative to the width). */
export function marginPercent(size: PageSize, marginIn: number | null | undefined): number {
  const { width } = PAGE_DIMENSIONS_IN[size] ?? PAGE_DIMENSIONS_IN.LETTER;
  const margin = typeof marginIn === "number" && Number.isFinite(marginIn) && marginIn > 0 ? marginIn : 0.6;
  return Math.round((margin / width) * 10000) / 100;
}

/** Font size as a percentage of the page width (for `cqw` units), so the preview scales like print. */
export function fontSizeCqw(size: PageSize, fontSizePt: number | null | undefined): number {
  const { width } = PAGE_DIMENSIONS_IN[size] ?? PAGE_DIMENSIONS_IN.LETTER;
  const pt =
    typeof fontSizePt === "number" && Number.isFinite(fontSizePt) && fontSizePt > 0 ? fontSizePt : 10.5;
  return Math.round((pt / (width * 72)) * 100 * 1000) / 1000;
}

/** "2 pages of 2 allowed · 10.5 pt text · 0.6 in margins". */
export function layoutSummary(layout: ResumeLayout): string {
  const pages = `${layout.page_count} page${layout.page_count === 1 ? "" : "s"} of ${layout.page_limit} allowed`;
  return `${pages} · ${formatNumber(layout.font_size_pt)} pt text · ${formatNumber(layout.margin_in)} in margins`;
}

function formatNumber(value: number): string {
  return Number.isInteger(value) ? String(value) : String(Math.round(value * 100) / 100);
}

/** Contact parts in display order (email, phone, location, then link URLs). Empty values are left out. */
export function contactParts(contact: ResumeContact): string[] {
  const parts = [contact.email, contact.phone, contact.location].map((p) => (p ?? "").trim());
  const links = contact.links.map((l) => l.url.trim());
  return [...parts, ...links].filter(Boolean);
}

/** A URL shown on the page without the scheme and trailing slash ("github.com/ada"). */
export function displayUrl(url: string): string {
  return url.replace(/^https?:\/\//i, "").replace(/\/+$/, "");
}

export function isSkillsSection(section: Pick<ResumeSection, "key">): boolean {
  return section.key === "skills";
}

function itemLine(item: ResumeItem): string {
  const left = [item.heading, item.subheading]
    .map((p) => (p ?? "").trim())
    .filter(Boolean)
    .join(" — ");
  const meta = (item.meta ?? "").trim();
  return meta ? `${left} | ${meta}` : left;
}

/** Plain-text rendering (copy, accessibility checks, tests). Never HTML. */
export function documentToText(doc: ResumeDocument): string {
  const out: string[] = [];
  const name = (doc.contact.name ?? "").trim();
  if (name) out.push(name);
  const contact = contactParts(doc.contact);
  if (contact.length) out.push(contact.join(" · "));
  if (doc.summary?.text.trim()) out.push("", "SUMMARY", doc.summary.text.trim());
  for (const section of doc.sections) {
    if (!section.items.length) continue;
    out.push("", section.title.trim().toUpperCase());
    for (const item of section.items) {
      if (isSkillsSection(section)) {
        out.push(`${item.heading.trim()}: ${item.tags.join(", ")}`);
        continue;
      }
      out.push(itemLine(item));
      if (item.url) out.push(item.url);
      for (const bullet of item.bullets) out.push(`- ${bullet.text.trim()}`);
      if (item.tags.length) out.push(item.tags.join(", "));
    }
  }
  return `${out.join("\n").trim()}\n`;
}

export interface ItemLocation {
  section: ResumeSection;
  item: ResumeItem;
  sectionIndex: number;
  itemIndex: number;
}

export function findItem(doc: ResumeDocument | null | undefined, itemId: string): ItemLocation | null {
  if (!doc) return null;
  for (const [sectionIndex, section] of doc.sections.entries()) {
    const itemIndex = section.items.findIndex((i) => i.id === itemId);
    const item = section.items[itemIndex];
    if (item) return { section, item, sectionIndex, itemIndex };
  }
  return null;
}

export interface BulletLocation extends ItemLocation {
  bullet: ResumeBullet;
  bulletIndex: number;
}

export function findBullet(doc: ResumeDocument | null | undefined, bulletId: string): BulletLocation | null {
  if (!doc) return null;
  for (const [sectionIndex, section] of doc.sections.entries()) {
    for (const [itemIndex, item] of section.items.entries()) {
      const bulletIndex = item.bullets.findIndex((b) => b.id === bulletId);
      const bullet = item.bullets[bulletIndex];
      if (bullet) return { section, item, sectionIndex, itemIndex, bullet, bulletIndex };
    }
  }
  return null;
}

export interface SectionCount {
  key: string;
  title: string;
  items: number;
  bullets: number;
  tags: number;
}

/** Items, bullets and tags per section, in document order. */
export function sectionCounts(doc: ResumeDocument | null | undefined): SectionCount[] {
  if (!doc) return [];
  return doc.sections.map((section) => ({
    key: section.key,
    title: section.title,
    items: section.items.length,
    bullets: section.items.reduce((n, i) => n + i.bullets.length, 0),
    tags: section.items.reduce((n, i) => n + i.tags.length, 0),
  }));
}

/** Number of bullets whose wording was rephrased from a verified fact. */
export function rephrasedBulletCount(doc: ResumeDocument | null | undefined): number {
  if (!doc) return 0;
  return doc.sections.reduce(
    (n, s) => n + s.items.reduce((m, i) => m + i.bullets.filter((b) => b.source === "rephrased").length, 0),
    0,
  );
}
