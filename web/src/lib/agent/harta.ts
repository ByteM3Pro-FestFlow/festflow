// Legătura dintre secțiunea „Agent” și harta panoului: ce loc al unei decizii se poate arăta pe hartă și ce angajați a
// trimis agentul fiecărui loc. Totul e pur; harta vine ca parametru, fiindcă `lib/harta.ts` citește un `.geojson` pe
// care testele nu îl pot încărca (în aplicație, `CATALOG_HARTA` din `catalog-harta.ts`).
import type { Selectie } from "../simulator";
import { textAngajati } from "./cuvinte.ts";
import type { Decizie, Loc, StareActiune } from "./tipuri";

/**
 * Ce poate evidenția harta panoului: porțile, zonele desenate (cu capacitate; promenada nu are contur, etichetă sau
 * evidențiere), punctele de interes cu zona lor și aleile.
 */
export type CatalogHarta = {
  porti: { id: string }[];
  zone: { id: string }[];
  puncte: { id: string; zona: string }[];
  alei: { id: string }[];
};

/** Ce se alege pe hartă pentru un loc; `punct` este standul, când locul e un stand arătat prin zona lui. */
export type LocPeHarta = { selectie: Selectie; punct?: string };

const are = (lista: { id: string }[], id: string) => lista.some((x) => x.id === id);

/**
 * Poarta, zona și aleea se aleg direct; un stand, prin zona lui (harta nu poate alege un punct de interes din afară).
 * Un incident, un loc lipsă sau un id pe care harta nu-l are dau `null`: atunci nu se oferă „Arată pe hartă”.
 */
export function selectiePentru(loc: Loc | null, h: CatalogHarta): LocPeHarta | null {
  if (!loc) return null;
  switch (loc.fel) {
    case "poarta":
      return are(h.porti, loc.id) ? { selectie: { fel: "poarta", id: loc.id } } : null;
    case "zona":
      return are(h.zone, loc.id) ? { selectie: { fel: "zona", id: loc.id } } : null;
    case "alee":
      return are(h.alei, loc.id) ? { selectie: { fel: "alee", id: loc.id } } : null;
    case "stand": {
      const p = h.puncte.find((x) => x.id === loc.id);
      return p && are(h.zone, p.zona) ? { selectie: { fel: "zona", id: p.zona }, punct: p.id } : null;
    }
    default:
      return null;
  }
}

/** Locul de arătat al unei decizii: primul loc al acțiunilor ei, în ordine, pe care harta îl poate arăta; altfel `null`. */
export function locDeAratat(d: Decizie, h: CatalogHarta): ({ loc: Loc } & LocPeHarta) | null {
  for (const { loc } of d.actiuni) {
    const pe = selectiePentru(loc, h);
    if (loc && pe) return { loc, ...pe };
  }
  return null;
}

/** Angajații sunt la locul nou cât mutarea e aplicată, inclusiv cât se anulează; altfel nu au plecat sau s-au întors. */
const LA_LOC: ReadonlySet<StareActiune> = new Set(["aplicata", "in_anulare"]);

/**
 * Câți angajați a trimis agentul fiecărui loc: suma `mutare.n` a mutărilor aplicate sau în anulare, pe locul de
 * destinație, în ordinea numelui locului. Mutările dispecerului sau ale omului nu trec prin agent, deci nu apar aici.
 */
export function angajatiDeLaAgent(decizii: Decizie[]): { loc: Loc; n: number }[] {
  const pe = new Map<string, { loc: Loc; n: number }>();
  for (const d of decizii)
    for (const a of d.actiuni) {
      const m = a.mutare;
      // Doar un număr întreg pozitiv de oameni; o fracție, zero, un număr negativ sau unul care nu e finit se ignoră.
      if (!m || !LA_LOC.has(a.stare) || !Number.isInteger(m.n) || m.n <= 0) continue;
      const cheie = `${m.la.fel}:${m.la.id}`;
      const fost = pe.get(cheie);
      pe.set(cheie, { loc: fost?.loc ?? m.la, n: (fost?.n ?? 0) + m.n });
    }
  return [...pe.values()].sort((a, b) => a.loc.nume.localeCompare(b.loc.nume, "ro") || a.loc.id.localeCompare(b.loc.id));
}

