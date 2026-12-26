import type { NextConfig } from "next";
import { PHASE_DEVELOPMENT_SERVER } from "next/constants";

const api = process.env.REPOCLEW_API ?? "http://127.0.0.1:8000";

export default function config(phase: string): NextConfig {
  const shared: NextConfig = {
    reactStrictMode: true,
    // Folders with index.html: the only layout every static server resolves the same way.
    trailingSlash: true,
    skipTrailingSlashRedirect: true,
    poweredByHeader: false,
    devIndicators: false,
    images: { unoptimized: true },
    experimental: { optimizePackageImports: ["lucide-react", "radix-ui"] },
  };
  if (phase === PHASE_DEVELOPMENT_SERVER) {
    return { ...shared, rewrites: async () => [{ source: "/api/:path*", destination: `${api}/api/:path*` }] };
  }
  // scripts/build.mjs exports to a folder of its own and swaps it in.
  return { ...shared, output: "export", ...(process.env.REPOCLEW_OUT ? { distDir: process.env.REPOCLEW_OUT } : {}) };
}
