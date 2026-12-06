import { Logo } from "@/components/brand/logo";
import { siteConfig } from "@/config/site";

/** Minimal frame for the public sign-in and registration screens. */
export default function AuthLayout({ children }: LayoutProps<"/">) {
  return (
    <div className="flex min-h-dvh flex-col">
      <header className="flex h-14 items-center px-4 sm:px-6">
        <Logo />
      </header>
      <main id="main" className="flex flex-1 items-start justify-center px-4 pt-10 pb-16 sm:pt-20">
        <div className="w-full max-w-[400px]">{children}</div>
      </main>
      <footer className="px-4 pb-6 text-center font-mono text-[11px] tracking-[0.14em] text-subtle-foreground uppercase">
        {siteConfig.motto.join(" · ")}
      </footer>
    </div>
  );
}
