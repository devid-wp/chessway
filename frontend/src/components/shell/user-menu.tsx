"use client";

import { Menu } from "@base-ui/react/menu";
import { ChevronsUpDown, LogIn, Settings, UserRound } from "lucide-react";
import Link from "next/link";

import { DEMO_PLAYER } from "@/demo/dashboard";
import { cn } from "@/lib/utils";

function Avatar({ className }: { className?: string }) {
  return (
    <span
      aria-hidden
      className={cn(
        "grid size-8 shrink-0 place-items-center rounded-md bg-[oklch(0.32_0.05_156)] font-mono text-[11px] font-semibold text-[oklch(0.9_0.05_150)] ring-1 ring-white/10 ring-inset",
        className,
      )}
    >
      {DEMO_PLAYER.initials}
    </span>
  );
}

const itemClass =
  "flex h-8 cursor-default items-center gap-2.5 rounded-[5px] px-2 text-[13px] text-foreground outline-none select-none data-[disabled]:text-subtle-foreground data-[highlighted]:bg-accent [&_svg]:size-4 [&_svg]:text-muted-foreground";

/**
 * Account controls. Accounts arrive in Stage 1, so this shows the demo profile
 * and a disabled sign-in entry rather than a fake session.
 */
export function UserMenu({ variant = "avatar" }: { variant?: "avatar" | "sidebar" }) {
  return (
    <Menu.Root>
      <Menu.Trigger
        aria-label="Account menu"
        className={cn(
          "outline-none focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring",
          variant === "avatar"
            ? "rounded-md transition-opacity hover:opacity-90"
            : "flex w-full items-center gap-2.5 rounded-md p-1.5 text-left transition-colors hover:bg-sidebar-accent/70 data-[popup-open]:bg-sidebar-accent md:justify-center lg:justify-start",
        )}
      >
        <Avatar />
        {variant === "sidebar" && (
          <>
            <span className="flex min-w-0 flex-1 flex-col md:hidden lg:flex">
              <span className="truncate text-[13px] font-medium text-foreground">
                {DEMO_PLAYER.displayName}
              </span>
              <span className="truncate font-mono text-[11px] text-subtle-foreground tabular">
                {DEMO_PLAYER.rating} · demo
              </span>
            </span>
            <ChevronsUpDown
              aria-hidden
              className="size-4 text-subtle-foreground md:hidden lg:block"
            />
          </>
        )}
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Positioner
          sideOffset={8}
          align={variant === "avatar" ? "end" : "start"}
          side={variant === "avatar" ? "bottom" : "top"}
          className="z-50"
        >
          <Menu.Popup className="min-w-56 origin-(--transform-origin) rounded-lg border bg-popover p-1 shadow-[0_16px_40px_-12px_oklch(0_0_0/60%)] transition-[opacity,scale] duration-150 outline-none data-[ending-style]:scale-95 data-[ending-style]:opacity-0 data-[starting-style]:scale-95 data-[starting-style]:opacity-0">
            <div className="flex items-center gap-2.5 px-2 pt-1.5 pb-2.5">
              <Avatar />
              <div className="min-w-0">
                <p className="truncate text-[13px] font-medium">{DEMO_PLAYER.displayName}</p>
                <p className="truncate text-xs text-muted-foreground">
                  @{DEMO_PLAYER.username} · demo profile
                </p>
              </div>
            </div>
            <Menu.Separator className="-mx-1 my-1 h-px bg-border" />
            <Menu.LinkItem
              closeOnClick
              className={itemClass}
              render={<Link href="/settings#profile" />}
            >
              <UserRound aria-hidden /> Profile
            </Menu.LinkItem>
            <Menu.LinkItem closeOnClick className={itemClass} render={<Link href="/settings" />}>
              <Settings aria-hidden /> Settings
            </Menu.LinkItem>
            <Menu.Separator className="-mx-1 my-1 h-px bg-border" />
            <Menu.Item disabled className={itemClass}>
              <LogIn aria-hidden /> Sign in
              <span className="ml-auto font-mono text-[10px] tracking-wider uppercase">Soon</span>
            </Menu.Item>
          </Menu.Popup>
        </Menu.Positioner>
      </Menu.Portal>
    </Menu.Root>
  );
}
