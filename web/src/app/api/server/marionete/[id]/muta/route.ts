import { cereApi } from "@/lib/api/server";

/** Singura scriere pe care o poate face browserul: mutarea unei marionete. */
export async function POST(cerere: Request, { params }: RouteContext<"/api/server/marionete/[id]/muta">) {
  // Fără asta, orice pagină deschisă în același browser ar putea muta telefoanele.
  const dinAltaParte = !["same-origin", null].includes(cerere.headers.get("sec-fetch-site"));
  if (dinAltaParte || !cerere.headers.get("content-type")?.startsWith("application/json")) return new Response(null, { status: 403 });
  const { id } = await params;
  try {
    const cale = `/v1/simulation/puppets/${encodeURIComponent(id)}/move`;
    const r = await cereApi(cale, AbortSignal.timeout(4000), await cerere.text());
    return new Response(r.body, { status: r.status, headers: { "Content-Type": "application/json" } });
  } catch {
    return new Response(null, { status: 503 });
  }
}
