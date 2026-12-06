import { ANNOTATIONS, sanWithSymbol } from "@/features/chess/lib/move-annotations";
import type { CoachIntent, MoveEval } from "@/types/api";

export interface Suggestion {
  intent: CoachIntent;
  /** Button text, and the question sent to the coach. */
  question: string;
}

const MAX = 5;

/**
 * Questions worth asking about the position on the board. They depend on what the engine
 * actually said about the move that led here, so a blunder gets "why was it bad" and a
 * brilliancy gets "why was it brilliant", and nothing suggests praise for a plain move.
 */
export function suggestionsFor(move: MoveEval | null): Suggestion[] {
  const result: Suggestion[] = [];
  if (move?.san) {
    const label = sanWithSymbol(move.san, move.annotation);
    const style = move.annotation ? ANNOTATIONS[move.annotation] : null;
    if (
      move.annotation === "dubious" ||
      move.annotation === "mistake" ||
      move.annotation === "blunder"
    ) {
      result.push({
        intent: "why_bad",
        question: `Why was ${label} ${move.annotation === "dubious" ? "dubious" : `a ${style?.label.toLowerCase()}`}?`,
      });
    } else if (style) {
      result.push({
        intent: "why_brilliant",
        question: `Why is ${label} rated "${style.label.toLowerCase()}"?`,
      });
    }
    if (move.best_move_san && move.best_move_uci !== move.uci) {
      result.push({
        intent: "compare_best",
        question: `How does ${move.san} compare with Stockfish's ${move.best_move_san}?`,
      });
    }
  }
  result.push(
    { intent: "threats", question: "What are the threats in this position?" },
    { intent: "ideas", question: "What are the key positional ideas here?" },
    { intent: "alternatives", question: "What other continuations should I consider?" },
    { intent: "similar_advice", question: "How should I handle positions like this?" },
  );
  return result.slice(0, MAX);
}
