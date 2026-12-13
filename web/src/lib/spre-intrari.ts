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

/** Sub 10 telefoane cifra nu se arată: nici zero, nici număr. */
export const SUB_10 = "sub 10";
export const NOTA_ASCUNSE = "Cifra unei intrări apare de la 10 telefoane pe drum în sus; sub atât rămâne ascunsă.";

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
    if (e?.hidden !== false) return { id: g.gate_id, nume, fel: "ascuns", text: SUB_10 };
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

/** Id-ul cardului de personal al unei porți din secțiunea „Agent”; aici, ca aplicația să nu încarce modulul agentului. */
export const idCardPoarta = (poarta: string) => `poarta-card-${poarta}`;
