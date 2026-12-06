"use client";

import { Plus, Search } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";

import { Logo } from "@/components/brand/logo";
import { SystemStatusIndicator } from "@/components/shell/system-status-indicator";
import { UserMenu } from "@/components/shell/user-menu";
import { buttonVariants } from "@/components/ui/button";
import { inputClass } from "@/components/ui/input";
import { findNavItem } from "@/config/navigation";
import { cn } from "@/lib/utils";

/** Compact top bar: location, system status and account controls. */
export function AppHeader() {
  const pathname = usePathname();
  const router = useRouter();
  const [query, setQuery] = useState("");
  const current = findNavItem(pathname);
  const onPlay = current?.href === "/play";

  return (
    <header className="sticky top-0 z-30 flex h-16 shrink-0 items-center gap-3 border-b bg-background/90 px-4 backdrop-blur-md supports-[backdrop-filter]:bg-background/75 sm:px-6">
      <Link
        href="/dashboard"
        aria-label="Chessway dashboard"
        className="rounded-md focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ring md:hidden"
      >
        <Logo />
      </Link>

      <form
        role="search"
        className="relative hidden max-w-md flex-1 md:block"
        onSubmit={(event) => {
          event.preventDefault();
          const q = query.trim();
          router.push(q ? `/games?q=${encodeURIComponent(q)}` : "/games");
        }}
      >
        <Search
          aria-hidden
          className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-subtle-foreground"
        />
        <label htmlFor="header-search" className="sr-only">
          Search your games
        </label>
        <input
          id="header-search"
          type="search"
          value={query}
          maxLength={100}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search games by opponent or opening…"
          className={cn(inputClass, "h-10 pl-10")}
        />
      </form>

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
