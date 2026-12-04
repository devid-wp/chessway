"use client";

import Link from "next/link";

import { Logo } from "@/components/brand/logo";
import { NavLink } from "@/components/shell/nav-link";
import { UserMenu } from "@/components/shell/user-menu";
import { primaryNav, settingsNav } from "@/config/navigation";

const groups = [
  { label: "Play", items: primaryNav.slice(0, 3) },
  { label: "Improve", items: primaryNav.slice(3) },
] as const;

/** Desktop navigation: icon rail at `md`, full sidebar from `lg`. */
export function AppSidebar() {
  return (
    <aside className="sticky top-0 hidden h-dvh shrink-0 flex-col border-r border-sidebar-border bg-sidebar md:flex md:w-[68px] lg:w-60">
      <div className="flex h-14 items-center px-[18px] lg:px-5">
        <Link
          href="/dashboard"
          aria-label="Chessway dashboard"
          className="rounded-md focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ring"
        >
          <Logo className="lg:hidden" compact />
          <Logo className="hidden lg:inline-flex" />
        </Link>
      </div>

      <nav aria-label="Primary" className="flex flex-1 flex-col gap-5 overflow-y-auto px-3 pt-3">
        {groups.map((group, index) => (
          <div key={group.label} className="flex flex-col gap-1">
            <p className="hidden px-2.5 pb-1 font-mono text-[10px] tracking-[0.14em] text-subtle-foreground uppercase lg:block">
              {group.label}
            </p>
            {index > 0 && (
              <div aria-hidden className="mx-2 mb-2 h-px bg-sidebar-border lg:hidden" />
            )}
            <ul className="flex flex-col gap-0.5">
              {group.items.map((item) => (
                <li key={item.href}>
                  <NavLink item={item} />
                </li>
              ))}
            </ul>
          </div>
        ))}
      </nav>

      <div className="flex flex-col gap-1 border-t border-sidebar-border p-3">
        <NavLink item={settingsNav} />
        <UserMenu variant="sidebar" />
      </div>
    </aside>
  );
}
