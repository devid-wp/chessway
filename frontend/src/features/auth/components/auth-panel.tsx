import type { ReactNode } from "react";

import { Panel } from "@/components/page/panel";

/** Shared frame of the public auth screens (sign-in, sign-up, recovery). */
export function AuthPanel({
  id,
  eyebrow,
  title,
  description,
  children,
}: {
  id: string;
  eyebrow: string;
  title: string;
  description?: ReactNode;
  children: ReactNode;
}) {
  return (
    <Panel aria-labelledby={id} className="flex flex-col gap-6 p-6 sm:p-8">
      <div className="flex flex-col gap-2">
        <p className="font-mono text-[11px] tracking-[0.14em] text-subtle-foreground uppercase">
          {eyebrow}
        </p>
        <h1 id={id} className="text-2xl font-semibold tracking-[-0.02em]">
          {title}
        </h1>
        {description && (
          <p className="text-sm leading-relaxed text-muted-foreground">{description}</p>
        )}
      </div>
      {children}
    </Panel>
  );
}

/** "or" separator between the password form and Google. */
export function AuthDivider() {
  return (
    <div className="flex items-center gap-3" role="separator" aria-label="or">
      <span className="h-px flex-1 bg-border" />
      <span className="font-mono text-[11px] tracking-[0.14em] text-subtle-foreground uppercase">
        or
      </span>
      <span className="h-px flex-1 bg-border" />
    </div>
  );
}

export const authLinkClass =
  "rounded font-medium text-foreground underline underline-offset-4 decoration-border-strong transition-colors hover:decoration-foreground focus-visible:outline-2 focus-visible:outline-ring";
