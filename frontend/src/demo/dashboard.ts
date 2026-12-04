/**
 * DEMO DATA — placeholder content for UI development only.
 *
 * Nothing here comes from the Chessway API. It exists so the dashboard can be
 * designed before accounts (Stage 1), game history (Stage 4) and training
 * (Stage 5) ship. Replace each export with a service call under
 * `src/services/` when the corresponding backend module is ready, and never
 * import this module from `src/services/`.
 */

export type GameResult = "win" | "draw" | "loss";

export interface DemoPlayer {
  displayName: string;
  username: string;
  initials: string;
  rating: number;
}

export interface DemoGame {
  id: string;
  opponent: { name: string; rating: number };
  color: "white" | "black";
  result: GameResult;
  /** Pre-formatted so rendering stays deterministic during prerendering. */
  date: string;
  timeControl: { label: string; category: "Bullet" | "Blitz" | "Rapid" | "Classical" };
  ratingChange: number;
  opening: string;
}

export interface DemoProgress {
  id: string;
  label: string;
  detail: string;
  completed: number;
  total: number;
  unit: string;
  href: `/${string}`;
}

export const DEMO_PLAYER: DemoPlayer = {
  displayName: "Alex",
  username: "alex.morgan",
  initials: "AM",
  rating: 1487,
};

/** Rating after each of the last 20 rated games, oldest first. */
export const DEMO_RATING_HISTORY: readonly number[] = [
  1452, 1460, 1455, 1449, 1458, 1466, 1461, 1470, 1464, 1471, 1478, 1472, 1469, 1476, 1483, 1479,
  1471, 1477, 1481, 1487,
];

export const DEMO_STATS = {
  rating: DEMO_PLAYER.rating,
  ratingChange30d: 23,
  ratingPeak: 1502,
  gamesPlayed: 312,
  gamesThisMonth: 41,
  gamesByCategory: [
    { category: "Blitz", count: 184 },
    { category: "Rapid", count: 96 },
    { category: "Bullet", count: 32 },
  ],
  record: { win: 168, draw: 27, loss: 117 },
  /** Most recent last. */
  lastResults: [
    "loss",
    "win",
    "draw",
    "win",
    "loss",
    "win",
    "win",
    "win",
    "win",
  ] as const satisfies readonly GameResult[],
  currentStreak: 4,
  bestStreak: 9,
} as const;

export const DEMO_RECENT_GAMES: readonly DemoGame[] = [
  {
    id: "g-1042",
    opponent: { name: "kasparov_fan88", rating: 1502 },
    color: "white",
    result: "win",
    date: "Today",
    timeControl: { label: "3+2", category: "Blitz" },
    ratingChange: 9,
    opening: "Ruy Lopez, Berlin Defense",
  },
  {
    id: "g-1041",
    opponent: { name: "endgame_eli", rating: 1466 },
    color: "black",
    result: "win",
    date: "Today",
    timeControl: { label: "3+2", category: "Blitz" },
    ratingChange: 6,
    opening: "Sicilian Defense, Najdorf",
  },
  {
    id: "g-1040",
    opponent: { name: "rookmaster", rating: 1531 },
    color: "white",
    result: "win",
    date: "Yesterday",
    timeControl: { label: "10+0", category: "Rapid" },
    ratingChange: 11,
    opening: "Queen's Gambit Declined",
  },
  {
    id: "g-1039",
    opponent: { name: "pawnstorm", rating: 1440 },
    color: "black",
    result: "win",
    date: "Dec 2",
    timeControl: { label: "10+0", category: "Rapid" },
    ratingChange: 5,
    opening: "Caro-Kann, Advance",
  },
  {
    id: "g-1038",
    opponent: { name: "the_fianchetto", rating: 1495 },
    color: "white",
    result: "loss",
    date: "Dec 1",
    timeControl: { label: "1+0", category: "Bullet" },
    ratingChange: -8,
    opening: "King's Indian Attack",
  },
];

export const DEMO_DAILY_PLAN = {
  completed: 5,
  total: 8,
  minutesTrained: 34,
  minutesGoal: 45,
} as const;

export const DEMO_PROGRESS: readonly DemoProgress[] = [
  {
    id: "puzzles",
    label: "Puzzles",
    detail: "Daily set · fork and pin themes",
    completed: 14,
    total: 20,
    unit: "solved",
    href: "/puzzles",
  },
  {
    id: "openings",
    label: "Opening study",
    detail: "Italian Game repertoire",
    completed: 9,
    total: 24,
    unit: "lines",
    href: "/openings",
  },
  {
    id: "lessons",
    label: "Lessons",
    detail: "Rook endgames fundamentals",
    completed: 3,
    total: 7,
    unit: "lessons",
    href: "/learn",
  },
];
