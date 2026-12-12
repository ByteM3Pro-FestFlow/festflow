import { type NextRequest } from "next/server";
import { apel, indisponibil } from "@/lib/api/server";

export async function POST(cerere: NextRequest, { params }: RouteContext<"/api/marionete/[id]/muta">) {
  const { id } = await params;
  try {
    const raspuns = await apel(`/v1/simulation/puppets/${encodeURIComponent(id)}/move`, {
      method: "POST",
      body: await cerere.text(),
    });
    return new Response(raspuns.body, {
      status: raspuns.status,
      headers: { "Content-Type": "application/json" },
    });
  } catch {
    return indisponibil();
  }
}
