import type { Metadata } from "next";
import { Suspense } from "react";

import { SignInForm } from "@/components/auth/sign-in-form";
import { LoadingScreen } from "@/components/common/loading-screen";

export const metadata: Metadata = { title: "Sign in" };

// SignInForm reads ?next= with useSearchParams, so it sits inside a Suspense boundary
// (docs/01-app/03-api-reference/04-functions/use-search-params.mdx).
export default function SignInPage() {
  return (
    <Suspense fallback={<LoadingScreen />}>
      <SignInForm />
    </Suspense>
  );
}
