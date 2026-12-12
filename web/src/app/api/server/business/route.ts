import { connection } from "next/server";
import { EVENIMENT, cereApi } from "@/lib/api/server";
import { simulator } from "@/lib/api/simulator";
import { type Business, type ParteStanduri, standuriDin } from "@/lib/business";
import { SEARA } from "@/lib/date-server";

/** Ce nu răspunde la timp, sau nu există, vine ca `null`. */
async function citeste(cale: string) {
  try {
    const r = await cereApi(cale, AbortSignal.timeout(4000));
    return r.ok ? await r.json() : null;
  } catch {
    return null;
  }
}

/** Standurile, din legătura deja deschisă cu simulatorul: doar citire, fără PIN și fără nicio comandă. */
async function standuri(): Promise<ParteStanduri> {
  try {
    const s = await simulator.standuri();
    return s ? standuriDin(s.senzori, s.stare) : { stare: "fara-simulator" };
  } catch {
    return { stare: "fara-simulator" };
  }
}

/**
 * Tot ce arată pagina de business, într-un singur răspuns: zonele din API și standurile din simulator. Fiecare parte
 * poate lipsi separat și atunci spune de ce; răspunsul rămâne 200.
 */
export async function GET() {
  await connection();
  const ev = `/v1/events/${EVENIMENT}`;
  const [clock, occupancy, dwell, parteStanduri] = await Promise.all([
    citeste("/v1/clock"),
    citeste(`${ev}/occupancy`),
    citeste(`${ev}/dwell?evening=${SEARA}`),
    standuri(),
  ]);
  const tot: Business = {
    zone: occupancy || dwell ? { stare: "ok", clock, occupancy, dwell } : { stare: "fara-server" },
    standuri: parteStanduri,
  };
  return Response.json(tot, { headers: { "Cache-Control": "no-store" } });
}
