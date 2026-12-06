import { Check, Circle, X } from "lucide-react";

import type { PasswordCheck } from "@/features/auth/lib/password";
import { cn } from "@/lib/utils";

/** Live checklist under a new-password field. */
export function PasswordRequirements({
  id,
  checks,
  touched,
}: {
  id: string;
  checks: PasswordCheck[];
  /** Show unmet rules as failures (after the user typed or submitted). */
  touched: boolean;
}) {
  return (
    <ul id={id} className="flex flex-col gap-1" aria-label="Password requirements">
      {checks.map((check) => {
        const Icon = check.met ? Check : touched ? X : Circle;
        return (
          <li
            key={check.id}
            className={cn(
              "flex items-center gap-2 text-[11px]",
              check.met ? "text-win" : touched ? "text-loss" : "text-subtle-foreground",
            )}
          >
            <Icon aria-hidden className="size-3 shrink-0" />
            <span>
              {check.label}
              <span className="sr-only">{check.met ? " (met)" : " (not met)"}</span>
            </span>
          </li>
        );
      })}
      <li className="flex items-center gap-2 text-[11px] text-subtle-foreground">
        <Circle aria-hidden className="size-3 shrink-0" />
        Not a commonly used password
      </li>
    </ul>
  );
}
