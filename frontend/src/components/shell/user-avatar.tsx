"use client";

import { useState } from "react";

import { initials } from "@/features/auth/lib/initials";
import { cn } from "@/lib/utils";

/**
 * Profile picture with an initials fallback. Only provider-hosted HTTPS URLs
 * reach the client (validated by the API); `no-referrer` keeps page URLs from
 * leaking to the image host.
 */
export function UserAvatar({
  name,
  src,
  className,
}: {
  name: string;
  src: string | null;
  className?: string;
}) {
  const [failedSrc, setFailedSrc] = useState<string | null>(null);
  const showImage = src !== null && failedSrc !== src;

  return (
    <span
      aria-hidden
      className={cn(
        "grid size-8 shrink-0 place-items-center overflow-hidden rounded-md bg-surface-raised font-mono text-[11px] font-semibold text-foreground ring-1 ring-white/10 ring-inset",
        className,
      )}
    >
      {showImage ? (
        // eslint-disable-next-line @next/next/no-img-element -- remote avatar, no optimization needed
        <img
          src={src}
          alt=""
          referrerPolicy="no-referrer"
          className="size-full object-cover"
          onError={() => setFailedSrc(src)}
        />
      ) : (
        initials(name)
      )}
    </span>
  );
}
