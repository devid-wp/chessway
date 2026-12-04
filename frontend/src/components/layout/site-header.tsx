import { Logo } from "@/components/layout/logo";
import { siteConfig } from "@/config/site";

export function SiteHeader() {
  return (
    <header className="mx-auto flex w-full max-w-6xl items-center justify-between px-6 py-6">
      <Logo />
      <p className="hidden text-xs font-medium tracking-[0.25em] text-muted-foreground uppercase sm:block">
        {siteConfig.motto.join(" · ")}
      </p>
    </header>
  );
}
