import { CircleAlert, CircleCheck } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

export function FormNotice({
  tone,
  children,
  className,
}: {
  tone: "error" | "success" | "info";
  children: ReactNode;
  className?: string;
}) {
  const Icon = tone === "success" ? CircleCheck : CircleAlert;
  return (
    <div
      role={tone === "error" ? "alert" : "status"}
      className={cn(
        "flex items-start gap-2.5 rounded-md border px-3 py-2.5 text-[13px] leading-relaxed",
        tone === "error" && "border-loss/30 bg-loss/10 text-foreground",
        tone === "success" && "border-win/30 bg-win/10 text-foreground",
        tone === "info" && "bg-surface-raised text-muted-foreground",
        className,
      )}
    >
      <Icon
        aria-hidden
        className={cn(
          "mt-0.5 size-4 shrink-0",
          tone === "error" && "text-loss",
          tone === "success" && "text-win",
          tone === "info" && "text-muted-foreground",
        )}
      />
      <div className="min-w-0">{children}</div>
    </div>
  );
}
