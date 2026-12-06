import type { Metadata } from "next";

import { ResetPasswordPanel } from "@/features/auth/components/reset-password-panel";

export const metadata: Metadata = { title: "Choose a new password", referrer: "no-referrer" };

export default function ResetPasswordPage() {
  return <ResetPasswordPanel />;
}
