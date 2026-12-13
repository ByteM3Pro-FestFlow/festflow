import { connection } from "next/server";
import { agentPornit } from "@/lib/agent/flag";
import { deciziiDinApi } from "@/lib/agent/din-api";
import { numeLoc } from "@/lib/agent/nume-loc";
import { type RaspunsDecizii, eroare, revizieDinCerere } from "@/lib/agent/rute";
import type { Decizie } from "@/lib/agent/tipuri";
import { CALE, cere, gresit, json, reusit } from "../comun";

/** Cel mult atâtea pagini de câte 200 de decizii la o punere la zi; restul vine la următoarea. */
const PAGINI = 10;

/**
 * Deciziile schimbate după revizia `?dupa=N`, în ordinea reviziei, cu revizia de la care se cere data viitoare. Cererea
 * se repetă cu revizia din răspuns până la o listă goală, cum cere contractul (`listDecisions`).
 */
export async function GET(cerere: Request) {
  await connection();
  if (!agentPornit()) return gresit(404, "oprit");
  let revizie = revizieDinCerere(new URL(cerere.url).searchParams.get("dupa"));
  if (revizie === null) return gresit(400, "corp");
  const decizii: Decizie[] = [];
  const necitite: string[] = [];
  for (let i = 0; i < PAGINI; i++) {
    const { iesire, date } = await cere(`${CALE}/agent/decisions?after_revision=${revizie}&limit=200`);
    if (!reusit(iesire)) {
      // Ce s-a citit deja nu se pierde: pagina pune la zi cât a primit și cere restul data viitoare.
      if (decizii.length > 0) break;
      const { status, corp } = eroare("accepta", iesire);
      return json({ ...corp, text: corp.cod === "negasit" ? "Serverul nu are încă deciziile agentului." : corp.text }, status);
    }
    const m = deciziiDinApi(date, { numeLoc });
    if (!m.ok) return json(eroare("accepta", { fel: "forma" }).corp, 502);
    decizii.push(...m.valoare.decizii);
    // Fără id, locul din pagină nu ajunge: pagina și numărul ei.
    necitite.push(...m.valoare.necitite.map((id) => (id.startsWith("?") ? `?${i}${id}` : id)));
    if (m.valoare.decizii.length === 0 && m.valoare.necitite.length === 0) break;
    // Revizia nu scade niciodată, chiar dacă serverul ar trimite una mai mică.
    revizie = Math.max(revizie, m.valoare.revizie);
  }
  return json({ ok: true, decizii, revizie, necitite } satisfies RaspunsDecizii);
}
