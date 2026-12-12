import { connection } from "next/server";
import type { components } from "@/lib/api/schema";
import { EVENIMENT, apel, indisponibil } from "@/lib/api/server";
import type { Marioneta } from "@/lib/live";

type Schemas = components["schemas"];

/** Marionetele, fiecare cu timpul ei pe zone. Statisticile unui telefon se cer doar pentru ele. */
export async function GET() {
  await connection();
  try {
    const raspuns = await apel("/v1/simulation/puppets");
    if (!raspuns.ok) return indisponibil();
    const { puppets }: Schemas["PuppetList"] = await raspuns.json();
    const lista = await Promise.all(
      puppets.map(async (p): Promise<Marioneta> => {
        const r = await apel(`/v1/devices/${p.device_id}/events/${EVENIMENT}/stats`);
        return { ...p, statistici: r.ok ? ((await r.json()) as Schemas["VisitorStats"]) : undefined };
      }),
    );
    return Response.json(lista);
  } catch {
    return indisponibil();
  }
}
