"use client";

import { useState, type KeyboardEvent } from "react";

import { cn } from "@/lib/cn";

import type { FieldControlProps } from "./field";
import { Icon } from "./icons";

/** Chips for a list of strings. Enter or comma adds; Backspace on an empty input removes the last chip. */
export function TagInput({
  value,
  onChange,
  placeholder,
  maxItems = 50,
  maxLength = 100,
  control,
}: {
  value: string[];
  onChange: (next: string[]) => void;
  placeholder?: string;
  maxItems?: number;
  maxLength?: number;
  control: FieldControlProps;
}) {
  const [draft, setDraft] = useState("");

  function add(raw: string) {
    const items = raw
      .split(",")
      .map((s) => s.trim().slice(0, maxLength))
      .filter(Boolean);
    if (!items.length) return;
    const existing = new Set(value.map((v) => v.toLowerCase()));
    const next = [...value];
    for (const item of items) {
      if (!existing.has(item.toLowerCase()) && next.length < maxItems) {
        existing.add(item.toLowerCase());
        next.push(item);
      }
    }
    onChange(next);
    setDraft("");
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Enter" || event.key === ",") {
      event.preventDefault();
      add(draft);
    } else if (event.key === "Backspace" && !draft && value.length) {
      onChange(value.slice(0, -1));
    }
  }

  return (
    <div
      className={cn(
        "flex min-h-10 flex-wrap items-center gap-1.5 rounded-lg border border-input bg-background px-2 py-1.5",
        "focus-within:outline-2 focus-within:outline-offset-1 focus-within:outline-ring",
        control["aria-invalid"] && "border-danger",
      )}
    >
      {value.length ? (
        <ul className="contents" aria-label="Added items">
          {value.map((tag) => (
            <li
              key={tag}
              className="inline-flex items-center gap-1 rounded-md bg-accent px-2 py-0.5 text-sm text-accent-foreground"
            >
              {tag}
              <button
                type="button"
                onClick={() => onChange(value.filter((v) => v !== tag))}
                aria-label={`Remove ${tag}`}
                className="rounded-sm p-0.5 hover:bg-primary/15 focus-visible:outline-2 focus-visible:outline-ring"
              >
                <Icon name="x" className="h-3.5 w-3.5" />
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      <input
        {...control}
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        onKeyDown={onKeyDown}
        onBlur={() => add(draft)}
        placeholder={value.length >= maxItems ? "Limit reached" : placeholder}
        disabled={value.length >= maxItems}
        className="min-w-32 flex-1 border-0 bg-transparent px-1 text-sm outline-none placeholder:text-muted-foreground/80"
      />
    </div>
  );
}
