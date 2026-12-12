"use client";

// Datele secțiunii „Agent”. Deocamdată vin din datele de probă, iar comenzile le schimbă prin `aplica`, cu întârzierea
// unui server: răspunsul după ~400 ms, o decizie acceptată devine aplicată după încă ~800 ms, iar una anulată trece
// prin „în anulare” și devine anulată tot după ~800 ms. Starea este una pentru toată aplicația (numărul din bara
// laterală și pagina văd aceeași), deci rămâne și când omul trece prin alte secțiuni.
import { useSyncExternalStore } from "react";
import { TABLOU_PROBA } from "./date-proba";
import { type Eveniment, aplica, asteaptaAccept } from "./stare";
import type { ComenziAgent, Raspuns, TablouAgent } from "./tipuri";

const RASPUNS_MS = 400;
const EXECUTIE_MS = 800;

let tablou: TablouAgent = TABLOU_PROBA;
const ascultatori = new Set<() => void>();
const timere = new Set<ReturnType<typeof setTimeout>>();

function abonare(f: () => void) {
  ascultatori.add(f);
  return () => {
    ascultatori.delete(f);
    // Fără nicio pagină deschisă, nimic nu mai rulează în fundal.
    if (ascultatori.size === 0) {
      for (const t of timere) clearTimeout(t);
      timere.clear();
    }
  };
}

/** `false` când evenimentul nu se mai potrivește (de exemplu, al doilea accept pentru aceeași decizie). */
function trimite(ev: Eveniment): boolean {
  const nou = aplica(tablou, ev);
  if (nou === tablou) return false;
  tablou = nou;
  for (const f of ascultatori) f();
  return true;
}

const dupa = (ms: number, f: () => void) => {
  const t = setTimeout(() => {
    timere.delete(t);
    f();
  }, ms);
  timere.add(t);
};

const comanda = (ev: Eveniment, mesaj: string, apoi?: () => void) =>
  new Promise<Raspuns>((gata) =>
    dupa(RASPUNS_MS, () => {
      if (!trimite(ev)) return gata({ ok: false, mesaj });
      apoi?.();
      gata({ ok: true });
    }),
  );

const COMENZI: ComenziAgent = {
  accepta: (decizieId) =>
    comanda({ fel: "accepta", decizieId }, "Decizia nu mai așteaptă acceptul.", () =>
      dupa(EXECUTIE_MS, () => trimite({ fel: "executata", decizieId })),
    ),
  respinge: (decizieId) => comanda({ fel: "respinge", decizieId }, "Decizia nu mai așteaptă acceptul."),
  anuleaza: (decizieId) =>
    comanda({ fel: "anuleaza", decizieId }, "Decizia nu mai poate fi anulată.", () =>
      dupa(EXECUTIE_MS, () => trimite({ fel: "anulata", decizieId })),
    ),
  schimbaModul: (mod) => comanda({ fel: "mod", mod }, "Agentul este deja în acest mod."),
  stergeRegula: (id) => comanda({ fel: "sterge_regula", id }, "Regula nu mai există."),
};

export function useAgent(): { tablou: TablouAgent; comenzi: ComenziAgent; asteaptaAccept: number; sursa: "proba" } {
  const t = useSyncExternalStore(
    abonare,
    () => tablou,
    () => TABLOU_PROBA,
  );
  return { tablou: t, comenzi: COMENZI, asteaptaAccept: asteaptaAccept(t), sursa: "proba" };
}
