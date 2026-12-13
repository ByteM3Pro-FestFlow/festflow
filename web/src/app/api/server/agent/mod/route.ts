import { MOD_SPRE_API, stareAgentDinApi } from "@/lib/agent/din-api";
import { type RaspunsMod, MAX_CORP_MOD, eroare, modDinCorp } from "@/lib/agent/rute";
import { CALE, cere, gresit, json, pazaScriere, reusit } from "../comun";

/** Schimbă modul agentului. Corpul: `{ "mod": "oprit" | "supravegheat" | "autonom" }`. Întoarce starea de după. */
export async function POST(cerere: Request) {
  // Mărimea se verifică din `Content-Length`, înainte de a citi corpul.
  const paza = pazaScriere(cerere, { json: true, maxCorp: MAX_CORP_MOD });
  if (paza) return paza;
  const mod = modDinCorp(await cerere.text());
  if (mod === null) return gresit(400, "corp");
  const { iesire, date } = await cere(`${CALE}/agent/mode`, JSON.stringify({ mode: MOD_SPRE_API[mod] }), "PUT");
  if (!reusit(iesire)) {
    const { status, corp } = eroare("mod", iesire);
    return json(corp, status);
  }
  const m = stareAgentDinApi(date);
  if (!m.ok) return json(eroare("mod", { fel: "forma" }).corp, 502);
  return json({ ok: true, ...m.valoare } satisfies RaspunsMod);
}
