import { connection } from "next/server";
import { EVENIMENT, cereApi } from "@/lib/api/server";
import type { RaspunsInele } from "@/lib/inele";

/** Oamenii aflați pe drum, pe inele de distanță. Cât serverul nu are încă ruta, panoul află asta fără eroare. */
export async function GET() {
  await connection();
  try {
    const r = await cereApi(`/v1/events/${EVENIMENT}/approach-rings`, AbortSignal.timeout(4000));
    if (r.status === 404) return Response.json({ lipsa: true } satisfies RaspunsInele, { headers: { "Cache-Control": "no-store" } });
    if (!r.ok) return new Response(null, { status: 503 });
    return Response.json({ lipsa: false, inele: await r.json() } satisfies RaspunsInele, { headers: { "Cache-Control": "no-store" } });
  } catch {
    return new Response(null, { status: 503 });
  }
}
