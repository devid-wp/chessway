import type { Metadata } from "next";

import { PageHeader } from "@/components/page/page-header";
import { DEMO_PLAYER } from "@/demo/dashboard";
import { BoardPreferencesForm } from "@/features/settings/board-preferences-form";
import { fieldClass, SettingsSection } from "@/features/settings/settings-section";
import { BackendStatus } from "@/features/system-status/backend-status";

export const metadata: Metadata = { title: "Settings" };

const SECTIONS = [
  { id: "profile", label: "Profile" },
  { id: "board", label: "Board" },
  { id: "system", label: "System" },
] as const;

export default function SettingsPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Settings"
        title="Settings"
        description="Manage your profile, board appearance and preferences."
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
        description="Accounts arrive in the next stage. Until then these fields show the demo profile and can't be edited."
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="flex flex-col gap-1.5 text-xs text-muted-foreground">
            Display name
            <input className={fieldClass} defaultValue={DEMO_PLAYER.displayName} disabled />
          </label>
          <label className="flex flex-col gap-1.5 text-xs text-muted-foreground">
            Username
            <input className={fieldClass} defaultValue={DEMO_PLAYER.username} disabled />
          </label>
        </div>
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
