import { SiteFooter } from "@/components/layout/site-footer";
import { SiteHeader } from "@/components/layout/site-header";
import { siteConfig } from "@/config/site";
import { BoardMotif } from "@/features/landing/board-motif";
import { Pillars } from "@/features/landing/pillars";
import { BackendStatus } from "@/features/system-status/backend-status";

export default function HomePage() {
  return (
    <>
      <SiteHeader />
      <main className="mx-auto flex w-full max-w-6xl flex-1 flex-col gap-16 px-6 pt-6 pb-16 md:pt-12">
        <section className="grid items-center gap-12 md:grid-cols-[1.1fr_1fr]">
          <div className="flex flex-col gap-6">
            <p className="text-xs font-medium tracking-[0.25em] text-brass uppercase">
              Early preview
            </p>
            <h1 className="font-heading text-5xl leading-[1.05] tracking-tight text-balance sm:text-6xl lg:text-7xl">
              {siteConfig.tagline}
            </h1>
            <p className="max-w-md text-base leading-relaxed text-muted-foreground">
              {siteConfig.description}
            </p>
            <div className="max-w-md">
              <BackendStatus />
            </div>
          </div>
          <div className="flex justify-center md:justify-end">
            <BoardMotif />
          </div>
        </section>
        <Pillars />
      </main>
      <SiteFooter />
    </>
  );
}
