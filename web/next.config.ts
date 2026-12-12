import path from "node:path";
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  /* config options here */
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
