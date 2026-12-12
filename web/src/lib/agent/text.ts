// Textele comune ale secțiunii „Agent”, ca toate cardurile să spună la fel aceleași lucruri.
import type { Cifra, Decizie, ModAgent, StareActiune } from "./tipuri";

export const STARI: Record<StareActiune, string> = {
  propusa: "Așteaptă acceptul",
  in_executie: "Se aplică",
  aplicata: "Aplicată",
  refuzata: "Oprită de o limită",
  respinsa: "Respinsă",
  anulata: "Anulată",
  expirata: "Expirată",
  esuata: "Eșuată",
};

export const MODURI: { id: ModAgent; nume: string }[] = [
  { id: "oprit", nume: "Oprit" },
  { id: "supravegheat", nume: "Supravegheat" },
  { id: "autonom", nume: "Autonom" },
];

/** O cifră despre vizitatori, cum se arată: sub 10 telefoane „prea puțini”, lipsă o liniuță. */
export function textCifra(c: Cifra, unitate?: string): string {
  if (c.fel === "ascuns") return "prea puțini";
  if (c.fel === "lipsa") return "–";
  const n = c.n.toLocaleString("ro-RO");
  return unitate ? `${n} ${unitate}` : n;
}

/** O durată în secunde: „45 s”, „9 min”, „1 min 35 s”. */
export function textSecunde(sec: number): string {
  const s = Math.round(sec);
  if (s < 60) return `${s} s`;
  const rest = s % 60;
  return rest === 0 ? `${s / 60} min` : `${Math.floor(s / 60)} min ${rest} s`;
}

/**
 * O parte din 1, ca procent întreg rotunjit în jos: 0,94 → „94%”, 0,995 → „99%”; „100%” doar de la 1 în sus, niciodată mai mult.
 * O valoare care nu e număr sau e negativă este o liniuță.
 */
export const textProcent = (x: number) =>
  // Epsilonul ține 0,29 × 100 = 28,999… la 29.
  bun(x) ? `${Math.min(100, Math.floor(x * 100 + 1e-9)) + 0}%` : "–";

// Ce cere atenție întâi: o propunere, apoi ce rulează, apoi ce a mers prost; la urmă ce s-a încheiat.
const ORDINE: StareActiune[] = ["propusa", "in_executie", "esuata", "refuzata", "aplicata", "anulata", "respinsa", "expirata"];

/** Starea arătată pentru o decizie întreagă: a acțiunii ei care cere atenție întâi. */
export const stareaDeciziei = (d: Decizie): StareActiune | null =>
  ORDINE.find((s) => d.actiuni.some((a) => a.stare === s)) ?? null;

/** Un număr care poate fi arătat: finit și nenegativ. */
const bun = (n: number | null): n is number => n !== null && Number.isFinite(n) && n >= 0;

/** Un număr întreg, cu punct la mii; necunoscut, care nu e număr sau negativ, o liniuță. `+ 0` face din -0 un 0. */
export const textNumar = (n: number | null) => (bun(n) ? (n + 0).toLocaleString("ro-RO") : "–");

/** Minute-om: câte minute a lipsit câte un angajat, adunate. */
export const textMinuteOm = (n: number) => (bun(n) ? `${textNumar(n)} min-om` : "–");

/** O durată care poate lipsi. */
export const textDurata = (sec: number | null) => (bun(sec) ? textSecunde(sec + 0) : "–");

/** Un număr de vizitatori: un grup sub 10 nu se arată. Zero rămâne zero. */
export const textVizitatori = (n: number | null) => (!bun(n) ? "–" : n > 0 && n < 10 ? "prea puțini" : textNumar(n));
