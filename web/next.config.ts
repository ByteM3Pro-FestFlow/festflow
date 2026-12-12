import path from "node:path";
import type { NextConfig } from "next";

// Se fixează la build: în imaginea Docker vine din web/Dockerfile, pe laptop din mediu sau implicit.
const SIMULATOR = (process.env.SIM_URL ?? "ws://127.0.0.1:8765/ws").replace(/^ws/, "http").replace(/\/ws$/, "");

const nextConfig: NextConfig = {
  // Serverul de sine stătător pe care îl copiază web/Dockerfile.
  output: "standalone",
  cacheComponents: true,
  // Camera de control a simulatorului, pe același domeniu. Calea /public/ îi spune simulatorului că cererea
  // vine din afară, deci cere PIN-ul operatorului (simulator/src/festflow_sim/server.py).
  async rewrites() {
    return [{ source: "/simulare/:cale*", destination: `${SIMULATOR}/public/:cale*` }];
  },
  async redirects() {
    return [{ source: "/simulare", destination: "/simulare/index.html", permanent: false }];
  },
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
