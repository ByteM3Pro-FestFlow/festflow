"use client";

import { type ReactNode, useState } from "react";
import { ContinuousTabs } from "@/components/continuous-tabs";

const VEDERI = [
  { id: "simulare", label: "Simularea" },
  { id: "masurat", label: "Ce măsoară telefoanele" },
];

/**
 * Harta de pe fiecare pagină este, implicit, chiar harta din camera de control a simulatorului (/simulare):
 * aceeași desenare și aceiași oameni. Harta cu ce măsoară telefoanele și cu estimările pe zone rămâne la un clic.
 */
export function DouaHarti({ children, faraSimulare = false }: { children: ReactNode; faraSimulare?: boolean }) {
  const [vedere, setVedere] = useState("simulare");
  if (faraSimulare) return <>{children}</>;
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <ContinuousTabs label="Ce hartă vezi" tabs={VEDERI} active={vedere} onChange={setVedere} />
        {vedere === "simulare" && (
          <a
            href="/simulare"
            className="rounded-sm text-sm text-muted-foreground underline-offset-4 outline-none hover:text-foreground hover:underline focus-visible:ring-2 focus-visible:ring-ring"
          >
            Deschide camera de control
          </a>
        )}
      </div>
      {vedere === "simulare" ? (
        <>
          <iframe
            src="/simulare/index.html?doar-harta=1"
            title="Harta simulării: toți oamenii din incintă"
            className="aspect-[5/4] w-full rounded-lg bg-background ring-1 ring-foreground/8"
          />
          <p className="text-sm text-muted-foreground">
            Toți oamenii simulați, ca în camera de control. Cifrele din carduri sunt ce măsoară telefoanele cu aplicația,
            scalat la oameni.
          </p>
        </>
      ) : (
        children
      )}
    </div>
  );
}
