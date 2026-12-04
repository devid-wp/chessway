import type { ComponentProps } from "react";

import { cn } from "@/lib/utils";

/** The base raised surface used for every content block in the app. */
export function Panel({ className, ...props }: ComponentProps<"section">) {
  return (
    <section
      className={cn(
        "rounded-lg border bg-surface shadow-[inset_0_1px_0_oklch(1_0_0/3%)]",
        className,
      )}
      {...props}
    />
  );
}
