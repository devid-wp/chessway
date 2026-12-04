import { siteConfig } from "@/config/site";

export function Logo() {
  return (
    <span className="inline-flex items-center gap-2.5">
      {/* eslint-disable-next-line @next/next/no-img-element -- static SVG mark */}
      <img src="/icon.svg" alt="" width={28} height={28} className="rounded-md" />
      <span className="font-heading text-2xl leading-none tracking-tight">{siteConfig.name}</span>
    </span>
  );
}
