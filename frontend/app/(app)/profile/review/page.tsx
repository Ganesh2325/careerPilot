import type { Metadata } from "next";

import { FactReview } from "@/components/profile/fact-review";

export const metadata: Metadata = { title: "Review profile items" };

export default function ProfileReviewPage() {
  return <FactReview />;
}
