import type { Metadata } from "next";
import { Suspense } from "react";

import { PageHeader } from "@/components/page/page-header";
import { AccountSection } from "@/features/profile/account-section";
import { ProfileForm } from "@/features/profile/profile-form";
import { BoardPreferencesForm } from "@/features/settings/board-preferences-form";
import { SettingsSection } from "@/features/settings/settings-section";
import { BackendStatus } from "@/features/system-status/backend-status";

export const metadata: Metadata = { title: "Settings" };

const SECTIONS = [
  { id: "profile", label: "Profile" },
  { id: "account", label: "Account" },
  { id: "board", label: "Board" },
  { id: "system", label: "System" },
] as const;

export default function SettingsPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Settings"
        title="Settings"
        description="Manage your profile, account, board appearance and preferences."
      />

      <nav aria-label="Settings sections" className="-mt-2 flex gap-1 overflow-x-auto border-b">
        {SECTIONS.map((section) => (
          <a
            key={section.id}
            href={`#${section.id}`}
            className="-mb-px border-b-2 border-transparent px-3 py-2 text-[13px] font-medium whitespace-nowrap text-muted-foreground transition-colors hover:border-foreground/20 hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring"
          >
            {section.label}
          </a>
        ))}
      </nav>

      <SettingsSection
        id="profile"
        title="Profile"
        description="How other players see you. Usernames are unique and not case-sensitive."
      >
        <ProfileForm />
      </SettingsSection>

      <SettingsSection
        id="account"
        title="Account"
        description="Sign-in methods and active sessions."
      >
        {/* Reads ?linked / ?error after returning from Google. */}
        <Suspense fallback={<div className="h-40 animate-pulse rounded-md bg-surface-raised" />}>
          <AccountSection />
        </Suspense>
      </SettingsSection>

      <SettingsSection
        id="board"
        title="Board"
        description="Choose how every board in Chessway looks. Saved in this browser."
      >
        <BoardPreferencesForm />
      </SettingsSection>

      <SettingsSection
        id="system"
        title="System"
        description="Live status of the Chessway API, read from the health endpoint."
      >
        <BackendStatus />
      </SettingsSection>
    </div>
  );
}
