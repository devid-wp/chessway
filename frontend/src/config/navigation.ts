import {
  BookOpen,
  GraduationCap,
  LayoutDashboard,
  MessagesSquare,
  Microscope,
  Puzzle,
  Settings,
  Swords,
  type LucideIcon,
} from "lucide-react";

export interface NavItem {
  href: `/${string}`;
  label: string;
  /** Shorter label for tight spaces such as the mobile tab bar. */
  shortLabel?: string;
  description: string;
  icon: LucideIcon;
}

export const primaryNav = [
  {
    href: "/dashboard",
    label: "Dashboard",
    shortLabel: "Home",
    description: "Your games, progress and training at a glance.",
    icon: LayoutDashboard,
  },
  {
    href: "/play",
    label: "Play",
    description: "Start a game against a person or the engine.",
    icon: Swords,
  },
  {
    href: "/analyze",
    label: "Analyze",
    description: "Review games move by move with engine evaluation.",
    icon: Microscope,
  },
  {
    href: "/learn",
    label: "Learn",
    description: "Structured lessons on tactics, strategy and endgames.",
    icon: GraduationCap,
  },
  {
    href: "/openings",
    label: "Openings",
    description: "Build and drill your opening repertoire.",
    icon: BookOpen,
  },
  {
    href: "/puzzles",
    label: "Puzzles",
    description: "Sharpen calculation with rated tactical puzzles.",
    icon: Puzzle,
  },
  {
    href: "/coach",
    label: "AI Coach",
    shortLabel: "Coach",
    description: "Plain-language explanations of your games.",
    icon: MessagesSquare,
  },
] as const satisfies readonly NavItem[];

export const settingsNav = {
  href: "/settings",
  label: "Settings",
  description: "Profile, board appearance and preferences.",
  icon: Settings,
} as const satisfies NavItem;

/** Items pinned to the mobile tab bar; everything else lives in the "More" drawer. */
export const mobileTabHrefs: readonly NavItem["href"][] = [
  "/dashboard",
  "/play",
  "/analyze",
  "/puzzles",
];

const allNav: readonly NavItem[] = [...primaryNav, settingsNav];

export function isActive(pathname: string, href: string): boolean {
  return pathname === href || pathname.startsWith(`${href}/`);
}

export function findNavItem(pathname: string): NavItem | undefined {
  return allNav.find((item) => isActive(pathname, item.href));
}
