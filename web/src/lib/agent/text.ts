// Textele comune ale secțiunii „Agent”, ca toate cardurile să spună la fel aceleași lucruri.
import type { Cifra, Decizie, ModAgent, StareActiune } from "./tipuri";

export const MODURI: { id: ModAgent; nume: string }[] = [
  { id: "oprit", nume: "Oprit" },
  { id: "supravegheat", nume: "Supravegheat" },
  { id: "autonom", nume: "Autonom" },
];

/**
 * Un număr cu semn, cu punct la mii: un număr negativ primește semnul minus adevărat (U+2212), nu cratima; −0 este 0.
 * Contractul are cifre care pot fi negative (`GateStaffingRow.gap` la angajați în plus, `Evidence.value`, cifrele
 * rezultatului), deci un număr negativ finit se arată ca oricare altul.
 */
export const numarCuSemn = (n: number) => `${n < 0 ? "−" : ""}${Math.abs(n).toLocaleString("ro-RO")}`;

/** O cifră, cum se arată: sub 10 telefoane „prea puțini”, lipsă sau un număr care nu e finit o liniuță, −0 ca 0. */
export function textCifra(c: Cifra, unitate?: string): string {
  if (c.fel === "ascuns") return "prea puțini";
  if (c.fel === "lipsa" || !Number.isFinite(c.n)) return "–";
  const n = numarCuSemn(c.n);
  return unitate ? `${n} ${unitate}` : n;
}

/** O durată în secunde: „45 s”, „9 min”, „1 min 35 s”, cu semnul minus când e negativă; una care nu e finită, „–”. */
export function textSecunde(sec: number): string {
  if (!Number.isFinite(sec)) return "–";
  const r = Math.round(sec) || 0;
  const semn = r < 0 ? "−" : "";
  const s = Math.abs(r);
  if (s < 60) return `${semn}${s} s`;
  const rest = s % 60;
  return rest === 0 ? `${semn}${s / 60} min` : `${semn}${Math.floor(s / 60)} min ${rest} s`;
}

/**
 * O parte din 1, ca procent întreg rotunjit în jos: 0,94 → „94%”, 0,995 → „99%”; „100%” doar de la 1 în sus, niciodată mai mult.
 * O valoare care nu e număr sau e negativă este o liniuță.
 */
export const textProcent = (x: number | null) => (bun(x) ? `${Math.min(100, procentIntreg(x))}%` : "–");

/**
 * O parte din 1 ca procent întreg, tăiat spre zero: 0,29 → 29, 0,995 → 99, −0,054 → −5. Aceeași regulă în dovezi, în
 * rezultat și în banda scorului. Epsilonul ține 0,29 × 100 = 28,999… la 29; `+ 0` face din −0 un 0.
 */
export const procentIntreg = (x: number) => Math.trunc(x * 100 + Math.sign(x) * 1e-9) + 0;

// Ce cere omul întâi: o propunere, apoi ce rulează (o execuție sau o anulare), apoi ce s-a aplicat și se mai poate anula; la urmă ce s-a oprit.
// O stare necunoscută panoului vine ultima: nu cere nimic omului.
const ORDINE: StareActiune[] = ["propusa", "in_executie", "in_anulare", "aplicata", "anulata", "refuzata", "esuata", "respinsa", "expirata", "necunoscuta"];

/** Starea arătată pentru o decizie întreagă: a acțiunii ei care cere atenție întâi. */
export const stareaDeciziei = (d: Decizie): StareActiune | null =>
  ORDINE.find((s) => d.actiuni.some((a) => a.stare === s)) ?? null;

/** Un număr care poate fi arătat: finit și nenegativ. */
const bun = (n: number | null): n is number => n !== null && Number.isFinite(n) && n >= 0;

/** Un număr întreg, cu punct la mii; necunoscut, care nu e număr sau negativ, o liniuță. `+ 0` face din -0 un 0. */
export const textNumar = (n: number | null) => (bun(n) ? (n + 0).toLocaleString("ro-RO") : "–");

/** Minute-om: câte minute a lipsit câte un angajat, adunate. */
export const textMinuteOm = (n: number | null) => (bun(n) ? `${textNumar(n)} min-om` : "–");

/** O durată care poate lipsi. */
export const textDurata = (sec: number | null) => (bun(sec) ? textSecunde(sec + 0) : "–");

// Numere în română: „1 angajat”, „2 angajați”, „20 de angajați”. „de” vine de la 20 în sus, când ultimele două cifre
// sunt 00 sau între 20 și 99 (101 angajați, 120 de angajați).
const cuDe = (n: number) => {
  const rest = Math.abs(n) % 100;
  return Math.abs(n) >= 20 && (rest === 0 || rest >= 20);
};

/** „1 angajat”, „2 angajați”, „20 de angajați”; cu semn: „−1 angajat”, „−2 angajați”. */
export function plural(n: number, unu: string, multi: string): string {
  const numar = numarCuSemn(n);
  if (Math.abs(n) === 1) return `${numar} ${unu}`;
  return cuDe(n) ? `${numar} de ${multi}` : `${numar} ${multi}`;
}

/** „1 decizie așteaptă acceptul”, „20 de decizii așteaptă acceptul”; nimic la zero. */
export const textDeciziiAsteapta = (n: number) => (n > 0 ? `${plural(n, "decizie", "decizii")} așteaptă acceptul` : "");

/** O parte a paginii pe care serverul nu a dat-o: „Porți: fără date, serverul nu răspunde.” */
export const textFaraDate = (ce: string, motiv: string) => `${ce}: fără date, ${motiv.trim().replace(/[.!]$/, "")}.`;

/** Un număr de vizitatori: un grup sub 10 nu se arată. Zero rămâne zero. */
export const textVizitatori = (n: number | null) => (!bun(n) ? "–" : n > 0 && n < 10 ? "prea puțini" : textNumar(n));

/** Deciziile trimise de server pe care panoul nu le-a putut citi: „O decizie nu a putut fi citită.”; nimic la zero. */
export const textNecitite = (n: number) =>
  n <= 0 ? "" : n === 1 ? "O decizie nu a putut fi citită." : `${plural(n, "decizie", "decizii")} nu au putut fi citite.`;

/** Rândul de la capătul fluxului când pagina a tăiat lista la cele mai noi decizii. */
export const textTaiate = (n: number) => `Se arată cele mai noi ${plural(n, "decizie", "decizii")}.`;
