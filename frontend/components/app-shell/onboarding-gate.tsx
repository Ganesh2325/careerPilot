"use client";

import { useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { useProfile } from "@/hooks/profile";
import { needsOnboarding } from "@/lib/navigation";

import { ErrorState } from "../common/query-state";
import { Skeleton } from "../ui/skeleton";

/** Sends a signed-in user to onboarding until it is complete. */
export function OnboardingGate({ pathname, children }: { pathname: string; children: ReactNode }) {
  const profile = useProfile();
  const router = useRouter();
  const redirect = profile.data ? needsOnboarding(profile.data.onboarding_completed, pathname) : false;

  useEffect(() => {
    if (redirect) router.replace("/onboarding");
  }, [redirect, router]);

  if (profile.isError) return <ErrorState error={profile.error} onRetry={() => profile.refetch()} />;
  if (profile.isPending || redirect) return <Skeleton className="h-96" />;
  return children;
}
