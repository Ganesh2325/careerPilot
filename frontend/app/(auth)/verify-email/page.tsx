import type { Metadata } from "next";
import { Suspense } from "react";

import { VerifyEmailView } from "@/components/auth/verify-email-view";
import { LoadingScreen } from "@/components/common/loading-screen";

export const metadata: Metadata = { title: "Verify your email", robots: { index: false, follow: false } };

export default function VerifyEmailPage() {
  return (
    <Suspense fallback={<LoadingScreen />}>
      <VerifyEmailView />
    </Suspense>
  );
}
