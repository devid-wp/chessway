"use client";

import { Menu } from "@base-ui/react/menu";
import { ChevronsUpDown, LogOut, Settings, UserRound } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { UserAvatar } from "@/components/shell/user-avatar";
import { useCurrentUser, useAuth } from "@/features/auth/auth-provider";
import { cn } from "@/lib/utils";

const itemClass =
  "flex h-8 cursor-default items-center gap-2.5 rounded-[5px] px-2 text-[13px] text-foreground outline-none select-none data-[disabled]:text-subtle-foreground data-[highlighted]:bg-accent [&_svg]:size-4 [&_svg]:text-muted-foreground";

/** Account controls for the signed-in user (rendered beneath <AuthGuard>). */
export function UserMenu({ variant = "avatar" }: { variant?: "avatar" | "sidebar" }) {
  const user = useCurrentUser();
  const { signOut } = useAuth();
  const router = useRouter();
  const [signingOut, setSigningOut] = useState(false);

  async function handleSignOut() {
    setSigningOut(true);
    try {
      await signOut();
    } finally {
      router.replace("/login");
    }
  }

  return (
    <Menu.Root>
      <Menu.Trigger
        aria-label={`Account menu for ${user.display_name}`}
        className={cn(
          "outline-none focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring",
          variant === "avatar"
            ? "rounded-md transition-opacity hover:opacity-90"
            : "flex w-full items-center gap-2.5 rounded-md p-1.5 text-left transition-colors hover:bg-sidebar-accent/70 data-[popup-open]:bg-sidebar-accent md:justify-center lg:justify-start",
        )}
      >
        <UserAvatar name={user.display_name} src={user.avatar_url} />
        {variant === "sidebar" && (
          <>
            <span className="flex min-w-0 flex-1 flex-col md:hidden lg:flex">
              <span className="truncate text-[13px] font-medium text-foreground">
                {user.display_name}
              </span>
              <span className="truncate font-mono text-[11px] text-subtle-foreground">
                @{user.username}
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
              <UserAvatar name={user.display_name} src={user.avatar_url} />
              <div className="min-w-0">
                <p className="truncate text-[13px] font-medium">{user.display_name}</p>
                <p className="truncate text-xs text-muted-foreground">@{user.username}</p>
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
            <Menu.Item className={itemClass} disabled={signingOut} onClick={handleSignOut}>
              <LogOut aria-hidden /> {signingOut ? "Signing out…" : "Sign out"}
            </Menu.Item>
          </Menu.Popup>
        </Menu.Positioner>
      </Menu.Portal>
    </Menu.Root>
  );
}
