import { ANNOTATIONS } from "@/features/chess/lib/move-annotations";
import { cn } from "@/lib/utils";
import type { AnnotationKind } from "@/types/api";

/** The `!!` / `?` after a move: semantic colour, emerald highlight for brilliant moves. */
export function AnnotationMark({ kind, className }: { kind: AnnotationKind; className?: string }) {
  const style = ANNOTATIONS[kind];
  return (
    <span
      title={`${style.label}: ${style.description}`}
      className={cn(
        "font-semibold",
        style.text,
        kind === "brilliant" && "rounded-sm bg-emerald-500/15 px-0.5",
        className,
      )}
    >
      {style.symbol}
      <span className="sr-only"> ({style.label})</span>
    </span>
  );
}

/** SAN followed by its annotation: `Bxf7!!`. Plain SAN when there is no annotation. */
export function AnnotatedSan({
  san,
  kind,
  className,
}: {
  san: string;
  kind?: AnnotationKind | null;
  className?: string;
}) {
  return (
    <span className={cn("font-mono", className)}>
      {san}
      {kind && <AnnotationMark kind={kind} />}
    </span>
  );
}
