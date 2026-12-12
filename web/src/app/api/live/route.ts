import { type NextRequest } from "next/server";
import { EVENIMENT, apel, indisponibil } from "@/lib/api/server";

export async function GET(cerere: NextRequest) {
  try {
    // Când se închide pagina, se închide și fluxul spre API.
    const raspuns = await apel(`/v1/events/${EVENIMENT}/live`, { signal: cerere.signal });
    if (!raspuns.ok) return indisponibil();
    return new Response(raspuns.body, {
      headers: {
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-cache, no-transform",
        "X-Accel-Buffering": "no",
      },
    });
  } catch {
    return indisponibil();
  }
}
