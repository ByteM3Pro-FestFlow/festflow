import { cereApi } from "@/lib/api/server";

/**
 * Cere o notificare de activare pe un telefon al echipei. Serverul doar crește un contor al marionetei; puntea de
 * pe Mac îl vede și îi dă semnal aplicației, care arată activarea cea mai apropiată de locul în care se află.
 */
export async function POST(cerere: Request, { params }: RouteContext<"/api/server/marionete/[id]/notifica">) {
  // Ca la mutare: fără asta, orice pagină deschisă în același browser ar putea trimite notificări.
  const dinAltaParte = !["same-origin", null].includes(cerere.headers.get("sec-fetch-site"));
  if (dinAltaParte || !cerere.headers.get("content-type")?.startsWith("application/json")) return new Response(null, { status: 403 });
  const { id } = await params;
  try {
    const r = await cereApi(`/v1/simulation/puppets/${encodeURIComponent(id)}/notify`, AbortSignal.timeout(4000), "");
    return new Response(r.body, { status: r.status, headers: { "Content-Type": "application/json" } });
  } catch {
    return new Response(null, { status: 503 });
  }
}
