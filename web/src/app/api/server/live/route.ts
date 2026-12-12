import { EVENIMENT, cereApi } from "@/lib/api/server";

/** Fluxul live al API-ului, trecut mai departe cu tokenul adăugat. */
export async function GET(request: Request) {
  try {
    const r = await cereApi(`/v1/events/${EVENIMENT}/live`, request.signal);
    if (r.ok && r.body) {
      return new Response(r.body, { headers: { "Content-Type": "text/event-stream", "Cache-Control": "no-store" } });
    }
  } catch {
    // Serverul nu răspunde: panoul încearcă din nou mai târziu.
  }
  return new Response(null, { status: 503 });
}
