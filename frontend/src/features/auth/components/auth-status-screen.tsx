import { RefreshCw } from "lucide-react";

import { LogoMark } from "@/components/brand/logo";
import { Button } from "@/components/ui/button";

/** Full-screen state shown while the session is resolved or when the API is down. */
export function AuthStatusScreen({
  variant,
  onRetry,
}: {
  variant: "loading" | "error";
  onRetry?: () => void;
}) {
  return (
    <div className="grid min-h-dvh place-items-center px-4">
      <div
        role="status"
        aria-live="polite"
        className="flex max-w-sm flex-col items-center gap-4 text-center"
      >
        <LogoMark className={variant === "loading" ? "size-10 animate-pulse" : "size-10"} />
        {variant === "loading" ? (
          <p className="text-sm text-muted-foreground">Checking your session…</p>
        ) : (
          <>
            <div className="flex flex-col gap-1.5">
              <p className="text-sm font-medium">Can&apos;t reach Chessway</p>
              <p className="text-[13px] leading-relaxed text-muted-foreground">
                The API is not responding, so your session can&apos;t be verified. Check that the
                backend is running, then try again.
              </p>
            </div>
            {onRetry && (
              <Button variant="outline" onClick={onRetry}>
                <RefreshCw aria-hidden />
                Try again
              </Button>
            )}
          </>
        )}
      </div>
    </div>
  );
}
