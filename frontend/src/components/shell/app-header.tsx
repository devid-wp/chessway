"use client";

import { Plus } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { Logo } from "@/components/brand/logo";
import { SystemStatusIndicator } from "@/components/shell/system-status-indicator";
import { UserMenu } from "@/components/shell/user-menu";
import { buttonVariants } from "@/components/ui/button";
import { findNavItem } from "@/config/navigation";
import { cn } from "@/lib/utils";

/** Compact top bar: location, system status and account controls. */
export function AppHeader() {
  const pathname = usePathname();
  const current = findNavItem(pathname);
  const onPlay = current?.href === "/play";

  return (
    <header className="sticky top-0 z-30 flex h-14 shrink-0 items-center gap-3 border-b bg-background/90 px-4 backdrop-blur-md supports-[backdrop-filter]:bg-background/75 sm:px-6">
      <Link
        href="/dashboard"
        aria-label="Chessway dashboard"
        className="rounded-md focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ring md:hidden"
      >
        <Logo />
      </Link>

      <nav aria-label="Breadcrumb" className="hidden min-w-0 md:block">
        <ol className="flex items-center gap-2 text-[13px]">
          <li className="text-subtle-foreground">Chessway</li>
          {current && (
            <>
              <li aria-hidden className="text-subtle-foreground/60">
                /
              </li>
              <li aria-current="page" className="truncate font-medium text-foreground">
                {current.label}
              </li>
            </>
          )}
        </ol>
      </nav>

      <div className="ml-auto flex items-center gap-1.5 sm:gap-2">
        <div className="hidden sm:block">
          <SystemStatusIndicator />
        </div>
        {!onPlay && (
          <Link
            href="/play"
            className={cn(
              buttonVariants({ size: "default" }),
              "hidden gap-1.5 pr-3 sm:inline-flex",
            )}
          >
            <Plus aria-hidden className="size-4" />
            New game
          </Link>
        )}
        <div aria-hidden className="mx-1 hidden h-5 w-px bg-border sm:block" />
        <UserMenu />
      </div>
    </header>
  );
}
