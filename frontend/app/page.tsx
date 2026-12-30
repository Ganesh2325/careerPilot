import type { Metadata } from "next";
import { Suspense } from "react";

import { AccountNotice } from "@/components/landing/account-notice";
import { ArchitectureDiagram } from "@/components/landing/architecture";
import { FinalCta } from "@/components/landing/final-cta";
import { Hero } from "@/components/landing/hero";
import {
  Faq,
  Features,
  HowItWorks,
  ProductExplanation,
  SecuritySection,
} from "@/components/landing/sections";
import { SiteFooter, SiteHeader } from "@/components/landing/site-header";

export const metadata: Metadata = {
  title: { absolute: "CareerPilot · Your AI Career Agent" },
  description:
    "CareerPilot turns your resume into a verified profile, finds jobs that fit, and prepares applications for your approval.",
};

export default function LandingPage() {
  return (
    <>
      <Suspense fallback={null}>
        <AccountNotice />
      </Suspense>
      <SiteHeader />
      <main id="main">
        <Hero />
        <ProductExplanation />
        <HowItWorks />
        <ArchitectureDiagram />
        <Features />
        <SecuritySection />
        <Faq />
        <FinalCta />
      </main>
      <SiteFooter />
    </>
  );
}
