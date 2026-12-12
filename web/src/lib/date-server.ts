// Transformă răspunsurile API-ului (contracts/openapi.yaml) în cifrele pe care le arată panoul.
import type { components } from "./api/schema";
import { PORTI, PROMENADA, ZONE } from "./harta";
import { type CardArtist, type PunctCurba, type StarePoarta, type StareZona, VIZITATORI_PER_ANGAJAT, stareConcert } from "./simulare";
import { ARTISTI, SEARA_MIN } from "./program";
import { esantion } from "./engagement-server";

type Scheme = components["schemas"];
export type Instantaneu = {
  clock: Scheme["Clock"] | null;
  occupancy: Scheme["Occupancy"] | null;
  dwell: Scheme["Dwell"] | null;
  arrivals: Scheme["Arrivals"] | null;
  forecast: Scheme["Forecast"] | null;
  sensors: Scheme["SensorCounts"] | null;
};

/** Seara din demo; minutele panoului se numără de la 18:00, ora României. */
export const SEARA = "2025-07-12";
const INCEPUT = Date.parse("2025-07-12T15:00:00Z");
const minut = (moment: string) => (Date.parse(moment) - INCEPUT) / 60_000;

/** `null` când cifra e ascunsă (1–9 telefoane), `undefined` când serverul nu o dă. */
const oameni = (e?: Scheme["Estimate"]) => (!e ? undefined : e.hidden ? null : (e.people ?? null));

export type Seara = Instantaneu & { occupancy: Scheme["Occupancy"] };

/** Serverul răspunde: de aici înainte panoul arată doar cifrele lui, niciodată simularea din browser. */
export const raspunde = (i: Instantaneu): i is Seara => i.occupancy !== null;

/** Promenada e ce rămâne din incintă în afara zonelor, dacă niciun termen nu e ascuns. */
function promenada(o: Scheme["Occupancy"]): Scheme["Estimate"] {
  const toate = [o.inside.total, ...o.zones.map((z) => z.people.total)];
  if (toate.some((e) => e.hidden)) return { hidden: true };
  const rest = (f: "people" | "devices") =>
    Math.max(0, toate.slice(1).reduce((s, e) => s - (e[f] ?? 0), toate[0][f] ?? 0));
  const devices = rest("devices");
  return devices > 0 && devices < 10 ? { hidden: true } : { hidden: false, devices, people: rest("people") };
}

function zone({ occupancy, dwell, sensors }: Seara): StareZona[] {
  return ZONE.map((z) => {
    const o = occupancy.zones.find((x) => x.zone_id === z.id);
    const cati = oameni(z.id === PROMENADA ? promenada(occupancy) : o?.people.total);
    const capacitate = o?.capacity ?? z.capacitate;
    const secunde = dwell?.zones.find((x) => x.zone_id === z.id)?.avg_seconds;
    const treceri = sensors?.sensors.filter((s) => s.zone_id === z.id && s.status === "ok" && s.total !== undefined) ?? [];
    return {
      ...z,
      capacitate,
      oameni: cati,
      incarcare: capacitate && typeof cati === "number" ? cati / capacitate : null,
      // Contractul nu are prognoză pe zone.
      incarcareOra: null,
      timpMediu: secunde === undefined ? null : Math.round(secunde / 60),
      tendinta: o?.trend ?? null,
      treceri: treceri.length > 0 ? treceri.reduce((s, x) => s + (x.total ?? 0), 0) : null,
      necesar: typeof cati === "number" ? Math.ceil(cati / VIZITATORI_PER_ANGAJAT) : null,
    };
  });
}

/** Curbele dau valoarea de la sfârșitul intervalului; pentru intervalul în curs, cea de acum. */
function curbe(puncte: Scheme["CurvePoint"][], acum: number): PunctCurba[] {
  const val = (e?: Scheme["Estimate"]) => oameni(e) ?? null;
  return puncte.flatMap((p): PunctCurba[] => {
    const final = minut(p.ends_at);
    const viitor = { min: final, prezis: val(p.predicted), masurat: null, corectat: val(p.corrected) };
    if (final <= acum) return [{ ...viitor, masurat: val(p.actual), corectat: null }];
    if (minut(p.starts_at) > acum) return [viitor];
    return [{ min: acum, prezis: null, masurat: val(p.actual), corectat: val(p.actual) }, viitor];
  });
}

const artisti = (f: Scheme["Forecast"]): CardArtist[] =>
  f.artists.map((a) => ({
    id: a.artist.artist_id,
    nume: a.artist.name,
    start: minut(a.starts_at),
    final: minut(a.ends_at),
    stare: a.status,
    total: oameni(a.chosen),
    inauntru: oameni(a.inside),
    laTimp: oameni(a.on_time),
    intarzie: oameni(a.late),
    neplecati: oameni(a.not_departed),
    plecati: undefined,
    // Lipsa unui câmp rămâne `undefined`, deci "–": nicio cifră nu se inventează.
    prognoza: oameni(a.expected_at_start),
    masurat: oameni(a.actual_at_start),
  }));

/** Când `GET /forecast` nu răspunde (cade, expiră sau serverul nu are seara), cardurile arată programul și "–". */
const artistiFaraCifre = (timp: number): CardArtist[] =>
  ARTISTI.map(({ id, nume, start, final }) => ({
    id,
    nume,
    start,
    final,
    stare: stareConcert(start, final, timp),
    total: undefined,
    inauntru: undefined,
    laTimp: undefined,
    intarzie: undefined,
    neplecati: undefined,
    plecati: undefined,
    prognoza: undefined,
    masurat: undefined,
  }));

const porti = (s: Scheme["SensorCounts"] | null): StarePoarta[] =>
  PORTI.map((g) => {
    const ai = s?.sensors.filter((x) => x.gate_id === g.id && x.status === "ok" && x.last_5m !== undefined) ?? [];
    return { ...g, intrari: ai.length > 0 ? ai.reduce((n, x) => n + (x.last_5m ?? 0), 0) : undefined };
  });

export type DateServer = ReturnType<typeof dinServer>;

export function dinServer(i: Seara) {
  // Înainte sau după seară, graficele rămân la capătul ei.
  const timp = Math.min(SEARA_MIN, Math.max(0, Math.floor(minut(i.clock?.now ?? i.occupancy.as_of))));
  return {
    timp,
    merge: i.clock?.running ?? false,
    simulate: i.occupancy.simulated,
    /** Ocuparea pe zone de acum, pentru istoricul din care panoul calculează engagement-ul. */
    esantion: esantion(i.occupancy, minut(i.clock?.now ?? i.occupancy.as_of)),
    cifre: {
      total: oameni(i.occupancy.inside.total),
      bilet: oameni(i.occupancy.inside.ticket),
      promenada: oameni(i.occupancy.inside.promenade),
      sosesc30: oameni(i.arrivals?.next_30m),
      plecatiOra: oameni(i.occupancy.departed_last_hour),
    },
    zone: zone(i),
    porti: porti(i.sensors),
    puncte: i.forecast ? curbe(i.forecast.curve, timp) : [],
    artisti: i.forecast ? artisti(i.forecast) : artistiFaraCifre(timp),
  };
}
