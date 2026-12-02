import type { NextConfig } from "next";

// STATIC_EXPORT=1 (make web-static, v23): plain files for a free static host. The one server route
// (the map worker, app/maplibre-worker/route.ts) is left out by page extension, and the worker is
// served as a file instead (NEXT_PUBLIC_MAPLIBRE_WORKER).
const staticExport = process.env.STATIC_EXPORT === "1";

const nextConfig: NextConfig = {
  ...(staticExport
    ? { output: "export" as const, images: { unoptimized: true }, pageExtensions: ["tsx"] }
    : { cacheComponents: true, partialPrefetching: true }),
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
