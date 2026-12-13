// Senzorii de la intrări (GET /v1/events/{event_id}/sensors, mesajul live `sensors`).
// Trecerile numărate nu sunt date personale: nu se ascund niciodată, deci nu trec prin `afiseaza` („sub 10” e doar pentru oameni).
import type { components } from "./api/schema";
import { type PrecizieSenzor, precizieSenzor } from "./senzor-real.ts";

type Senzor = components["schemas"]["SensorCount"];
type Contoare = components["schemas"]["SensorCounts"];

/** Un senzor cu `access: "staff"` numără personalul, nu vizitatorii: nu intră în perimetru și nici în comparația cu estimările. */
export const deVizitatori = (s: Senzor) => s.access !== "staff";

/** Trecerile serii în zona dată, doar de la senzorii vizitatorilor. `null` dacă vreunul tace: o sumă fără el ar fi prea mică. */
export function trecerileZonei(s: Contoare | null, zona: string): number | null {
  const ai = s?.sensors.filter((x) => x.zone_id === zona && deVizitatori(x)) ?? [];
  return ai.length > 0 && ai.every((x) => x.status === "ok" && x.total !== undefined) ? ai.reduce((n, x) => n + (x.total ?? 0), 0) : null;
}

export type RandSenzor = {
  id: string;
  nume: string;
  /** Senzor fizic, nu virtual. */
  real: boolean;
  personal: boolean;
  stare: "ok" | "fara-semnal" | "fara-citiri";
  intrari?: number;
  iesiri?: number;
  /** `total_in − total_out`. */
  ramasi?: number;
  /** Toate trecerile, când senzorul n-a spus sensul. */
  fara_sens?: number;
  /** Ora ultimei citiri, pe ceasul serii (ora României), cu secunde. */
  ultima: string | null;
  /** Cât de sigură e numărătoarea; doar la senzorul real. */
  precizie?: PrecizieSenzor;
};

const ceas = new Intl.DateTimeFormat("ro-RO", {
  timeZone: "Europe/Bucharest",
  hour12: false,
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});

/** Rândurile cardului „Senzori la intrări”: senzorul real primul, apoi cei virtuali, în ordinea hărții. */
export function randuriSenzori(s: Contoare | null): RandSenzor[] {
  const randuri = (s?.sensors ?? []).map((x): RandSenzor => {
    const sens = x.total_in !== undefined && x.total_out !== undefined;
    return {
      id: x.sensor_id,
      nume: x.name,
      real: !x.virtual,
      personal: !deVizitatori(x),
      // Un senzor care tace nu are cifre curente, chiar dacă serverul le mai ține pe cele de la ultima citire.
      stare: x.status === "no_data" ? "fara-semnal" : x.total === undefined ? "fara-citiri" : "ok",
      intrari: sens ? x.total_in : undefined,
      iesiri: sens ? x.total_out : undefined,
      ramasi: sens ? x.total_in! - x.total_out! : undefined,
      fara_sens: sens ? undefined : x.total,
      ultima: x.last_reading_at ? ceas.format(Date.parse(x.last_reading_at)) : null,
      precizie: precizieSenzor(x),
    };
  });
  return [...randuri.filter((r) => r.real), ...randuri.filter((r) => !r.real)];
}
