// Legătura dintre secțiunea „Agent” și harta panoului: ce loc al unei decizii se poate arăta pe hartă și ce angajați a
// trimis agentul fiecărui loc. Totul e pur; harta vine ca parametru, fiindcă `lib/harta.ts` citește un `.geojson` pe
// care testele nu îl pot încărca (în aplicație, `CATALOG_HARTA` din `catalog-harta.ts`).
import type { Selectie } from "../simulator";
import { textAngajati } from "./flux.ts";
import type { Decizie, Loc, StareActiune } from "./tipuri";

/** Ce știe harta panoului: porțile, zonele (cu promenada), punctele de interes cu zona lor și aleile. */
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

/**
 * Locul unei decizii, cum îl arată deja cardul: al primei acțiuni care are un loc. Dacă harta nu-l poate arăta, `null`
 * (nu se caută alt loc mai jos în listă, ca butonul să ducă mereu la locul scris pe card).
 */
export function locDeAratat(d: Decizie, h: CatalogHarta): ({ loc: Loc } & LocPeHarta) | null {
  const loc = d.actiuni.find((a) => a.loc)?.loc ?? null;
  const pe = selectiePentru(loc, h);
  return loc && pe ? { loc, ...pe } : null;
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
      if (!m || !LA_LOC.has(a.stare) || !Number.isFinite(m.n) || m.n <= 0) continue;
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
