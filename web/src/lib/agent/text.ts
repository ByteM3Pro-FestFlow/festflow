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

/** O parte din 1, ca procent întreg: 0,94 → „94%”. */
export const textProcent = (x: number) => `${Math.round(x * 100)}%`;

// Ce cere atenție întâi: o propunere, apoi ce rulează, apoi ce a mers prost; la urmă ce s-a încheiat.
const ORDINE: StareActiune[] = ["propusa", "in_executie", "esuata", "refuzata", "aplicata", "anulata", "respinsa", "expirata"];

/** Starea arătată pentru o decizie întreagă: a acțiunii ei care cere atenție întâi. */
export const stareaDeciziei = (d: Decizie): StareActiune | null =>
  ORDINE.find((s) => d.actiuni.some((a) => a.stare === s)) ?? null;

/** Textele listei de reguli permanente. */
export const REGULI = {
  titlu: "Reguli permanente",
  descriere: "Agentul le respectă la fiecare decizie. Le adaugi din chat.",
  intrebare: "Ștergi regula?",
  gol: "Nicio regulă permanentă.",
};
