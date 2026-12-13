// Cât de sigură e numărătoarea senzorului real, în rândul lui din cardul „Senzori la intrări”.
// Pur, fără React, ca să se testeze direct. Senzorii virtuali nu primesc nimic de aici: simulatorul nu are erori de măsură.
import type { components } from "./api/schema";
import { plural } from "./romana.ts";

type Senzor = components["schemas"]["SensorCount"];

export type PrecizieSenzor = {
  /** „În trecere acum: 2”, doar cât senzorul are semnal și trimite câți oameni vede. */
  acum?: string;
  /** „Calibrat pe 13 dec.: eroare 4% pe 50 de treceri” sau „Necalibrat”. */
  calibrare: string;
  /** „12% din treceri sunt deduse” sau „Nicio trecere dedusă”; lipsește când serverul nu știe sau seara n-are treceri. */
  deduse?: string;
  /** Senzorul a fost la limita lui în ultimele 5 minute: cifra e un minim. */
  minim: boolean;
};

export const EXPLICATIE_DEDUSE = "O trecere dedusă a fost văzută de un singur senzor, nu confirmată de amândoi.";
export const EXPLICATIE_MINIM =
  "În ultimele 5 minute senzorul a fost la limita oamenilor pe care îi poate urmări deodată: cifra este un minim.";

// Ziua calibrării e o dată fără oră: citită și scrisă în UTC, ca să nu alunece cu o zi.
const zi = new Intl.DateTimeFormat("ro-RO", { timeZone: "UTC", day: "numeric", month: "short" });

/** „4”, „4,5”: cel mult o zecimală, cu virgulă. */
const procent = (p: number) => p.toLocaleString("ro-RO", { maximumFractionDigits: 1 });

export function textCalibrare(c: Senzor["calibration"]): string {
  if (!c) return "Necalibrat";
  return `Calibrat pe ${zi.format(Date.parse(c.measured_on))}: eroare ${procent(c.error_percent)}% pe ${plural(c.sample_passes, "trecere", "treceri")}`;
}

export function textDeduse(deduse: number | undefined, total: number | undefined): string | undefined {
  if (deduse === undefined || total === undefined || total <= 0) return undefined;
  if (deduse === 0) return "Nicio trecere dedusă";
  const p = Math.round((Math.min(deduse, total) / total) * 100);
  return p === 0 ? "Sub 1% din treceri sunt deduse" : `${p}% din treceri sunt deduse`;
}

/** `undefined` pentru un senzor virtual: rândul lui rămâne cum era. */
export function precizieSenzor(s: Senzor): PrecizieSenzor | undefined {
  if (s.virtual) return undefined;
  return {
    acum: s.status === "ok" && s.people_now !== undefined ? `În trecere acum: ${s.people_now}` : undefined,
    calibrare: textCalibrare(s.calibration),
    deduse: textDeduse(s.inferred_total, s.total),
    minim: s.saturated === true,
  };
}
