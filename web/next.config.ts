import path from "node:path";
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Serverul de sine stătător pe care îl copiază web/Dockerfile.
  output: "standalone",
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    // Rădăcina repo-ului, ca panoul să citească harta comună din map/.
    root: path.join(__dirname, ".."),
    rules: {
      "*.geojson": { type: "json" },
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
