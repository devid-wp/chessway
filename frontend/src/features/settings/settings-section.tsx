import type { ReactNode } from "react";

import { Panel } from "@/components/page/panel";

export function SettingsSection({
  id,
  title,
  description,
  children,
}: {
  id: string;
  title: string;
  description: string;
  children: ReactNode;
}) {
  return (
    <Panel
      id={id}
      aria-labelledby={`${id}-title`}
      className="grid scroll-mt-20 gap-5 p-4 sm:p-5 md:grid-cols-[220px_minmax(0,1fr)] md:gap-8"
    >
      <div>
        <h2 id={`${id}-title`} className="text-sm font-semibold">
          {title}
        </h2>
        <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{description}</p>
      </div>
      <div className="min-w-0">{children}</div>
    </Panel>
  );
}

export const fieldClass =
  "h-9 w-full rounded-md border bg-background/50 px-3 text-sm text-foreground placeholder:text-subtle-foreground disabled:cursor-not-allowed disabled:opacity-70";
