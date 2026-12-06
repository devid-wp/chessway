"use client";

import { Dialog } from "@base-ui/react/dialog";
import { ChevronRight, Ellipsis, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";

import {
  isActive,
  mobileTabHrefs,
  primaryNav,
  settingsNav,
  type NavItem,
} from "@/config/navigation";
import { cn } from "@/lib/utils";

const tabs: readonly NavItem[] = primaryNav.filter((item) => mobileTabHrefs.includes(item.href));
const drawerItems: readonly NavItem[] = [...primaryNav, settingsNav];

const tabClass =
  "flex h-full flex-1 flex-col items-center justify-center gap-1 text-[11px] font-medium outline-none transition-colors focus-visible:bg-accent";

/** Bottom tab bar plus a "More" sheet for the remaining sections (below `md`). */
export function MobileNavigation() {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const moreActive = !tabs.some((tab) => isActive(pathname, tab.href));

  return (
    <>
      <nav
        aria-label="Primary"
        className="fixed inset-x-0 bottom-0 z-40 border-t bg-sidebar/95 pb-[env(safe-area-inset-bottom)] backdrop-blur-md md:hidden"
      >
        <ul className="flex h-16 items-stretch">
          {tabs.map((tab) => {
            const active = isActive(pathname, tab.href);
            const Icon = tab.icon;
            return (
              <li key={tab.href} className="flex flex-1">
                <Link
                  href={tab.href}
                  aria-current={active ? "page" : undefined}
                  className={cn(tabClass, active ? "text-foreground" : "text-subtle-foreground")}
                >
                  <span
                    className={cn(
                      "grid h-7 w-12 place-items-center rounded-full transition-colors",
                      active && "bg-accent",
                    )}
                  >
                    <Icon
                      aria-hidden
                      strokeWidth={1.75}
                      className={cn("size-5", active && "text-foreground")}
                    />
                  </span>
                  {tab.shortLabel ?? tab.label}
                </Link>
              </li>
            );
          })}
          <li className="flex flex-1">
            <Dialog.Root open={open} onOpenChange={setOpen}>
              <Dialog.Trigger
                className={cn(tabClass, moreActive ? "text-foreground" : "text-subtle-foreground")}
              >
                <span
                  className={cn(
                    "grid h-7 w-12 place-items-center rounded-full transition-colors",
                    moreActive && "bg-accent",
                  )}
                >
                  <Ellipsis aria-hidden className={cn("size-5", moreActive && "text-foreground")} />
                </span>
                More
              </Dialog.Trigger>
              <Dialog.Portal>
                <Dialog.Backdrop className="fixed inset-0 z-50 bg-black/60 transition-opacity duration-200 data-[ending-style]:opacity-0 data-[starting-style]:opacity-0" />
                <Dialog.Popup className="fixed inset-x-0 bottom-0 z-50 max-h-[85dvh] overflow-y-auto rounded-t-xl border-t bg-surface pb-[calc(env(safe-area-inset-bottom)+12px)] shadow-2xl transition-transform duration-250 ease-out outline-none data-[ending-style]:translate-y-full data-[starting-style]:translate-y-full">
                  <div className="sticky top-0 flex items-center justify-between border-b bg-surface px-5 py-3">
                    <Dialog.Title className="text-sm font-semibold">All sections</Dialog.Title>
                    <Dialog.Close
                      aria-label="Close menu"
                      className="grid size-9 place-items-center rounded-md text-muted-foreground hover:bg-accent hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring"
                    >
                      <X aria-hidden className="size-5" />
                    </Dialog.Close>
                  </div>
                  <ul className="flex flex-col p-2">
                    {drawerItems.map((item) => {
                      const active = isActive(pathname, item.href);
                      const Icon = item.icon;
                      return (
                        <li key={item.href}>
                          <Link
                            href={item.href}
                            onClick={() => setOpen(false)}
                            aria-current={active ? "page" : undefined}
                            className={cn(
                              "flex min-h-14 items-center gap-3.5 rounded-md px-3 py-2 outline-none focus-visible:bg-accent",
                              active ? "bg-accent" : "active:bg-accent",
                            )}
                          >
                            <span className="grid size-9 shrink-0 place-items-center rounded-md bg-surface-raised ring-1 ring-border ring-inset">
                              <Icon
                                aria-hidden
                                strokeWidth={1.75}
                                className={cn(
                                  "size-[18px]",
                                  active ? "text-foreground" : "text-muted-foreground",
                                )}
                              />
                            </span>
                            <span className="flex min-w-0 flex-1 flex-col">
                              <span className="text-sm font-medium">{item.label}</span>
                              <span className="truncate text-xs text-muted-foreground">
                                {item.description}
                              </span>
                            </span>
                            <ChevronRight
                              aria-hidden
                              className="size-4 shrink-0 text-subtle-foreground"
                            />
                          </Link>
                        </li>
                      );
                    })}
                  </ul>
                </Dialog.Popup>
              </Dialog.Portal>
            </Dialog.Root>
          </li>
        </ul>
      </nav>
    </>
  );
}
