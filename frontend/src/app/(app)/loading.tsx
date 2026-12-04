/** Shown while a section's content streams in. Mirrors the PageHeader + grid layout. */
export default function Loading() {
  return (
    <div role="status" aria-live="polite" className="flex flex-col gap-8">
      <span className="sr-only">Loading…</span>
      <div className="flex flex-col gap-2.5">
        <div className="h-3 w-24 animate-pulse rounded bg-surface-raised" />
        <div className="h-7 w-64 animate-pulse rounded bg-surface-raised" />
        <div className="h-4 w-full max-w-md animate-pulse rounded bg-surface" />
      </div>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {Array.from({ length: 4 }, (_, index) => (
          <div key={index} className="h-32 animate-pulse rounded-lg border bg-surface" />
        ))}
      </div>
      <div className="h-72 animate-pulse rounded-lg border bg-surface" />
    </div>
  );
}
