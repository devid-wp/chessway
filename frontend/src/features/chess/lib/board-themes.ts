export interface BoardTheme {
  id: "chessway" | "slate" | "walnut";
  name: string;
  light: string;
  dark: string;
}

export const BOARD_THEMES: readonly BoardTheme[] = [
  { id: "chessway", name: "Chessway", light: "oklch(0.84 0.03 120)", dark: "oklch(0.5 0.07 156)" },
  { id: "slate", name: "Slate", light: "oklch(0.82 0.015 240)", dark: "oklch(0.5 0.04 245)" },
  { id: "walnut", name: "Walnut", light: "oklch(0.85 0.05 80)", dark: "oklch(0.55 0.07 55)" },
];

export function getBoardTheme(id: string | undefined): BoardTheme {
  return BOARD_THEMES.find((theme) => theme.id === id) ?? BOARD_THEMES[0]!;
}
