import { creeazaRutaChat } from "@/lib/agent/chat-ruta";
import { LIMITA_CORP_CHAT, chatDinCorp } from "@/lib/agent/rute";
import { cereApi } from "@/lib/api/server";
import { CALE, gresit, pazaScriere } from "../comun";

// Fără `export const dynamic = "force-dynamic"`: cu `cacheComponents` pornit, Next.js îl refuză la build, iar un
// handler POST rulează oricum la fiecare cerere, fără cache.

/** Una pe proces: numără fluxurile deschise ale tuturor cererilor (limitele stau în `lib/agent/chat-ruta.ts`). */
const ruta = creeazaRutaChat({ cale: `${CALE}/agent/chat`, cereApi });

/**
 * Întrebarea către agent. Corpul, în cuvintele panoului: `{ "mesaje": [{ "rol": "om" | "agent", "text": "…" }] }`.
 * Răspunsul este un flux SSE al panoului (`lib/agent/chat-flux.ts`): fluxul API-ului se citește aici și se rescrie,
 * deci în browser ajung doar `delta`, cel mult un `policy_proposal`, `done` și `error`, cu câmpurile panoului. Agentul
 * doar citește: din chat nu pleacă nicio comandă.
 */
export async function POST(cerere: Request) {
  // Originea (403), secțiunea (404), PIN-ul (401; fiecare întrebare costă apeluri la model), apoi `Content-Length` cel
  // mult 1 MiB (413), toate înainte de a citi corpul. Apoi corpul (400) și locul printre fluxurile deschise (429).
  const paza = pazaScriere(cerere, { json: true, maxCorp: LIMITA_CORP_CHAT });
  if (paza) return paza;
  const mesaje = chatDinCorp(await cerere.text());
  if (mesaje === null) return gresit(400, "corp");
  return ruta.raspunde(mesaje, cerere.signal);
}
