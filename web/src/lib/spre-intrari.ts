// Publicul pe drum spre fiecare intrare în complex, din zonele de apropiere ale hărții (`gates` din
// `GET .../approach-rings`, contractul „Zone de apropiere”). Pur, fără React și fără harta încărcată, ca să-l poată
// testa `node --test`: harta și numele porților vin ca argumente.
import type { components } from "./api/schema";
import { plural } from "./romana.ts";

type Inele = components["schemas"]["ApproachRings"];
type Punct = [number, number];

/** O intrare din „Spre intrări”: cifra ei sau de ce nu are una. */
export type PoartaPeDrum = { id: string; nume: string; fel: "valoare" | "ascuns" | "lipsa"; text: string };
export type SpreIntrari = { porti: PoartaPeDrum[]; toateAscunse: boolean };

/** „1 om pe drum”, „2 oameni pe drum”, „20 de oameni pe drum”, „101 oameni pe drum”. */
export const textPeDrum = (n: number) => `${plural(n, "om", "oameni")} pe drum`;

/**
 * O cifră ascunsă nu se arată: nici zero, nici număr. Nu spunem „sub 10”: serverul ascunde cifrele tuturor intrărilor
 * deodată când un singur grup de 1–9 telefoane (o intrare, un inel sau restul de pe drum) s-ar putea afla prin scădere,
 * deci o intrare ascunsă poate avea sute de oameni pe drum.
 */
export const ASCUNS = "cifră ascunsă";
export const NOTA_ASCUNSE = "Cifrele pe intrări se arată doar împreună: se ascund toate cât timp un grup de 1–9 telefoane s-ar putea afla din ele.";

/**
 * Rândurile „Spre intrări”, în ordinea primită, sau `null` când serverul nu dă `gates` (fără zone de apropiere în
 * hartă) ori lista e goală: atunci vederea rămâne ca până acum. Regula datelor, închis la eroare: doar `hidden: false`
 * lasă cifra să treacă; fără `people` rândul spune „–”, nu zero.
 */
export function spreIntrari(inele: Pick<Inele, "gates"> | null | undefined, numeHarta: ReadonlyMap<string, string>): SpreIntrari | null {
  const porti = inele?.gates;
  if (!porti || porti.length === 0) return null;
  const randuri = porti.map((g): PoartaPeDrum => {
    const nume = g.name?.trim() || numeHarta.get(g.gate_id) || g.gate_id;
    const e = g.on_the_way;
    if (e?.hidden !== false) return { id: g.gate_id, nume, fel: "ascuns", text: ASCUNS };
    const n = e.people;
    return typeof n === "number" && Number.isFinite(n)
      ? { id: g.gate_id, nume, fel: "valoare", text: textPeDrum(n) }
      : { id: g.gate_id, nume, fel: "lipsa", text: "–" };
  });
  return { porti: randuri, toateAscunse: randuri.every((r) => r.fel === "ascuns") };
}

/** O zonă de apropiere din hartă: un poligon din afara incintei și intrarea spre care duce. */
export type ZonaApropiere = { id: string; poarta: string; contur: Punct[] };

type Obiect = Record<string, unknown>;
const obiect = (x: unknown): x is Obiect => typeof x === "object" && x !== null;
const text = (x: unknown): x is string => typeof x === "string" && x.length > 0;

/** Elementele `kind: approach_zone` ale unei hărți GeoJSON, cu `id`, `gate_id` și un poligon; celelalte nu contează. */
export function zoneApropiere(features: readonly unknown[]): ZonaApropiere[] {
  return features.flatMap((f): ZonaApropiere[] => {
    if (!obiect(f) || !obiect(f.properties) || !obiect(f.geometry)) return [];
    const { kind, id, gate_id } = f.properties;
    const { type, coordinates } = f.geometry;
    if (kind !== "approach_zone" || !text(id) || !text(gate_id) || type !== "Polygon" || !Array.isArray(coordinates)) return [];
    const contur = coordinates[0];
    return Array.isArray(contur) && contur.length >= 4 ? [{ id, poarta: gate_id, contur: contur as Punct[] }] : [];
  });
}

