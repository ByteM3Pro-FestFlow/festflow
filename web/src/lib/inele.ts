"use client";

// Inelele de distanță din jurul intrării (docs/05, „Inelele de distanță pe hartă”), prin ruta /api/server/inele.
import { useEffect, useState } from "react";
import type { Estimare } from "./live";
import type { Punct } from "./harta";

/** Comutatorul „Incintă / Drum” de pe hartă. Fals îl ascunde cu totul. */
export const INELE_DRUM = true;

/**
 * Oglindește contractul `GET /v1/events/{event_id}/approach-rings`, care nu este încă în `contracts/`.
 * Când intră, tipul se ia din `api/schema.d.ts` și acesta dispare.
 */
export type Inele = {
  event_id: string;
  evening: string;
  as_of: string;
  simulated: boolean;
  /** De la cel mai depărtat la cel mai apropiat. `distance_m` este pragul trecut ultima oară. */
  rings: { distance_m: number; on_the_way: Estimare; arriving_15m: Estimare }[];
  puppets: { device_id: string; label?: string; distance_m: number; eta_seconds?: number | null }[];
};
export type RaspunsInele = { lipsa: true } | { lipsa: false; inele: Inele };
export type StareInele = { fel: "asteapta" } | { fel: "lipsa" } | { fel: "eroare" } | { fel: "ok"; inele: Inele };

/** Intrarea: `venue.location` al evenimentului. */
export const INTRARE: Punct = [28.6436, 43.9643];
/** Pragurile, de la cel mai depărtat. Se desenează și când serverul nu dă încă cifrele. */
export const PRAGURI = [5000, 4000, 3000, 2000, 1000];
export const LATIME_INEL = 1000;
const RAZA_PAMANT = 6_371_008.8;
const RAD = Math.PI / 180;

/** Punctul aflat la `metri` de `[lon, lat]`, în direcția `grade` față de nord. */
export function laDistanta([lon, lat]: Punct, metri: number, grade: number): Punct {
  const d = metri / RAZA_PAMANT;
  const lat1 = lat * RAD;
  const lat2 = Math.asin(Math.sin(lat1) * Math.cos(d) + Math.cos(lat1) * Math.sin(d) * Math.cos(grade * RAD));
  const lon2 = lon * RAD + Math.atan2(Math.sin(grade * RAD) * Math.sin(d) * Math.cos(lat1), Math.cos(d) - Math.sin(lat1) * Math.sin(lat2));
  return [lon2 / RAD, lat2 / RAD];
}
/** Distanța în metri și direcția, în grade față de nord, de la `a` la `b`. */
export function spre(a: Punct, b: Punct) {
  const [f1, f2, dl] = [a[1] * RAD, b[1] * RAD, (b[0] - a[0]) * RAD];
  const h = Math.sin((f2 - f1) / 2) ** 2 + Math.cos(f1) * Math.cos(f2) * Math.sin(dl / 2) ** 2;
  const grade = Math.atan2(Math.sin(dl) * Math.cos(f2), Math.cos(f1) * Math.sin(f2) - Math.sin(f1) * Math.cos(f2) * Math.cos(dl)) / RAD;
  return { metri: 2 * RAZA_PAMANT * Math.asin(Math.sqrt(h)), grade };
}
/** Cercul de `metri` în jurul intrării, închis. */
export const cerc = (metri: number, pasi = 120): Punct[] =>
  Array.from({ length: pasi + 1 }, (_, i) => laDistanta(INTRARE, metri, (360 * (i % pasi)) / pasi));

/** Pragul inelului în care cade o distanță, sau `null` dincolo de ultimul inel. */
export const pragul = (metri: number) => PRAGURI.findLast((p) => metri <= p) ?? null;

export const cifra = (e: Estimare | undefined) =>
  !e ? "–" : e.hidden ? "prea puțini" : (e.people ?? 0).toLocaleString("ro-RO");
export const km = (metri: number) => `${(metri / 1000).toLocaleString("ro-RO")} km`;

/** Inelele, cerute la două secunde doar cât harta arată drumul. */
export function useInele(deschis: boolean): StareInele {
  const [stare, setStare] = useState<StareInele>({ fel: "asteapta" });
  useEffect(() => {
    if (!deschis) return;
    let oprit = false;
    const reia = async () => {
      try {
        const raspuns = await fetch("/api/server/inele");
        if (oprit) return;
        if (!raspuns.ok) return setStare((s) => (s.fel === "ok" ? s : { fel: "eroare" }));
        const date: RaspunsInele = await raspuns.json();
        if (!oprit) setStare(date.lipsa ? { fel: "lipsa" } : { fel: "ok", inele: date.inele });
      } catch {
        // Rămân ultimele cifre; legătura pierdută se vede din flux.
        if (!oprit) setStare((s) => (s.fel === "ok" ? s : { fel: "eroare" }));
      }
    };
    const prima = setTimeout(reia, 0);
    const id = setInterval(reia, 2000);
    return () => {
      oprit = true;
      clearTimeout(prima);
      clearInterval(id);
    };
  }, [deschis]);
  return stare;
}
