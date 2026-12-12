import { connection } from "next/server";
import type { components } from "@/lib/api/schema";
import { EVENIMENT, cereApi } from "@/lib/api/server";
import type { Marioneta } from "@/lib/live";

type Schemas = components["schemas"];
const ASTEPTARE = 4000;

/** Marionetele, fiecare cu timpul ei pe zone. Statisticile unui telefon se cer doar pentru ele. */
export async function GET() {
  await connection();
  try {
    const r = await cereApi("/v1/simulation/puppets", AbortSignal.timeout(ASTEPTARE));
    if (!r.ok) return new Response(null, { status: 503 });
    const { puppets }: Schemas["PuppetList"] = await r.json();
    const lista = await Promise.all(
      puppets.map(async (p): Promise<Marioneta> => {
        const s = await cereApi(`/v1/devices/${p.device_id}/events/${EVENIMENT}/stats`, AbortSignal.timeout(ASTEPTARE));
        return { ...p, statistici: s.ok ? ((await s.json()) as Schemas["VisitorStats"]) : undefined };
      }),
    );
    return Response.json(lista, { headers: { "Cache-Control": "no-store" } });
  } catch {
    return new Response(null, { status: 503 });
  }
}
