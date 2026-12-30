import type { CSSProperties, ReactNode } from "react";

import { cn } from "@/lib/cn";
import { bulletHighlight, HIGHLIGHT_LABELS, type Highlight, type PaneHighlights } from "@/lib/resume-diff";
import {
  contactParts,
  displayUrl,
  fontSizeCqw,
  isSkillsSection,
  marginPercent,
  pageAspectRatio,
} from "@/lib/resume-document";
import { safeExternalUrl } from "@/lib/urls";
import type { ResumeDocument, ResumeItem, ResumeLayout, ResumeSection } from "@/lib/types";

// The paper keeps fixed light colors in both themes, like a printed page. Highlight colors are
// fixed too, and every highlight also carries a visible text tag so color is never the only cue.

const MARK_CLASSES = {
  removed: "bg-rose-50 text-zinc-500 line-through decoration-rose-600",
  rephrased: "bg-amber-100",
  moved: "border-l-2 border-sky-600 pl-[0.4em]",
} as const;

const TAG_CLASSES = {
  removed: "bg-rose-100 text-rose-800",
  rephrased: "bg-amber-200 text-amber-900",
  moved: "bg-sky-100 text-sky-900",
} as const;

function Tags({ mark }: { mark: Highlight | null | undefined }) {
  if (!mark) return null;
  return (
    <>
      {mark.kinds.map((kind) => (
        // inline-block keeps the line-through of a removed entry off the tag text.
        <span
          key={kind}
          className={cn(
            "ml-[0.4em] inline-block rounded px-[0.35em] align-middle font-sans text-[0.72em] font-medium not-italic",
            TAG_CLASSES[kind],
          )}
        >
          {HIGHLIGHT_LABELS[kind]}
        </span>
      ))}
    </>
  );
}

function markClasses(mark: Highlight | null | undefined): string {
  if (!mark) return "";
  return cn(...mark.kinds.map((k) => MARK_CLASSES[k]));
}

/** Removed content uses <del> so assistive technology can announce it as deleted. */
function Removable({ removed, children }: { removed: boolean; children: ReactNode }) {
  return removed ? <del className="no-underline">{children}</del> : <>{children}</>;
}

function RephraseNote({ mark, side }: { mark: Highlight | null | undefined; side: "original" | "tailored" }) {
  if (!mark?.kinds.includes("rephrased")) return null;
  const other = side === "tailored" ? mark.before : mark.after;
  if (!other) return null;
  return (
    <span className="mt-[0.15em] block font-sans text-[0.8em] text-zinc-600">
      {side === "tailored" ? "Before: " : "Now: "}
      {other}
    </span>
  );
}

function PaperLink({ url }: { url: string }) {
  const safe = safeExternalUrl(url);
  if (!safe) return <span>{displayUrl(url)}</span>;
  return (
    <a href={safe} target="_blank" rel="noopener noreferrer" className="underline underline-offset-2">
      {displayUrl(url)}
      <span className="sr-only"> (opens in a new tab)</span>
    </a>
  );
}

function Item({
  item,
  section,
  pane,
  side,
  highlight,
}: {
  item: ResumeItem;
  section: ResumeSection;
  pane: PaneHighlights | null;
  side: "original" | "tailored";
  highlight: boolean;
}) {
  const mark = highlight ? pane?.items.get(item.id) : null;
  const removed = Boolean(mark?.kinds.includes("removed"));
  if (isSkillsSection(section)) {
    return (
      <li className={cn("py-[0.1em]", markClasses(mark))}>
        <Removable removed={removed}>
          <span className="font-semibold">{item.heading}:</span> {item.tags.join(", ")}
        </Removable>
        <Tags mark={mark} />
      </li>
    );
  }
  return (
    <li className={cn("grid gap-[0.15em] py-[0.25em]", markClasses(mark))}>
      <Removable removed={removed}>
        <div className="flex flex-wrap items-baseline justify-between gap-x-[1em]">
          <p className="min-w-0">
            <span className="font-semibold">{item.heading}</span>
            {item.subheading ? <span> — {item.subheading}</span> : null}
            <Tags mark={mark} />
          </p>
          {item.meta ? <p className="ml-auto shrink-0 text-right italic text-zinc-700">{item.meta}</p> : null}
        </div>
        {item.url ? (
          <p className="text-[0.9em] text-zinc-700">
            <PaperLink url={item.url} />
          </p>
        ) : null}
        {item.bullets.length ? (
          <ul className="grid list-disc gap-[0.1em] pl-[1.2em]">
            {item.bullets.map((bullet) => {
              const bmark = highlight && pane ? bulletHighlight(pane, bullet, side) : null;
              const bulletRemoved = Boolean(bmark?.kinds.includes("removed"));
              return (
                <li key={bullet.id} className={cn("pl-[0.1em]", markClasses(bmark))}>
                  <Removable removed={bulletRemoved}>{bullet.text}</Removable>
                  <Tags mark={bmark} />
                  <RephraseNote mark={bmark} side={side} />
                </li>
              );
            })}
          </ul>
        ) : null}
        {item.tags.length ? <p className="text-[0.9em] text-zinc-700">{item.tags.join(", ")}</p> : null}
      </Removable>
    </li>
  );
}

