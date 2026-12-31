"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState, type ReactNode } from "react";

import { signInPath } from "@/lib/navigation";

import { BrandLink } from "../common/brand";
import { LoadingScreen } from "../common/loading-screen";
import { ErrorState } from "../common/query-state";
import { useAuth } from "../providers/auth-provider";
import { Icon } from "../ui/icons";
import { Sidebar } from "./sidebar";
import { OnboardingGate } from "./onboarding-gate";
import { UserMenu } from "./user-menu";
import { VerifyEmailBanner } from "./verify-email-banner";

/**
 * Client-side guard and layout for signed-in screens. On first mount it restores the session
 * from the refresh cookie; a 401 sends the user to /sign-in?next=<current path>.
 */
export function AppShell({ children }: { children: ReactNode }) {
  const { status, user, restore, isLeaving } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const [restoreError, setRestoreError] = useState<unknown>(null);
  const [retrying, setRetrying] = useState(false);
  const [navOpen, setNavOpen] = useState(false);
  const attempted = useRef(false);
  const menuButton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (status !== "unknown" || attempted.current) return;
    attempted.current = true;
    restore().catch(setRestoreError);
  }, [status, restore]);

  useEffect(() => {
    if (status === "signed_out" && !isLeaving())
      router.replace(signInPath(`${pathname}${window.location.search}`));
  }, [status, pathname, router, isLeaving]);

  // Close the mobile navigation after navigating.
  useEffect(() => {
    setNavOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!navOpen) return;
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setNavOpen(false);
        menuButton.current?.focus();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [navOpen]);

  async function retry() {
    setRetrying(true);
    setRestoreError(null);
    try {
      await restore();
    } catch (error) {
      setRestoreError(error);
    } finally {
      setRetrying(false);
    }
  }

  if (restoreError) {
    return (
      <main id="main" className="mx-auto max-w-lg px-6 py-24">
        <ErrorState
          error={restoreError}
          title="Could not restore your session"
          onRetry={retry}
          retrying={retrying}
        />
      </main>
    );
  }
  if (status !== "authenticated" || !user) {
    return (
      <LoadingScreen label={status === "signed_out" ? "Redirecting to sign in" : "Loading your workspace"} />
    );
  }

  return (
    <div className="flex min-h-dvh bg-subtle">
      {/* Desktop sidebar */}
      <aside className="sticky top-0 hidden h-dvh w-64 shrink-0 flex-col border-r border-border bg-background lg:flex">
        <div className="flex h-16 items-center px-5">
          <BrandLink href="/dashboard" />
        </div>
        <Sidebar pathname={pathname} />
      </aside>

      {/* Mobile drawer */}
      {navOpen ? (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-overlay" aria-hidden="true" onClick={() => setNavOpen(false)} />
          <aside
            id="mobile-nav"
            aria-label="Navigation"
            className="absolute inset-y-0 left-0 flex w-72 max-w-[85vw] flex-col border-r border-border bg-background shadow-xl"
          >
            <div className="flex h-16 items-center justify-between px-5">
              <BrandLink href="/dashboard" />
              <button
                type="button"
                onClick={() => setNavOpen(false)}
                aria-label="Close navigation"
                className="rounded-md p-1.5 text-muted-foreground hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring"
              >
                <Icon name="x" className="h-5 w-5" />
              </button>
            </div>
            <Sidebar pathname={pathname} autoFocus />
          </aside>
        </div>
      ) : null}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center gap-3 border-b border-border bg-background/85 px-4 backdrop-blur sm:px-6">
          <button
            ref={menuButton}
            type="button"
            onClick={() => setNavOpen(true)}
            aria-label="Open navigation"
            aria-expanded={navOpen}
            aria-controls="mobile-nav"
            className="rounded-md p-2 text-muted-foreground hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring lg:hidden"
          >
            <Icon name="menu" className="h-5 w-5" />
          </button>
          <div className="lg:hidden">
            <BrandLink href="/dashboard" />
          </div>
          <div className="ml-auto">
            <UserMenu user={user} />
          </div>
        </header>
        {!user.email_verified ? <VerifyEmailBanner /> : null}
        <main id="main" className="flex-1 px-4 py-6 sm:px-6 lg:px-10 lg:py-8">
          <OnboardingGate pathname={pathname}>{children}</OnboardingGate>
        </main>
      </div>
    </div>
  );
}
