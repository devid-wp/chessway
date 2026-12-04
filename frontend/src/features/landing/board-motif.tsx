/**
 * Decorative, static board (Ruy Lopez after 3.Bb5). Not interactive and
 * intentionally free of chess logic — gameplay arrives in a later stage.
 */
const POSITION = "r1bqkbnr/pppp1ppp/2n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R";

const GLYPHS: Record<string, string> = {
  k: "♚",
  q: "♛",
  r: "♜",
  b: "♝",
  n: "♞",
  p: "♟",
};

function expandRank(rank: string): string[] {
  return [...rank].flatMap((char) =>
    /\d/.test(char) ? Array<string>(Number(char)).fill("") : [char],
  );
}

export function BoardMotif() {
  const squares = POSITION.split("/").flatMap(expandRank);

  return (
    <div
      aria-hidden
      className="grid aspect-square w-full max-w-md grid-cols-8 overflow-hidden rounded-xl shadow-[0_30px_60px_-30px_oklch(0.2_0.01_70/0.45)] ring-1 ring-foreground/10"
    >
      {squares.map((piece, index) => {
        const dark = (Math.floor(index / 8) + index) % 2 === 1;
        const white = piece !== "" && piece === piece.toUpperCase();
        return (
          <div
            key={index}
            className={`flex items-center justify-center text-[clamp(1rem,4.5vw,2.4rem)] leading-none select-none ${
              dark ? "bg-brass/70" : "bg-card"
            }`}
          >
            {piece && (
              <span
                className={
                  white
                    ? "text-card [-webkit-text-stroke:1px_var(--foreground)]"
                    : "text-foreground"
                }
              >
                {GLYPHS[piece.toLowerCase()]}
              </span>
            )}
          </div>
        );
      })}
    </div>
  );
}
