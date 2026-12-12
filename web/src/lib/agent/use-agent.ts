"use client";

// Datele secțiunii „Agent”. Deocamdată vin din datele de probă, prin magazinul din `magazin.ts`, cu întârzierea unui
// server. Starea este una pentru toată aplicația (numărul din bara laterală și pagina văd aceeași), deci rămâne și
// când omul trece prin alte secțiuni; o comandă trimisă se termină și dacă pagina nu mai e deschisă.
import { useSyncExternalStore } from "react";
import { TABLOU_PROBA } from "./date-proba";
import { creeazaMagazin } from "./magazin";
import { asteaptaAccept } from "./stare";
import type { ComenziAgent, TablouAgent } from "./tipuri";

const magazin = creeazaMagazin(TABLOU_PROBA, (ms, f) => {
  setTimeout(f, ms);
});

export function useAgent(): { tablou: TablouAgent; comenzi: ComenziAgent; asteaptaAccept: number; sursa: "proba" } {
  const t = useSyncExternalStore(magazin.abonare, magazin.stare, () => TABLOU_PROBA);
  return { tablou: t, comenzi: magazin.comenzi, asteaptaAccept: asteaptaAccept(t), sursa: "proba" };
}
