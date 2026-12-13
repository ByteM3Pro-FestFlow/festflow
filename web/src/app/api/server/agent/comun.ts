// Ce folosesc toate rutele secțiunii „Agent”. Apelurile pleacă de aici cu tokenul adăugat de `cereApi`; spre browser
// merg doar modelul de vedere și textele din `lib/agent/rute.ts`, niciodată corpul unui răspuns de pe server.
import { EVENIMENT, cereApi } from "@/lib/api/server";
import { dinAltaParte } from "@/lib/api/origine";
import { arePin, pinBun } from "@/lib/api/simulator";
import { creeazaAvertismente } from "@/lib/agent/avertismente";
import { agentPornit } from "@/lib/agent/flag";
import { decizieDinApi } from "@/lib/agent/din-api";
import { jsonMarginit } from "@/lib/agent/json-marginit";
import { numeLoc } from "@/lib/agent/nume-loc";
import { COMENZI, type Comanda, type ComandaDecizie, type Eroare, type Iesire, TEXTE, eroare, idValid, verificaScriere } from "@/lib/agent/rute";

export const CALE = `/v1/events/${EVENIMENT}`;
/** Cât așteaptă o rută după API, la fiecare apel. */
export const TIMP_MS = 8000;

/** Un apel spre API: răspunsul citit ca JSON (`null` fără corp), sau cum a eșuat. Nu aruncă niciodată. */
export async function cere(
  cale: string,
  corp?: string,
  metoda?: "POST" | "PUT" | "DELETE",
): Promise<{ iesire: Iesire; date: unknown }> {
  try {
    // Fără redirecționări: un 3xx de la server nu duce tokenul și corpul spre altă cale.
    const oprire = new AbortController();
    const r = await cereApi(cale, AbortSignal.any([AbortSignal.timeout(TIMP_MS), oprire.signal]), corp, metoda, { redirect: "error" });
    if (!r.ok) {
      // Corpul unei erori nu se citește: nu ajunge nicăieri.
      await r.body?.cancel().catch(() => {});
      return { iesire: { fel: "raspuns", status: r.status }, date: null };
    }
    if (r.status === 204) return { iesire: { fel: "raspuns", status: 204 }, date: null };
    try {
      // Cel mult 2 MiB (`LIMITA_JSON_API`); peste, sau un JSON stricat, e un răspuns fără forma contractului.
      return { iesire: { fel: "raspuns", status: r.status }, date: await jsonMarginit(r, oprire) };
    } catch {
      return { iesire: { fel: "forma" }, date: null };
    }
  } catch (e) {
    const timp = e instanceof Error && (e.name === "TimeoutError" || e.name === "AbortError");
    return { iesire: timp ? { fel: "timp" } : { fel: "retea" }, date: null };
  }
}

export const reusit = (i: Iesire) => i.fel === "raspuns" && i.status >= 200 && i.status < 300;

const FARA_CACHE = { "Cache-Control": "no-store" };
export const json = (corp: unknown, status = 200) => Response.json(corp, { status, headers: FARA_CACHE });
export const gresit = (status: number, cod: Eroare["cod"]) => json({ ok: false, cod, text: TEXTE[cod as keyof typeof TEXTE] } satisfies Eroare, status);

/**
 * Paza unei scrieri (`verificaScriere`): originea și `Content-Type` (403), secțiunea pornită (404), PIN-ul operatorului,
 * același cu al camerei de control a simulatorului (401; fără `CONTROL_PIN` configurat trece, ca la simulator), apoi,
 * pentru o rută care citește corpul, `Content-Length` cel mult `maxCorp` (413). Corpul nu se citește înainte.
 */
export function pazaScriere(cerere: Request, { json: cuJson, maxCorp }: { json: boolean; maxCorp?: number }): Response | null {
  const r = verificaScriere({
    altaParte: dinAltaParte(cerere),
    cuJson,
    contentType: cerere.headers.get("content-type"),
    pornit: agentPornit(),
    pinBun: pinBun(cerere),
    ...(maxCorp !== undefined && { lungime: { valoare: cerere.headers.get("content-length"), max: maxCorp } }),
  });
  avertismente.dupaPaza(r, arePin);
  return r ? gresit(r.status, r.cod) : null;
}

/** Jurnalul serverului: o linie pentru un panou fără PIN, cel mult una pe minut pentru un PIN greșit; fără valori. */
const avertismente = creeazaAvertismente((text) => console.warn(text), () => Date.now());

/** Răspunsul unei comenzi pe o decizie: decizia nouă, sau eroarea cu decizia proaspătă când serverul spune 409. */
export async function raspunsDecizie(comanda: Comanda, id: string, iesire: Iesire, date: unknown): Promise<Response> {
  if (reusit(iesire)) {
    const d = decizieDinApi(date, { numeLoc });
    return d.ok ? json({ ok: true, decizie: d.valoare }) : json(eroare(comanda, { fel: "forma" }).corp, 502);
  }
  const { status, corp } = eroare(comanda, iesire);
  if (iesire.fel === "raspuns" && iesire.status === 409) {
    // Contractul nu pune decizia în 409, deci o citim din nou, ca omul să vadă de ce nu se mai poate.
    const proaspata = await cere(`${CALE}/agent/decisions/${id}`);
    const d = reusit(proaspata.iesire) ? decizieDinApi(proaspata.date, { numeLoc }) : null;
    if (d?.ok) return json({ ...corp, decizie: d.valoare } satisfies Eroare, status);
  }
  return json(corp, status);
}

/** `POST .../agent/decizii/[id]/accepta|respinge|anuleaza`: paza, id-ul verificat înaintea căii, apoi comanda. */
export async function comandaDecizie(cerere: Request, params: Promise<{ id: string }>, comanda: ComandaDecizie): Promise<Response> {
  const paza = pazaScriere(cerere, { json: true });
  if (paza) return paza;
  const { id } = await params;
  if (!idValid(id)) return gresit(400, "id");
  const { iesire, date } = await cere(`${CALE}/agent/decisions/${id}/${COMENZI[comanda]}`, undefined, "POST");
  return raspunsDecizie(comanda, id, iesire, date);
}
