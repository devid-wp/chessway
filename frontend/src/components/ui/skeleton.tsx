import type { ComponentProps } from "react";

import { cn } from "@/lib/utils";

/** Loading placeholder; announce loading state on the parent, not here. */
export function Skeleton({ className, ...props }: ComponentProps<"div">) {
  return (
    <div
      aria-hidden
      className={cn("animate-pulse rounded-md bg-surface-raised", className)}
      {...props}
    />
  );
}
