import type { AnnotationKind, ErrorCategory, GamePhase, MoveEval } from "@/types/api";

/**
 * The one place that decides how move annotations look and read. Every surface
 * (move list, analysis panel, coach, insights) imports from here, so `Nf3!` is
 * always the same colour and wording. The verdicts themselves come from the
 * server's classifier; nothing here evaluates chess.
 */
export interface AnnotationStyle {
  kind: AnnotationKind;
  symbol: string;
  label: string;
  /** One line for legends and tooltips. */
  description: string;
  /** Text colour of the symbol. */
  text: string;
  /** Quiet tinted background + ring (chips, selected explanation). */
  chip: string;
}

export const ANNOTATIONS: Record<AnnotationKind, AnnotationStyle> = {
  brilliant: {
    kind: "brilliant",
    symbol: "!!",
    label: "Brilliant",
    description: "A real sacrifice that Stockfish backs and that no other move matches",
    text: "text-emerald-400",
    chip: "bg-emerald-500/10 ring-emerald-400/30",
  },
  good: {
    kind: "good",
    symbol: "!",
    label: "Good move",
    description: "Practically the only move that works",
    text: "text-info",
    chip: "bg-info/10 ring-info/25",
  },
  interesting: {
    kind: "interesting",
    symbol: "!?",
    label: "Interesting",
    description: "A sacrifice with compensation, or one that can't be fully confirmed",
    text: "text-violet-400",
    chip: "bg-violet-500/10 ring-violet-400/25",
  },
  dubious: {
    kind: "dubious",
    symbol: "?!",
    label: "Dubious",
    description: "Gives up a noticeable part of your winning chances",
    text: "text-draw",
    chip: "bg-draw/10 ring-draw/25",
  },
  mistake: {
    kind: "mistake",
    symbol: "?",
    label: "Mistake",
    description: "Loses a large part of your winning chances",
    text: "text-orange-400",
    chip: "bg-orange-500/10 ring-orange-400/25",
  },
  blunder: {
    kind: "blunder",
    symbol: "??",
    label: "Blunder",
    description: "Throws away the position",
    text: "text-loss",
    chip: "bg-loss/10 ring-loss/25",
  },
};

/** Display order everywhere: good news first, then errors by severity. */
export const ANNOTATION_ORDER: readonly AnnotationKind[] = [
  "brilliant",
  "good",
  "interesting",
  "dubious",
  "mistake",
  "blunder",
];

export const ERROR_KINDS: readonly AnnotationKind[] = ["dubious", "mistake", "blunder"];

export function annotationOf(move: Pick<MoveEval, "annotation"> | null | undefined) {
  return move?.annotation ? ANNOTATIONS[move.annotation] : null;
}

/** "Bxf7" + brilliant → "Bxf7!!". */
export function sanWithSymbol(san: string, kind: AnnotationKind | null | undefined): string {
  return kind ? `${san}${ANNOTATIONS[kind].symbol}` : san;
}

/** Ply → annotation, for the plies that carry one. */
export function annotationsByPly(
  moves: readonly MoveEval[] | null | undefined,
): Record<number, AnnotationKind> {
  const result: Record<number, AnnotationKind> = {};
  for (const move of moves ?? []) {
    if (move.annotation) result[move.ply] = move.annotation;
  }
  return result;
}

export type SideFilter = "all" | "mine";

export interface MoveFilter {
  /** Empty = no filtering by kind. */
  kinds: ReadonlySet<AnnotationKind>;
  side: SideFilter;
}

export const NO_FILTER: MoveFilter = { kinds: new Set(), side: "all" };

export const isFiltering = (filter: MoveFilter) => filter.kinds.size > 0 || filter.side === "mine";

/** The plies a filter keeps, in game order. */
export function filterPlies(
  moves: readonly MoveEval[],
  filter: MoveFilter,
  userColor: "white" | "black",
): number[] {
  return moves
    .filter((move) => {
      if (filter.side === "mine" && move.color !== userColor) return false;
      if (filter.kinds.size === 0) return true;
      return move.annotation !== null && filter.kinds.has(move.annotation);
    })
    .map((move) => move.ply);
}

export function toggleKind(filter: MoveFilter, kind: AnnotationKind): MoveFilter {
  const kinds = new Set(filter.kinds);
  if (kinds.has(kind)) kinds.delete(kind);
  else kinds.add(kind);
  return { ...filter, kinds };
}

export const CATEGORY_LABEL: Record<ErrorCategory, string> = {
  allowed_mate: "Allowed a forced mate",
  lost_material: "Lost material",
  missed_tactic: "Missed a tactic",
  threw_away_advantage: "Gave away an advantage",
  positional_slip: "Positional slips",
};

export const CATEGORY_HINT: Record<ErrorCategory, string> = {
  allowed_mate: "Check for forced mates against you before moving.",
  lost_material: "Before each move, ask what the opponent can capture afterwards.",
  missed_tactic: "Look at every check and capture first: Stockfish had one you skipped.",
  threw_away_advantage: "When ahead, simplify and keep your pieces protected.",
  positional_slip: "Quiet moves that slowly worsened the position.",
};

export const PHASE_LABEL: Record<GamePhase, string> = {
  opening: "Opening",
  middlegame: "Middlegame",
  endgame: "Endgame",
};
