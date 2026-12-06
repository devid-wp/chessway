"use client";

import { useBoardPreferences } from "@/features/chess/hooks/use-board-preferences";
import { BOARD_THEMES } from "@/features/chess/lib/board-themes";

/** Board theme and coordinate settings, stored in this browser. */
export function BoardPreferencesForm() {
  const [preferences, update] = useBoardPreferences();

  return (
    <div>
      <fieldset>
        <legend className="mb-2 text-xs text-muted-foreground">Board theme</legend>
        <div className="grid grid-cols-3 gap-3 sm:max-w-md">
          {BOARD_THEMES.map((theme) => (
            <label
              key={theme.id}
              className="group flex cursor-pointer flex-col gap-2 rounded-md border p-2 transition-colors hover:border-foreground/20 has-[:checked]:border-foreground/60 has-[:checked]:bg-surface-raised has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-ring"
            >
              <input
                type="radio"
                name="board-theme"
                value={theme.id}
                checked={preferences.theme === theme.id}
                onChange={() => update({ theme: theme.id })}
                className="sr-only"
              />
              <span
                aria-hidden
                className="grid aspect-square grid-cols-4 overflow-hidden rounded-[3px]"
              >
                {Array.from({ length: 16 }, (_, square) => (
                  <span
                    key={square}
                    style={{
                      background:
                        (Math.floor(square / 4) + square) % 2 === 0 ? theme.light : theme.dark,
                    }}
                  />
                ))}
              </span>
              <span className="text-center text-xs font-medium">{theme.name}</span>
            </label>
          ))}
        </div>
      </fieldset>
      <label className="mt-5 flex items-center gap-3 text-[13px]">
        <input
          type="checkbox"
          name="coordinates"
          checked={preferences.coordinates}
          onChange={(event) => update({ coordinates: event.target.checked })}
          className="size-4 accent-[var(--primary)]"
        />
        Show board coordinates
      </label>
    </div>
  );
}
