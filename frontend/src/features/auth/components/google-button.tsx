import { cn } from "@/lib/utils";

/** Google's "G" mark, as required by its sign-in branding guidelines. */
function GoogleMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 48 48" aria-hidden className={cn("size-[18px] shrink-0", className)}>
      <path
        fill="#FFC107"
        d="M43.6 20.1H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34.1 6.1 29.3 4 24 4 13 4 4 13 4 24s9 20 20 20 20-9 20-20c0-1.3-.1-2.6-.4-3.9z"
      />
      <path
        fill="#FF3D00"
        d="m6.3 14.7 6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34.1 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z"
      />
      <path
        fill="#4CAF50"
        d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-7.9l-6.5 5C9.5 39.6 16.2 44 24 44z"
      />
      <path
        fill="#1976D2"
        d="M43.6 20.1H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.6-.4-3.9z"
      />
    </svg>
  );
}

/**
 * A plain link: sign-in is a full-page navigation through the API, which
 * redirects to Google and back. `aria-disabled` renders the unavailable state.
 */
export function GoogleButton({
  href,
  label = "Continue with Google",
  disabled = false,
}: {
  href: string;
  label?: string;
  disabled?: boolean;
}) {
  const className =
    "inline-flex h-11 w-full items-center justify-center gap-3 rounded-md border bg-foreground px-4 text-sm font-medium text-background transition-colors hover:bg-foreground/90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring";
  if (disabled) {
    return (
      <span aria-disabled className={cn(className, "cursor-not-allowed opacity-50")}>
        <GoogleMark />
        {label}
      </span>
    );
  }
  return (
    <a href={href} className={className}>
      <GoogleMark />
      {label}
    </a>
  );
}
