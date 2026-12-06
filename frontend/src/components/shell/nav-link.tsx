"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import type { NavItem } from "@/config/navigation";
import { isActive } from "@/config/navigation";
import { cn } from "@/lib/utils";

/** Sidebar link. Collapses to an icon-only rail between `md` and `lg`. */
export function NavLink({ item }: { item: NavItem }) {
  const pathname = usePathname();
  const active = isActive(pathname, item.href);
  const Icon = item.icon;

  return (
    <Link
      href={item.href}
      aria-current={active ? "page" : undefined}
      title={item.label}
      className={cn(
        "group relative flex h-9 items-center gap-3 rounded-md px-2.5 text-[13px] font-medium text-sidebar-foreground transition-colors duration-150",
        "hover:bg-sidebar-accent/70 hover:text-foreground",
        "focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring",
        "md:justify-center lg:justify-start",
        active && "bg-sidebar-accent text-foreground",
      )}
    >
      <span
        aria-hidden
        className={cn(
          "absolute top-1/2 -left-3 h-4 w-[3px] -translate-y-1/2 rounded-r-[2px] bg-foreground transition-opacity",
          active ? "opacity-100" : "opacity-0",
        )}
      />
      <Icon
        aria-hidden
        strokeWidth={1.75}
        className={cn(
          "size-[18px] shrink-0 transition-colors",
          active ? "text-foreground" : "text-subtle-foreground group-hover:text-muted-foreground",
        )}
      />
      <span className="truncate md:sr-only lg:not-sr-only">{item.label}</span>
    </Link>
  );
}
