// Cât așteaptă fluxul live al secțiunii „Agent” până se redeschide, după ce a căzut: tot mai mult cât serverul nu
// răspunde, ca un server căzut să nu primească o cerere la fiecare secundă și jumătate.

/** Pauzele, în ordine; ultima se repetă. */
export const PAUZE_MS = [1500, 3000, 6000, 12000, 15000] as const;
/** O legătură care a ținut atât a fost bună: pauzele o iau de la capăt. */
export const STABILA_MS = 10_000;

export function creeazaReconectare() {
  let pas = 0;
  return {
    /** Pauza de dinaintea redeschiderii. `aTinut`: cât a stat deschisă legătura care a căzut, `null` dacă nu s-a deschis. */
    pauza(aTinut: number | null): number {
      if (aTinut !== null && aTinut >= STABILA_MS) pas = 0;
      const ms = PAUZE_MS[Math.min(pas, PAUZE_MS.length - 1)];
      pas++;
      return ms;
    },
  };
}
