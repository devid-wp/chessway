import { ArrowUpRight, type LucideIcon } from "lucide-react";
import Link from "next/link";

export function QuickAction({
  href,
  title,
  description,
  icon: Icon,
  meta,
}: {
  href: string;
  title: string;
  description: string;
  icon: LucideIcon;
  meta?: string;
}) {
  return (
    <Link
      href={href}
      className="group relative flex items-start gap-3.5 rounded-lg border bg-surface p-4 transition-[border-color,background-color] duration-150 hover:border-primary/45 hover:bg-[color-mix(in_oklch,var(--surface),var(--primary)_5%)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
    >
      <span className="grid size-10 shrink-0 place-items-center rounded-md bg-surface-raised ring-1 ring-border transition-colors ring-inset group-hover:bg-primary/15 group-hover:ring-primary/30">
        <Icon
          aria-hidden
          strokeWidth={1.75}
          className="size-5 text-muted-foreground transition-colors group-hover:text-win"
        />
      </span>
      <span className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className="text-sm font-semibold">{title}</span>
        <span className="text-[13px] leading-snug text-muted-foreground">{description}</span>
        {meta && (
          <span className="mt-1.5 font-mono text-[11px] text-subtle-foreground">{meta}</span>
        )}
      </span>
      <ArrowUpRight
        aria-hidden
        className="size-4 shrink-0 text-subtle-foreground transition-[color,translate] duration-150 group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-foreground"
      />
    </Link>
  );
}
