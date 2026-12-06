import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { AnnotationFilter } from "@/components/chess/annotation-filter";
import { AnnotatedSan } from "@/components/chess/move-annotation";
import { MoveList } from "@/features/chess/components/move-list";
import { NO_FILTER, toggleKind } from "@/features/chess/lib/move-annotations";
import { parsePgn } from "@/features/chess/lib/notation";

import { MessageContent } from "./message-content";
import { VariationBlock } from "./variation-block";

const PGN = `[Event "x"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 Nf6 4. Ng5 d5 5. exd5 Nxd5 1-0`;
const parsed = parsePgn(PGN);
if (!parsed.ok) throw new Error(parsed.error);
const { record } = parsed.value;
const noop = () => undefined;

const html = (node: Parameters<typeof renderToStaticMarkup>[0]) => renderToStaticMarkup(node);

describe("annotation rendering", () => {
  it("renders the SAN with its symbol right next to it, brilliant moves in emerald", () => {
    const brilliant = html(createElement(AnnotatedSan, { san: "Bxf7", kind: "brilliant" }));
    expect(brilliant).toMatch(/Bxf7<span[^>]*>!!/);
    expect(brilliant).toContain("text-emerald-400");
    expect(brilliant).toContain("bg-emerald-500/15");
    expect(html(createElement(AnnotatedSan, { san: "Qxd4", kind: "blunder" }))).toMatch(
      /Qxd4<span[^>]*>\?\?/,
    );
    // Not brilliant → no emerald highlight; no annotation → just the move.
    expect(html(createElement(AnnotatedSan, { san: "Nf3", kind: "good" }))).not.toContain(
      "emerald",
    );
    expect(html(createElement(AnnotatedSan, { san: "e4" }))).not.toContain(
      '<span class="font-semibold',
    );
  });

  it("announces the annotation to screen readers", () => {
    expect(html(createElement(AnnotatedSan, { san: "a6", kind: "dubious" }))).toContain(
      "(Dubious)",
    );
  });
});

describe("move list", () => {
  const base = { moves: record.moves, initialFen: record.initialFen, ply: 3, onSelect: noop };
  const annotations = { 6: "blunder", 9: "brilliant" } as const;

  it("shows annotations after their moves and marks the selected ply", () => {
    const markup = html(createElement(MoveList, { ...base, annotations }));
    expect(markup).toMatch(/Nf6<span[^>]*>\?\?/);
    expect(markup).toMatch(/exd5<span[^>]*>!!/);
    expect(markup.match(/aria-current="step"/g)).toHaveLength(1);
    expect(markup).toMatch(/aria-current="step"[^>]*>(?:(?!<\/button>).)*Nf3/);
  });

  it("lists only the filtered plies, still labelled with their move numbers", () => {
    const markup = html(createElement(MoveList, { ...base, annotations, onlyPlies: [6, 9] }));
    expect(markup).toContain("Filtered moves");
    expect(markup).toContain("3…");
    expect(markup).toContain("5.");
    expect(markup).not.toContain("Nc6");
    expect(markup.match(/<button/g)).toHaveLength(2);
    expect(html(createElement(MoveList, { ...base, onlyPlies: [] }))).toContain(
      "No moves match this filter",
    );
  });
});

describe("annotation filter", () => {
  const counts = { brilliant: 1, good: 0, interesting: 0, dubious: 3, mistake: 0, blunder: 2 };
  it("shows every annotation with its count and disables empty ones", () => {
    const markup = html(
      createElement(AnnotationFilter, { filter: NO_FILTER, onChange: noop, counts }),
    );
    for (const symbol of ["!!", "!", "!?", "?!", "?", "??"])
      expect(markup).toContain(`>${symbol}<`);
    expect(markup.match(/disabled=""/g)).toHaveLength(3); // good, interesting, mistake
    expect(markup).not.toContain("Clear filter");
  });

  it("reflects pressed state and offers to clear", () => {
    const filter = toggleKind(NO_FILTER, "blunder");
    const markup = html(createElement(AnnotationFilter, { filter, onChange: noop, counts }));
    expect(markup).toContain('aria-pressed="true"');
    expect(markup).toContain("Clear filter");
  });
});

describe("coach message content", () => {
  const render = (content: string, ply = 8) =>
    html(
      createElement(MessageContent, {
        content,
        record,
        ply,
        previewFen: null,
        onGoToPly: noop,
        onPreview: noop,
      }),
    );

  it("links only moves that really are in the game", () => {
    const markup = render("Black erred with 3...Nf6 but not 3...Nd4, and 1.e4 started it.");
    const links = [...markup.matchAll(/<button[^>]*title="Show this position[^>]*>([^<]*)</g)].map(
      (m) => m[1],
    );
    expect(links).toEqual(["3...Nf6", "1.e4"]);
    expect(markup).toContain("3...Nd4"); // still shown, just not a link
  });

  it("renders a legal variation as clickable moves with their numbers", () => {
    const markup = render("```variation\nStockfish line: 5.exd5 Nxd5 6.Nxf7\n```", 8);
    expect(markup).toContain("Stockfish line");
    expect(markup).toContain("Nxf7");
    expect(markup.match(/aria-pressed/g)).toHaveLength(3);
    expect(markup).not.toContain("Couldn&#x27;t verify");
  });

  it("flags a variation that is not legal from the position discussed", () => {
    const markup = render("```variation\nIdea: 5.Qxd8+ Kxd8\n```", 8);
    expect(markup).toContain("verify this line");
    // Nothing is clickable (no legal prefix) and the model's moves are still visible.
    expect(markup).not.toContain("aria-pressed");
    expect(markup).toMatch(/line-through[^>]*>Qxd8</);
    expect(markup).toContain("Kxd8");
  });

  it("does not render HTML from the model", () => {
    const markup = render("<img src=x onerror=alert(1)> **bold**");
    expect(markup).not.toContain("<img");
    expect(markup).toContain("&lt;img");
    expect(markup).toContain("<strong");
  });
});

describe("variation block", () => {
  it("never turns non-move text into clickable moves", () => {
    const markup = html(
      createElement(VariationBlock, {
        body: "No moves here",
        startFens: [record.initialFen],
        previewFen: null,
        onPreview: noop,
      }),
    );
    // Not a line of moves: shown as unverified text, never as clickable moves.
    expect(markup).toContain("No");
    expect(markup).toContain("verify this line");
    expect(markup).not.toContain("<button");
  });
});
