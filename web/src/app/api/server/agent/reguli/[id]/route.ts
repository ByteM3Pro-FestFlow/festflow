import { type RaspunsRegula, eroare, idValid } from "@/lib/agent/rute";
import { CALE, cere, gresit, json, pazaScriere, reusit } from "../../comun";

/** Șterge o regulă permanentă a agentului. */
export async function DELETE(cerere: Request, { params }: RouteContext<"/api/server/agent/reguli/[id]">) {
  const paza = pazaScriere(cerere, { json: false });
  if (paza) return paza;
  const { id } = await params;
  if (!idValid(id)) return gresit(400, "id");
  const { iesire } = await cere(`${CALE}/agent/policies/${id}`, undefined, "DELETE");
  if (reusit(iesire)) return json({ ok: true } satisfies RaspunsRegula);
  const { status, corp } = eroare("regula", iesire);
  return json(corp, status);
}
