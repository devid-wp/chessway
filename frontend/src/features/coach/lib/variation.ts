import { Chess } from "chess.js";

import { bareSan } from "./message-parse";

export interface ParsedVariation {
  label: string | null;
  sans: string[];
}

const RESULT = /^(1-0|0-1|1\/2-1\/2|\*)$/;
const NUMBER = /^\d{1,3}(\.\.\.|…|\.)?/;

/** "Stockfish line: 14.Nf3 Nc6 15.Bb5" → label + bare SAN moves (numbers and marks removed). */
export function parseVariation(body: string): ParsedVariation {
  let label: string | null = null;
  let moves = body;
  const colon = /^\s*([^:\n]{1,60}):\s*(.*)$/s.exec(body);
  if (colon && !/\d+(\.\.\.|…|\.)/.test(colon[1] ?? "")) {
    label = (colon[1] ?? "").trim();
    moves = colon[2] ?? "";
  }
  const sans = moves
    .replace(/[()[\]]/g, " ")
    .split(/\s+/)
    .filter((token) => !RESULT.test(token)) // before numbers are stripped: "1-0" is not "1."
    .map((token) => token.replace(NUMBER, ""))
    .filter((token) => token !== "" && token !== "..." && token !== "…")
    .map(bareSan);
  return { label, sans };
}

export interface VariationStep {
  /** The move in the standard form of the rules engine (with +/# marks). */
  san: string;
  from: string;
  to: string;
  /** Number shown with the move ("14." / "14...") */
  label: string;
  /** Position after this move. */
  fen: string;
}

export type VariationResult =
  | { ok: true; startFen: string; steps: VariationStep[] }
  | { ok: false; startFen: string; steps: VariationStep[]; failedSan: string };

function play(startFen: string, sans: readonly string[]): VariationResult {
  const chess = new Chess(startFen);
  const fields = startFen.split(" ");
  let number = Number(fields[5]) || 1;
  let white = fields[1] !== "b";
  const steps: VariationStep[] = [];
  for (const san of sans) {
    let move;
    try {
      move = chess.move(san);
    } catch {
      return { ok: false, startFen, steps, failedSan: san };
    }
    steps.push({
      san: move.san,
      from: move.from,
      to: move.to,
      label: white ? `${number}.` : `${number}...`,
      fen: chess.fen(),
    });
    if (!white) number += 1;
    white = !white;
  }
  return { ok: true, startFen, steps };
}

/**
 * Replays a variation with the rules engine. The coach may start a line from the position
 * it was asked about or from the one before the last move, so each candidate start is
 * tried and the first from which every move is legal wins. A line that is legal from none
 * is reported as unverified instead of being shown as if it were real.
 */
export function playVariation(
  startFens: readonly string[],
  sans: readonly string[],
): VariationResult | null {
  if (sans.length === 0 || startFens.length === 0) return null;
  let best: VariationResult | null = null;
  for (const fen of new Set(startFens)) {
    let result: VariationResult;
    try {
      result = play(fen, sans);
    } catch {
      continue; // not a valid FEN
    }
    if (result.ok) return result;
    if (best === null || result.steps.length > best.steps.length) best = result;
  }
  return best;
}
