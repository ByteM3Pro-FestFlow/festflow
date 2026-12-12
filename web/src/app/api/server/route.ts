import { connection } from "next/server";
import { EVENIMENT, cereApi } from "@/lib/api/server";
import { type Instantaneu, SEARA } from "@/lib/date-server";

/** Ce nu există încă pe server, sau nu răspunde la timp, vine ca `null`. */
async function citeste(cale: string) {
  try {
    const r = await cereApi(cale, AbortSignal.timeout(4000));
    return r.ok ? await r.json() : null;
  } catch {
    return null;
  }
}

/** Toate cifrele panoului, citite deodată ca să fie din același moment. */
export async function GET() {
  await connection();
  const ev = `/v1/events/${EVENIMENT}`;
  const [clock, occupancy, dwell, arrivals, forecast, sensors] = await Promise.all([
    citeste("/v1/clock"),
    citeste(`${ev}/occupancy`),
    citeste(`${ev}/dwell?evening=${SEARA}`),
    citeste(`${ev}/arrivals?evening=${SEARA}`),
    citeste(`${ev}/forecast?evening=${SEARA}`),
    citeste(`${ev}/sensors?evening=${SEARA}`),
  ]);
  const tot: Instantaneu = { clock, occupancy, dwell, arrivals, forecast, sensors };
  return Response.json(tot, { headers: { "Cache-Control": "no-store" } });
}