/** Aceleași sume, pe ce poate arăta harta: standurile din aceeași zonă se adună pe zonă; ce nu e pe hartă lipsește. */
export function chipuriHarta(decizii: Decizie[], h: CatalogHarta): { selectie: Selectie; n: number }[] {
  const pe = new Map<string, { selectie: Selectie; n: number }>();
  for (const { loc, n } of angajatiDeLaAgent(decizii)) {
    const s = selectiePentru(loc, h)?.selectie;
    if (!s) continue;
    const cheie = `${s.fel}:${s.id}`;
    pe.set(cheie, { selectie: s, n: (pe.get(cheie)?.n ?? 0) + n });
  }
  return [...pe.values()];
}

/** Textul pentru cititorul de ecran al chipului „+3” de pe o zonă. */
export const textAgent = (n: number) => `${textAngajati(n)} ${n === 1 ? "trimis" : "trimiși"} de agent`;

/** Forma scurtă de pe hartă, aceeași la porți și la zone: „+2”. */
export const scurtAgent = (n: number) => `+${n}`;

/** Textul insignei unei porți pentru cititorul de ecran: „2 angajați trimiși de agent la Acces rapid Vest”. */
export const textAgentLa = (n: number, loc: string) => `${textAgent(n)} la ${loc}`;

/** Cât de departe de centrul cercului unei porți stă insigna: raza cercului (5), conturul (2) și câțiva pixeli. */
export const LANGA_CERC = 10;
/** Jumătatea laturii pătratului care acoperă cercul unei porți, cu contur: raza 5 și conturul 2. */
const RAZA_CERC = 7;
type Cutie = { x: number; y: number; w: number; h: number };

/**
 * Unde stă insigna agentului lângă cercul unei porți, în pixeli pe hartă (colțul din stânga sus), sau `null` când nu are
 * loc. Regula e aceeași pentru toate porțile. Insigna stă de partea cercului opusă etichetei porții (`etichetaSub`:
 * eticheta e sub cerc, deci insigna deasupra). Pozițiile se încearcă în ordine: (1) în stânga, pe partea opusă
 * etichetei; (2) în dreapta, pe aceeași parte; (3) la stânga cercului, la mijlocul lui; (4) la dreapta cercului.
 * Fiecare se aduce întâi în cadru (2 px de margine), apoi se verifică: câștigă prima care nu atinge nimic din `ocupat`
 * (etichetele zonelor și ale porților) și nici cercul porții.
 */
export function pozitieInsigna(
  pct: { x: number; y: number },
  insigna: { lat: number; inalt: number },
  etichetaSub: boolean,
  cadru: { latime: number; inaltime: number },
  ocupat: Cutie[],
): { x: number; y: number } | null {
  const { x, y } = pct;
  const { lat, inalt } = insigna;
  const vertical = etichetaSub ? y - LANGA_CERC - inalt : y + LANGA_CERC;
  const toate = [...ocupat, { x: x - RAZA_CERC, y: y - RAZA_CERC, w: 2 * RAZA_CERC, h: 2 * RAZA_CERC }];
  const atinge = (c: { x: number; y: number }) => toate.some((q) => c.x < q.x + q.w && c.x + lat > q.x && c.y < q.y + q.h && c.y + inalt > q.y);
  const inCadru = (c: { x: number; y: number }) => ({
    x: Math.min(Math.max(c.x, 2), cadru.latime - lat - 2),
    y: Math.min(Math.max(c.y, 2), cadru.inaltime - inalt - 2),
  });
  return (
    [
      { x: x - lat - 1, y: vertical },
      { x: x + 1, y: vertical },
      { x: x - LANGA_CERC - lat, y: y - inalt / 2 },
      { x: x + LANGA_CERC, y: y - inalt / 2 },
    ]
      .map(inCadru)
      .find((c) => !atinge(c)) ?? null
  );
}