/**
 * A ResumeDocument rendered as semantic HTML on a page-shaped sheet (A4 or Letter aspect ratio,
 * margins and font size scaled from the layout). All text is rendered as React text, never HTML.
 */
export function ResumePaper({
  document: doc,
  layout,
  label,
  highlights = null,
  side = "tailored",
  showHighlights = false,
  className,
}: {
  document: ResumeDocument;
  layout?: ResumeLayout | null;
  /** Accessible name for the page, e.g. "Tailored resume preview". */
  label: string;
  highlights?: PaneHighlights | null;
  side?: "original" | "tailored";
  showHighlights?: boolean;
  className?: string;
}) {
  const highlight = showHighlights && highlights !== null;
  const contact = contactParts(doc.contact);
  const linkUrls = new Set(doc.contact.links.map((l) => l.url.trim()));
  const summaryMark = highlight ? highlights?.summary : null;
  const style: CSSProperties = {
    aspectRatio: pageAspectRatio(doc.page_size),
    padding: `${marginPercent(doc.page_size, layout?.margin_in)}%`,
    fontSize: `max(0.6875rem, ${fontSizeCqw(doc.page_size, layout?.font_size_pt)}cqw)`,
  };
  return (
    <div className={cn("w-full", className)} style={{ containerType: "inline-size" }}>
      <article
        aria-label={label}
        style={style}
        className="w-full rounded-sm bg-white font-serif leading-snug text-zinc-900 shadow-md ring-1 ring-black/10 [color-scheme:light]"
      >
        <header className="grid gap-[0.25em] text-center">
          <h3 className="text-[1.8em] leading-tight font-semibold tracking-tight">
            {doc.contact.name?.trim() || "Name not set"}
          </h3>
          {contact.length ? (
            <p className="text-[0.92em] text-zinc-700">
              {contact.map((part, index) => (
                <span key={`${part}-${index}`}>
                  {index > 0 ? <span aria-hidden="true"> · </span> : null}
                  {linkUrls.has(part) ? <PaperLink url={part} /> : part}
                  {index < contact.length - 1 ? <span className="sr-only">,</span> : null}
                </span>
              ))}
            </p>
          ) : null}
        </header>

        {doc.summary?.text.trim() ? (
          <section aria-label="Summary" className="mt-[0.9em]">
            <h4 className="border-b border-zinc-400 pb-[0.1em] text-[1.02em] font-semibold tracking-wider uppercase">
              Summary
            </h4>
            <p className={cn("mt-[0.35em]", markClasses(summaryMark))}>
              {doc.summary.text}
              <Tags mark={summaryMark} />
              <RephraseNote mark={summaryMark} side={side} />
            </p>
          </section>
        ) : null}

        {doc.sections.map((section) => {
          if (!section.items.length) return null;
          const sectionMark = highlight ? highlights?.sections.get(section.key) : null;
          return (
            <section key={section.key} aria-label={section.title} className="mt-[0.9em]">
              <h4
                className={cn(
                  "border-b border-zinc-400 pb-[0.1em] text-[1.02em] font-semibold tracking-wider uppercase",
                  markClasses(sectionMark),
                )}
              >
                {section.title}
                <Tags mark={sectionMark} />
              </h4>
              <ul className="mt-[0.35em] grid gap-[0.2em]">
                {section.items.map((item) => (
                  <Item
                    key={item.id}
                    item={item}
                    section={section}
                    pane={highlights}
                    side={side}
                    highlight={highlight}
                  />
                ))}
              </ul>
            </section>
          );
        })}
        {doc.sections.every((s) => s.items.length === 0) && !doc.summary ? (
          <p className="mt-[2em] text-center font-sans text-zinc-500">No sections to show.</p>
        ) : null}
      </article>
    </div>
  );
}
