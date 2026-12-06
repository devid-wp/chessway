"use client";

import { ChevronLeft, ChevronRight, History, Loader2, SearchX } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";

import { EmptyState } from "@/components/page/empty-state";
import { Panel } from "@/components/page/panel";
import { Button } from "@/components/ui/button";
import { listGames } from "@/services/games";
import type { GamePage } from "@/types/api";

import { isImporting, useChessComConnection } from "../hooks/use-chesscom-connection";
import { filtersToParams, isFiltered, parseFilters, type GameFilters } from "../lib/filters";
import { ConnectChessCom } from "./connect-chesscom";
import { ConnectionCard } from "./connection-card";
import { GameFiltersBar } from "./game-filters";
import { GamesTable } from "./games-table";

const PAGE_SIZE = 25;

type ListState =
  | { status: "loading"; previous: GamePage | null }
  | { status: "error" }
  | { status: "ready"; page: GamePage };

/** "My Games": the Chess.com connection, its import status and the imported games. */
export function GamesView() {
  const searchParams = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const filters = useMemo(
    () => parseFilters(new URLSearchParams(searchParams.toString())),
    [searchParams],
  );
  const { state, refresh, replace } = useChessComConnection();
  const connection = state.status === "ready" ? state.connection : null;
  const [list, setList] = useState<ListState>({ status: "loading", previous: null });

  const setFilters = useCallback(
    (next: GameFilters) => {
      const query = filtersToParams(next).toString();
      router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
    },
    [pathname, router],
  );

  // Reload when filters change, and as an import adds games.
  const importedCount = connection?.games_imported;
  const username = connection?.username;
  useEffect(() => {
    if (!username) return;
    const controller = new AbortController();
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setList((current) => ({
      status: "loading",
      previous:
        current.status === "ready"
          ? current.page
          : current.status === "loading"
            ? current.previous
            : null,
    }));
    listGames({ ...filters, pageSize: PAGE_SIZE }, controller.signal)
      .then((page) => setList({ status: "ready", page }))
      .catch(() => {
        if (!controller.signal.aborted) setList({ status: "error" });
      });
    return () => controller.abort();
  }, [filters, username, importedCount]);

  if (state.status === "loading") {
    return (
      <Panel className="flex items-center justify-center gap-2 p-10 text-xs text-muted-foreground">
        <Loader2 aria-hidden className="size-4 animate-spin" />
        Loading your games…
      </Panel>
    );
  }
  if (state.status === "error") {
    return (
      <Panel>
        <EmptyState
          icon={History}
          title="Can't load your games"
          description="Chessway's server didn't respond. Check that the backend is running and try again."
          action={
            <Button variant="outline" onClick={() => void refresh()}>
              Try again
            </Button>
          }
        />
      </Panel>
    );
  }
  if (connection === null) {
    return <ConnectChessCom onConnected={replace} />;
  }

  const page =
    list.status === "ready" ? list.page : list.status === "loading" ? list.previous : null;
  const totalPages = page ? Math.max(1, Math.ceil(page.total / PAGE_SIZE)) : 1;

  return (
    <div className="flex flex-col gap-4">
      <ConnectionCard connection={connection} onChange={replace} />

      <Panel aria-label="Imported games" className="flex flex-col">
        <div className="border-b p-4">
          <GameFiltersBar filters={filters} onChange={setFilters} />
        </div>

        {list.status === "error" ? (
          <EmptyState
            compact
            icon={History}
            title="Can't load games"
            description="Try again in a moment."
          />
        ) : page === null ? (
          <div className="flex items-center justify-center gap-2 p-10 text-xs text-muted-foreground">
            <Loader2 aria-hidden className="size-4 animate-spin" />
            Loading games…
          </div>
        ) : page.items.length === 0 ? (
          isFiltered(filters) ? (
            <EmptyState
              compact
              icon={SearchX}
              title="No games match these filters"
              action={
                <Button variant="outline" onClick={() => setFilters({ q: "", page: 1 })}>
                  Clear filters
                </Button>
              }
            />
          ) : isImporting(connection) ? (
            <EmptyState
              compact
              icon={Loader2}
              title="Importing your games"
              description="Games appear here as each month of your history is imported."
            />
          ) : (
            <EmptyState
              compact
              icon={History}
              title="No games found"
              description="Chess.com has no public standard-chess games for this account yet. Variants (Chess960, Bughouse…) aren't imported."
            />
          )
        ) : (
          <>
            <div
              aria-busy={list.status === "loading"}
              className={list.status === "loading" ? "opacity-60" : undefined}
            >
              <GamesTable games={page.items} />
            </div>
            <nav
              aria-label="Pagination"
              className="flex items-center justify-between gap-3 border-t px-4 py-2.5 text-xs text-muted-foreground"
            >
              <span className="tabular">
                Showing {(page.page - 1) * PAGE_SIZE + 1}–
                {(page.page - 1) * PAGE_SIZE + page.items.length} of {page.total.toLocaleString()}{" "}
                games
              </span>
              <div className="flex items-center gap-1">
                <Button
                  variant="outline"
                  size="sm"
                  disabled={filters.page <= 1}
                  onClick={() => setFilters({ ...filters, page: filters.page - 1 })}
                >
                  <ChevronLeft aria-hidden />
                  Previous
                </Button>
                <span className="px-2 tabular">
                  Page {page.page} of {totalPages}
                </span>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={filters.page >= totalPages}
                  onClick={() => setFilters({ ...filters, page: filters.page + 1 })}
                >
                  Next
                  <ChevronRight aria-hidden />
                </Button>
              </div>
            </nav>
          </>
        )}
      </Panel>
    </div>
  );
}
