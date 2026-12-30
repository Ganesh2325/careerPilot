"use client";

import { useSearchParams } from "next/navigation";

/** Confirmation after account deletion (redirected to /?account=deleted). */
export function AccountNotice() {
  const params = useSearchParams();
  if (params.get("account") !== "deleted") return null;
  return (
    <div
      role="status"
      className="border-b border-success/30 bg-success-soft px-6 py-3 text-center text-sm text-foreground"
    >
      Your account and all of its data were deleted.
    </div>
  );
}
