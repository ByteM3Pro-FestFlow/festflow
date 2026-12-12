// MapLibre își pornește worker-ul de la o adresă, nu din bundle, deci fișierul lui trebuie servit din public/.
import { copyFileSync, mkdirSync } from "node:fs";

const radacina = new URL("..", import.meta.url);
const tinta = new URL("public/maplibre/", radacina);
mkdirSync(tinta, { recursive: true });
const worker = "maplibre-gl-worker.mjs";
copyFileSync(new URL(`node_modules/maplibre-gl/dist/${worker}`, radacina), new URL(worker, tinta));
