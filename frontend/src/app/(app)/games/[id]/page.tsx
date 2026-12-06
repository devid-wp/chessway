import type { Metadata } from "next";

import { GameReview } from "@/features/games/components/game-review";

export const metadata: Metadata = { title: "Game review" };

export default async function GamePage({ params, searchParams }: PageProps<"/games/[id]">) {
  const [{ id }, query] = await Promise.all([params, searchParams]);
  const raw = Array.isArray(query.ply) ? query.ply[0] : query.ply;
  const ply = Number.parseInt(raw ?? "0", 10);
  return <GameReview key={id} id={id} startPly={Number.isFinite(ply) && ply > 0 ? ply : 0} />;
}