/** Zonele aceleiași intrări, la un loc: pe hartă, o singură etichetă pentru fiecare intrare. */
export type GrupApropiere = { poarta: string; colturi: Punct[] };

/** Zonele grupate după `gate_id`, în ordinea în care apare prima zonă a fiecărei intrări. */
export function grupeApropiere(zone: readonly ZonaApropiere[]): GrupApropiere[] {
  const grupe = new Map<string, Punct[]>();
  for (const z of zone) grupe.set(z.poarta, [...(grupe.get(z.poarta) ?? []), ...z.contur]);
  return [...grupe].map(([poarta, colturi]) => ({ poarta, colturi }));
}

type Px = { x: number; y: number };
/** Încotro crește textul față de punctul lui: spre stânga se termină la zonă, spre dreapta începe de la ea. */
export type Aliniere = "stanga" | "dreapta" | "sus" | "jos";
export const MUTARE_ETICHETA: Record<Aliniere, string> = {
  stanga: "translate(-100%, -50%)",
  dreapta: "translate(0, -50%)",
  sus: "translate(-50%, -100%)",
  jos: "translate(-50%, 0)",
};

/**
 * Unde stă eticheta unei intrări, în pixeli pe ecran: pe direcția de la centrul incintei spre mijlocul grupului, puțin
 * dincolo de colțul cel mai depărtat al grupului pe acea direcție, cu textul crescând în afară. Cifrele inelelor stau
 * deasupra centrului, deci o etichetă așezată așa le ocolește.
 */
export function locEticheta(centru: Px, colturi: readonly Px[], departe = 6): Px & { aliniere: Aliniere } {
  const mx = colturi.reduce((s, p) => s + p.x, 0) / colturi.length - centru.x;
  const my = colturi.reduce((s, p) => s + p.y, 0) / colturi.length - centru.y;
  const lung = Math.hypot(mx, my);
  // Un grup chiar peste centru nu are direcție: eticheta merge sub el.
  const [dx, dy] = lung > 0 ? [mx / lung, my / lung] : [0, 1];
  const t = Math.max(...colturi.map((p) => (p.x - centru.x) * dx + (p.y - centru.y) * dy)) + departe;
  const aliniere: Aliniere = Math.abs(dx) >= Math.abs(dy) ? (dx < 0 ? "stanga" : "dreapta") : dy < 0 ? "sus" : "jos";
  return { x: centru.x + dx * t, y: centru.y + dy * t, aliniere };
}

/**
 * Alinierile încercate, în ordine, când cea aleasă ar acoperi cifrele inelelor: întâi cea aleasă, apoi sub punct, apoi
 * în lateral, iar deasupra la urmă, pentru că acolo stau cifrele.
 */
export const alinieriDeIncercat = (aleasa: Aliniere): Aliniere[] => [
  aleasa,
  ...(["jos", "stanga", "dreapta", "sus"] as const).filter((a) => a !== aleasa),
];

/** Cutia etichetei de `lat` × `inalt` pixeli, așezată la punctul ei cu alinierea dată. */
export function cutieEticheta({ x, y }: Px, aliniere: Aliniere, lat: number, inalt: number) {
  return {
    x: aliniere === "stanga" ? x - lat : aliniere === "dreapta" ? x : x - lat / 2,
    y: aliniere === "sus" ? y - inalt : aliniere === "jos" ? y : y - inalt / 2,
    w: lat,
    h: inalt,
  };
}

/** Id-ul cardului de personal al unei porți din secțiunea „Agent”; aici, ca aplicația să nu încarce modulul agentului. */
export const idCardPoarta = (poarta: string) => `poarta-card-${poarta}`;
