"use client";

import { useSyncExternalStore } from "react";

const LAT = "(min-width: 1024px)";
const asculta = (gata: () => void) => {
  const m = window.matchMedia(LAT);
  m.addEventListener("change", gata);
  return () => m.removeEventListener("change", gata);
};

/**
 * Harta simulării, aceeași pe fiecare pagină: camera de control a simulatorului (/simulare), în modul de
 * vizualizare, cu tot ce are ea: oamenii, lista de standuri, activări și atracții, legenda și cifrele serii.
 * Pe un ecran îngust încape doar harta. Controlul cere PIN-ul operatorului, din butonul ei „Control cu PIN”.
 */
export function HartaSimularii() {
  const lat = useSyncExternalStore(asculta, () => window.matchMedia(LAT).matches, () => true);
  return (
    <section aria-label="Harta simulării" className="flex min-w-0 flex-col gap-2">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h2 className="font-heading text-base">Harta simulării</h2>
        <a
          href="/simulare"
          className="rounded-sm text-sm text-muted-foreground underline-offset-4 outline-none hover:text-foreground hover:underline focus-visible:ring-2 focus-visible:ring-ring"
        >
          Deschide pe tot ecranul
        </a>
      </div>
      <iframe
        key={lat ? "tot" : "harta"}
        src={lat ? "/simulare/index.html" : "/simulare/index.html?doar-harta=1"}
        title="Harta simulării: toți oamenii, standurile, activările și atracțiile"
        className="h-[clamp(520px,82svh,920px)] w-full rounded-lg bg-background ring-1 ring-foreground/8"
      />
      <p className="text-sm text-muted-foreground">
        Toți oamenii simulați și toate punctele de pe hartă, ca în camera de control. Mai jos este ce măsoară telefoanele
        cu aplicația, scalat la oameni.
      </p>
    </section>
  );
}
