import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  // The browser suite starts its own dev server (`playwright.config.ts`) beside
  // a developer's; each needs its own build directory, or the two corrupt it.
  distDir: process.env.NEXT_DIST_DIR ?? ".next",
  // Hide the Next.js dev-mode indicator (the floating "N" badge). It only ever
  // shows under `next dev`; production (`next start`) never renders it.
  devIndicators: false,
  // Keep production builds reliable on small Docker Desktop/WSL2 VMs. The
  // application is compact, so extra build workers add memory pressure without
  // materially improving throughput.
  experimental: {
    cpus: 1,
    // A page visited in the last five minutes opens again without asking the
    // server for its shell (every route is dynamic for the CSP nonce, so the
    // default asks each time). The shell holds no data: each page reads its
    // own (`useResource`, `useCachedResource`).
    staleTimes: { dynamic: 300 },
  },
  transpilePackages: ["@dw/ui", "@dw/contracts", "@dw/api-client"],
};

export default nextConfig;
