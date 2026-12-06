import type { Metadata } from "next";

import { OnboardingPanel } from "@/features/auth/components/onboarding-panel";

export const metadata: Metadata = { title: "Choose your username" };

export default function OnboardingPage() {
  return <OnboardingPanel />;
}
