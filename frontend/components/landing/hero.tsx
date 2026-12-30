import Link from "next/link";

import { buttonClasses } from "../ui/button";

export function Hero() {
  return (
    <section className="relative overflow-hidden">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-x-0 -top-40 mx-auto h-[28rem] max-w-4xl rounded-full bg-primary/15 blur-3xl"
      />
      <div className="relative mx-auto grid max-w-6xl gap-8 px-6 pb-20 pt-20 text-center sm:pt-28">
        <p className="mx-auto inline-flex items-center gap-2 rounded-full border border-border bg-background px-3 py-1 text-xs font-medium text-muted-foreground">
          <span className="h-1.5 w-1.5 rounded-full bg-primary" aria-hidden="true" />
          An AI career agent that asks before it acts
        </p>
        <h1 className="mx-auto max-w-4xl text-4xl font-semibold leading-[1.08] tracking-tight text-balance sm:text-6xl">
          Your AI Career Agent. From Job Discovery to Interview.
        </h1>
        <p className="mx-auto max-w-2xl text-lg leading-relaxed text-muted-foreground text-pretty">
          CareerPilot turns your resume into a verified career profile, finds roles that fit across trusted
          job sources, and prepares tailored applications for your approval. You stay in control of every
          step.
        </p>
        <div className="flex flex-col items-center justify-center gap-3 sm:flex-row">
          <Link href="/sign-up" className={buttonClasses("primary", "lg")}>
            Get Started
          </Link>
          <a href="#how-it-works" className={buttonClasses("outline", "lg")}>
            See How It Works
          </a>
        </div>
      </div>
    </section>
  );
}
