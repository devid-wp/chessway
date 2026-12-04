"use client";

import { ArrowUpDown, Flag, Handshake, Plus } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import type { PlayerColor } from "@/features/chess/lib/types";

const name = (color: PlayerColor) => (color === "white" ? "White" : "Black");

/**
 * Flip, draw offer, resignation and new-game controls. Resigning and
 * abandoning need a second click; a draw offer is answered by the other side.
 */
export function GameControls({
  toMove,
  gameOver,
  drawOffer,
  onFlip,
  onOfferDraw,
  onAnswerDraw,
  onResign,
  onNewGame,
  onRematch,
}: {
  toMove: PlayerColor;
  gameOver: boolean;
  drawOffer: PlayerColor | null;
  onFlip: () => void;
  onOfferDraw: () => void;
  onAnswerDraw: (accept: boolean) => void;
  onResign: () => void;
  onNewGame: () => void;
  onRematch: () => void;
}) {
  const [confirm, setConfirm] = useState<"resign" | "abandon" | null>(null);

  if (drawOffer && !gameOver) {
    const responder = drawOffer === "white" ? "black" : "white";
    return (
      <div
        role="alertdialog"
        aria-labelledby="draw-offer"
        className="flex flex-col gap-3 rounded-md border border-draw/40 bg-draw/10 p-3"
      >
        <p id="draw-offer" className="text-[13px]">
          <span className="font-medium">{name(drawOffer)}</span> offers a draw. {name(responder)},
          do you accept?
        </p>
        <div className="grid grid-cols-2 gap-2">
          <Button type="button" onClick={() => onAnswerDraw(true)}>
            Accept draw
          </Button>
          <Button type="button" variant="outline" onClick={() => onAnswerDraw(false)}>
            Decline
          </Button>
        </div>
      </div>
    );
  }

  if (confirm) {
    const resign = confirm === "resign";
    return (
      <div
        role="alertdialog"
        aria-labelledby="confirm-text"
        className="flex flex-col gap-3 rounded-md border border-loss/40 bg-loss/10 p-3"
      >
        <p id="confirm-text" className="text-[13px]">
          {resign
            ? `Resign as ${name(toMove)}? ${name(toMove === "white" ? "black" : "white")} wins.`
            : "Abandon this game? It will not be saved."}
        </p>
        <div className="grid grid-cols-2 gap-2">
          <Button
            type="button"
            variant="destructive"
            onClick={() => {
              setConfirm(null);
              if (resign) onResign();
              else onNewGame();
            }}
          >
            {resign ? "Resign" : "Abandon"}
          </Button>
          <Button type="button" variant="outline" onClick={() => setConfirm(null)}>
            Cancel
          </Button>
        </div>
      </div>
    );
  }

  if (gameOver) {
    return (
      <div className="grid grid-cols-2 gap-2">
        <Button type="button" onClick={onRematch}>
          Play again
        </Button>
        <Button type="button" variant="outline" onClick={onNewGame}>
          <Plus aria-hidden />
          New game
        </Button>
        <Button type="button" variant="ghost" onClick={onFlip} className="col-span-2">
          <ArrowUpDown aria-hidden />
          Flip board
        </Button>
      </div>
    );
  }

  return (
    <div className="grid grid-cols-2 gap-2">
      <Button type="button" variant="outline" onClick={onFlip}>
        <ArrowUpDown aria-hidden />
        Flip board
      </Button>
      <Button type="button" variant="outline" onClick={onOfferDraw}>
        <Handshake aria-hidden />
        Offer draw
      </Button>
      <Button type="button" variant="outline" onClick={() => setConfirm("resign")}>
        <Flag aria-hidden />
        Resign
      </Button>
      <Button type="button" variant="outline" onClick={() => setConfirm("abandon")}>
        <Plus aria-hidden />
        New game
      </Button>
    </div>
  );
}
