// Harta comună din map/demo-map.geojson. Când există API-ul, perimetrul și zonele vin din
// GET /v1/events/{event_id}/zones, cu aceleași proprietăți.
import date from "../../../map/demo-map.geojson";
import { zoneApropiere } from "./spre-intrari";

export type Punct = [number, number];
export type CategoriePunct = "toilet" | "medical" | "food" | "drink" | "activation" | "attraction" | "shop" | "service";
type Element =
  | { properties: { kind: "perimeter"; id: string; name: string }; geometry: { coordinates: Punct[][] } }
  | {
      properties: { kind: "zone"; id: string; name: string; requires_ticket: boolean; capacity: number };
      geometry: { coordinates: Punct[][] };
    }
  | { properties: { kind: "gate"; id: string; name: string; zone_id: string; access?: "staff" }; geometry: { coordinates: Punct } }
  | { properties: { kind: "sensor"; id: string; gate_id: string }; geometry: { coordinates: Punct } }
  | {
      properties: { kind: "poi"; id: string; name: string; category: CategoriePunct; zone_id: string };
      geometry: { coordinates: Punct };
    }
  | { properties: { kind: "path_node"; id: string; zone_id?: string }; geometry: { coordinates: Punct } }
  | {
      properties: { kind: "path"; id: string; from: string; to: string; path_type: string; width_m: number };
      geometry: { coordinates: Punct[] };
    };

const harta = date as { bbox: [number, number, number, number]; features: Element[] };
export const elemente = <K extends Element["properties"]["kind"]>(kind: K) =>
  harta.features.filter((e) => e.properties.kind === kind) as Extract<Element, { properties: { kind: K } }>[];

export const CADRU = harta.bbox;
export const PERIMETRU = elemente("perimeter")[0];

const porti = elemente("gate");
const cuSenzor = new Set(
  elemente("sensor").map((s) => porti.find((p) => p.properties.id === s.properties.gate_id)?.properties.zone_id),
);

export type ZonaId = string;
export type Zona = {
  id: ZonaId;
  nume: string;
  bilet: boolean;
  /** Promenada nu are capacitate în hartă, deci nici încărcare. */
  capacitate: number | null;
  senzor: boolean;
  contur: Punct[];
};

/** Zonele din hartă, apoi promenada: tot ce e în perimetru și nu ține de o zonă. */
export const ZONE: Zona[] = [
  ...elemente("zone").map(({ properties: p, geometry }) => ({
    id: p.id,
    nume: p.name,
    bilet: p.requires_ticket,
    capacitate: p.capacity,
    senzor: cuSenzor.has(p.id),
    contur: geometry.coordinates[0],
  })),
  {
    id: PERIMETRU.properties.id,
    nume: PERIMETRU.properties.name,
    bilet: false,
    capacitate: null,
    senzor: cuSenzor.has(PERIMETRU.properties.id),
    contur: PERIMETRU.geometry.coordinates[0],
  },
];
/** Intrările: două duc în perimetru, a treia în Arena, iar a patra este a personalului, cu senzorul real. */
export const PORTI = porti.map(({ properties: p, geometry }) => ({
  id: p.id,
  nume: p.name,
  zona: p.zone_id,
  personal: p.access === "staff",
  pct: geometry.coordinates,
}));

/** Standuri, toalete, baruri, activări: prea mici ca GPS-ul să spună cine a fost acolo, deci nu au cifre. */
export const PUNCTE_INTERES = elemente("poi").map(({ properties: p, geometry }) => ({
  id: p.id,
  nume: p.name,
  categorie: p.category,
  zona: p.zone_id,
  pct: geometry.coordinates,
}));

const contine = (contur: Punct[], [lon, lat]: Punct) => {
  let inauntru = false;
  for (let i = 0, j = contur.length - 1; i < contur.length; j = i++) {
    const [x1, y1] = contur[i];
    const [x2, y2] = contur[j];
    if (y1 > lat !== y2 > lat && lon < ((x2 - x1) * (lat - y1)) / (y2 - y1) + x1) inauntru = !inauntru;
  }
  return inauntru;
};
/** Zona în care cade un punct, promenada dacă e doar în perimetru, sau `null` în afara incintei. */
export const zonaLa = (pct: Punct): ZonaId | null =>
  contine(PERIMETRU.geometry.coordinates[0], pct)
    ? (ZONE.find((z) => z.capacitate !== null && contine(z.contur, pct))?.id ?? PERIMETRU.properties.id)
    : null;

export const PROMENADA: ZonaId = PERIMETRU.properties.id;

/** Zonele de apropiere din afara incintei, fiecare cu intrarea spre care duce; lipsesc cât harta nu le are. */
export const ZONE_APROPIERE = zoneApropiere(harta.features);
