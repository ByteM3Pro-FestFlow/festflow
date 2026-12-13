"use client";

// Datele secțiunii „Agent”, de pe server prin rutele panoului (`magazin.ts`). Starea este una pentru toată aplicația
// (numărul din bara laterală și pagina văd aceeași), deci rămâne și când omul trece prin alte secțiuni; o comandă
// trimisă se termină și dacă pagina nu mai e deschisă. Magazinul se creează abia la prima abonare: cu secțiunea
// oprită, nimeni nu se abonează și nu pleacă nicio cerere.
import { useSyncExternalStore } from "react";
import { creeazaMagazin, magazinLenes } from "./magazin";
import { numeLoc } from "./nume-loc";
import { TABLOU_GOL, asteaptaAccept } from "./stare";
import type { ComenziAgent, TablouAgent } from "./tipuri";
import { transportBrowser } from "./transport";

const magazin = magazinLenes(() =>
  creeazaMagazin(
    transportBrowser,
    {
      programeaza: (ms, f) => {
        const id = setTimeout(f, ms);
        return () => clearTimeout(id);
      },
      acum: () => Date.now(),
    },
    numeLoc,
  ),
);

export function useAgent(): { tablou: TablouAgent; comenzi: ComenziAgent; asteaptaAccept: number } {
  const t = useSyncExternalStore(magazin.abonare, magazin.stare, () => TABLOU_GOL);
  return { tablou: t, comenzi: magazin.comenzi, asteaptaAccept: asteaptaAccept(t) };
}

/** Salvează o regulă propusă în chat; regula intră în lista paginii din răspunsul rutei. */
export const adaugaRegula = (text: string) => magazin.adaugaRegula(text);
