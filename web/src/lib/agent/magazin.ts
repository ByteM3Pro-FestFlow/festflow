// Magazinul datelor de probă ale secțiunii „Agent”: tabloul, ascultătorii și comenzile, cu întârzierea unui server.
// Răspunsul vine după ~400 ms; o decizie acceptată devine aplicată după încă ~800 ms, iar una anulată trece prin
// „în anulare” și devine anulată tot după ~800 ms.
//
// Timerele sunt doar ale comenzilor deja trimise, o singură dată fiecare, și nu se opresc când pleacă ultimul
// ascultător: o comandă pornită se termină și actualizează tabloul chiar dacă omul a trecut între timp în altă
// secțiune, altfel butonul ei ar rămâne „Se anulează…” până la reîncărcare. Fără comenzi, nu rulează nimic.
// Ceasul se primește din afară (`programeaza`), ca testele să ruleze timerele când vor.
import { type Eveniment, aplica, asteaptaAccept } from "./stare.ts";
import type { ComenziAgent, Raspuns, TablouAgent } from "./tipuri";

export const RASPUNS_MS = 400;
export const EXECUTIE_MS = 800;

export type Programeaza = (ms: number, f: () => void) => void;

export function creeazaMagazin(initial: TablouAgent, programeaza: Programeaza) {
  let tablou = initial;
  const ascultatori = new Set<() => void>();

  /** `false` când evenimentul nu se mai potrivește (de exemplu, al doilea accept pentru aceeași decizie). */
  const trimite = (ev: Eveniment): boolean => {
    const nou = aplica(tablou, ev);
    if (nou === tablou) return false;
    tablou = nou;
    for (const f of ascultatori) f();
    return true;
  };

  const comanda = (ev: Eveniment, mesaj: string, apoi?: () => void) =>
    new Promise<Raspuns>((gata) =>
      programeaza(RASPUNS_MS, () => {
        if (!trimite(ev)) return gata({ ok: false, mesaj });
        apoi?.();
        gata({ ok: true });
      }),
    );

  const comenzi: ComenziAgent = {
    accepta: (decizieId) =>
      comanda({ fel: "accepta", decizieId }, "Decizia nu mai așteaptă acceptul.", () =>
        programeaza(EXECUTIE_MS, () => trimite({ fel: "executata", decizieId })),
      ),
    respinge: (decizieId) => comanda({ fel: "respinge", decizieId }, "Decizia nu mai așteaptă acceptul."),
    anuleaza: (decizieId) =>
      comanda({ fel: "anuleaza", decizieId }, "Decizia nu mai poate fi anulată.", () =>
        programeaza(EXECUTIE_MS, () => trimite({ fel: "anulata", decizieId })),
      ),
    schimbaModul: (mod) => comanda({ fel: "mod", mod }, "Agentul este deja în acest mod."),
    stergeRegula: (id) => comanda({ fel: "sterge_regula", id }, "Regula nu mai există."),
  };

  return {
    stare: () => tablou,
    abonare(f: () => void) {
      ascultatori.add(f);
      return () => {
        ascultatori.delete(f);
      };
    },
    comenzi,
    asteaptaAccept: () => asteaptaAccept(tablou),
  };
}
