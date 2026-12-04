import type { NextConfig } from "next";

/**
 * Where the Next.js server forwards `/api/*` requests.
 * Server-only: `http://localhost:8000` locally, `http://backend:8000` in Docker.
 * Note: rewrites are resolved when the server starts (dev) or at build time
 * (production build), so set this before `next build` for production images.
 */
const apiProxyTarget = process.env.API_PROXY_TARGET ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiProxyTarget}/api/:path*` }];
  },
};

export default nextConfig;
