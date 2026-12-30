import Link from "next/link";

import { buttonClasses } from "../ui/button";

export function FinalCta() {
  return (
    <section aria-labelledby="cta-heading" className="mx-auto max-w-6xl px-6 py-20">
      <div className="relative overflow-hidden rounded-3xl border border-border bg-card px-6 py-14 text-center sm:px-12">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -bottom-24 left-1/2 h-64 w-[36rem] -translate-x-1/2 rounded-full bg-primary/15 blur-3xl"
        />
        <h2 id="cta-heading" className="relative text-3xl font-semibold tracking-tight text-balance">
          Let the agent do the searching. Keep the decisions.
        </h2>
        <p className="relative mx-auto mt-3 max-w-xl text-muted-foreground">
          Create an account, upload your resume, and verify your profile in a few minutes.
        </p>
        <div className="relative mt-8 flex flex-col justify-center gap-3 sm:flex-row">
          <Link href="/sign-up" className={buttonClasses("primary", "lg")}>
            Get Started
          </Link>
          <Link href="/sign-in" className={buttonClasses("outline", "lg")}>
            Sign in
          </Link>
        </div>
      </div>
    </section>
  );
}
