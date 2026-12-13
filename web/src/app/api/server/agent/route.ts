import { connection } from "next/server";
import { agentPornit } from "@/lib/agent/flag";
import { arePin } from "@/lib/api/simulator";
import { type Mapat, ceasDinApi, deciziiDinApi, portiDinApi, posturiDinApi, reguliDinApi, scorDinApi, stareAgentDinApi } from "@/lib/agent/din-api";
import { numeLoc } from "@/lib/agent/nume-loc";
import { type Iesire, textAgentLipsa, textParte } from "@/lib/agent/rute";
import type { InstantaneuAgent, Parte } from "@/lib/agent/tipuri";
import { CALE, cere, gresit, json, reusit } from "./comun";

type NumeParte = "agent" | "decizii" | "porti" | "scor" | "reguli" | "posturi";

/** Ce a răspuns serverul la un apel, ca parte a paginii: datele transformate sau de ce lipsesc. */
function parte<T>(r: { iesire: Iesire; date: unknown }, transforma: (date: unknown) => Mapat<T>, text = textParte): Parte<T> {
  if (!reusit(r.iesire)) {
    // 404: serverul nu are încă endpoint-ul; pagina reîncearcă mai rar.
    const neimplementat = r.iesire.fel === "raspuns" && r.iesire.status === 404;
    return { ok: false, text: text(r.iesire), ...(neimplementat && { neimplementat: true as const }) };
  }
  const m = transforma(r.date);
  return m.ok ? { ok: true, date: m.valoare } : { ok: false, text: text({ fel: "forma" }) };
}

const NIMIC = Promise.resolve(null);

/**
 * Tabloul secțiunii „Agent”, din apeluri paralele. Fiecare parte reușește sau nu pe cont propriu: dacă necesarul pe
 * porți nu răspunde, porțile spun asta, iar restul vine. `?parti=porti,scor` cere doar unele părți (după un mesaj
 * `operations_updated`); `posturi` este personalul din tabloul operațional. Răspunsul este mereu 200 cu modelul de vedere, niciodată o pagină de eroare.
 */
export async function GET(cerere: Request) {
  await connection();
  if (!agentPornit()) return gresit(404, "oprit");
  const cerute = new URL(cerere.url).searchParams.get("parti");
  const vrea = (p: NumeParte) => cerute === null || cerute.split(",").includes(p);

  const [ceas, agent, lista, necesar, operatiuni, reguli] = await Promise.all([
    cere("/v1/clock"),
    vrea("agent") ? cere(`${CALE}/agent/mode`) : NIMIC,
    vrea("decizii") ? cere(`${CALE}/agent/decisions?limit=50`) : NIMIC,
    vrea("porti") ? cere(`${CALE}/gate-staffing`) : NIMIC,
    vrea("porti") || vrea("scor") || vrea("posturi") ? cere(`${CALE}/operations`) : NIMIC,
    vrea("reguli") ? cere(`${CALE}/agent/policies`) : NIMIC,
  ]);

  const c = reusit(ceas.iesire) ? ceasDinApi(ceas.date) : null;
  const ctx = { numeLoc };
  const opDate = operatiuni && reusit(operatiuni.iesire) ? operatiuni.date : null;
  const tot: InstantaneuAgent = { ceas: c?.ok ? c.valoare : null, simulat: null, cerePin: arePin };
  const simulate: boolean[] = [];

  if (agent) tot.agent = parte(agent, stareAgentDinApi, textAgentLipsa);
  if (lista) {
    const p = parte(lista, (d) => deciziiDinApi(d, ctx));
    if (p.ok) simulate.push(p.date.simulat);
    tot.decizii = p.ok ? { ok: true, date: { decizii: p.date.decizii, revizie: p.date.revizie, necitite: p.date.necitite } } : p;
  }
  if (necesar) {
    const p = parte(necesar, (d) => portiDinApi(d, opDate, numeLoc));
    if (p.ok) simulate.push(p.date.simulat);
    tot.porti = p.ok ? { ok: true, date: p.date.porti } : p;
  }
  if (vrea("scor") && operatiuni) {
    const p = parte(operatiuni, scorDinApi);
    if (p.ok) simulate.push(p.date.simulat);
    tot.scor = p.ok ? { ok: true, date: p.date.scor } : p;
  }
  if (vrea("posturi") && operatiuni) {
    // Personalul din tabloul operațional: doar modelul de vedere pleacă spre browser, niciodată rândurile serverului.
    const p = parte(operatiuni, (d) => posturiDinApi(d, numeLoc));
    if (p.ok) simulate.push(p.date.simulat);
    tot.posturi = p;
  }
  if (reguli) tot.reguli = parte(reguli, reguliDinApi);
  tot.simulat = simulate.length > 0 ? simulate.some(Boolean) : null;
  return json(tot);
}
