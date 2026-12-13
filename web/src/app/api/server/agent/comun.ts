// Ce folosesc toate rutele secțiunii „Agent”. Apelurile pleacă de aici cu tokenul adăugat de `cereApi`; spre browser
// merg doar modelul de vedere și textele din `lib/agent/rute.ts`, niciodată corpul unui răspuns de pe server.
import { EVENIMENT, cereApi } from "@/lib/api/server";
import { dinAltaParte } from "@/lib/api/origine";
import { agentPornit } from "@/lib/agent/flag";
import { ceasDinApi, decizieDinApi } from "@/lib/agent/din-api";
import { numeLoc } from "@/lib/agent/nume-loc";
import { COMENZI, type Comanda, type ComandaDecizie, type Eroare, type Iesire, TEXTE, eroare, idValid } from "@/lib/agent/rute";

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
    const r = await cereApi(cale, AbortSignal.timeout(TIMP_MS), corp, metoda);
    if (!r.ok) {
      // Corpul unei erori nu se citește: nu ajunge nicăieri.
      await r.body?.cancel().catch(() => {});
      return { iesire: { fel: "raspuns", status: r.status }, date: null };
    }
    if (r.status === 204) return { iesire: { fel: "raspuns", status: 204 }, date: null };
    try {
      return { iesire: { fel: "raspuns", status: r.status }, date: await r.json() };
    } catch {
      return { iesire: { fel: "forma" }, date: null };
    }
  } catch (e) {
    const timp = e instanceof Error && (e.name === "TimeoutError" || e.name === "AbortError");
    return { iesire: timp ? { fel: "timp" } : { fel: "retea" }, date: null };
  }
}

export const reusit = (i: Iesire) => i.fel === "raspuns" && i.status >= 200 && i.status < 300;

/** Ora serii de acum, pentru termenul propunerilor. `null` când ceasul nu răspunde: propunerile nu mai spun termenul. */
export async function acumPeCeas(): Promise<number | null> {
  const { iesire, date } = await cere("/v1/clock");
  if (!reusit(iesire)) return null;
  const c = ceasDinApi(date);
  return c.ok ? c.valoare.acumMs : null;
}

const FARA_CACHE = { "Cache-Control": "no-store" };
export const json = (corp: unknown, status = 200) => Response.json(corp, { status, headers: FARA_CACHE });
export const gresit = (status: number, cod: Eroare["cod"]) => json({ ok: false, cod, text: TEXTE[cod as keyof typeof TEXTE] } satisfies Eroare, status);

/**
 * Paza unei scrieri: cererea vine din paginile panoului (403 altfel; `Content-Type: application/json` pentru POST,
 * ca un formular din altă pagină să nu poată trimite fără întrebarea CORS a browserului) și secțiunea e pornită (404).
 */
export function pazaScriere(cerere: Request, { json: cuJson }: { json: boolean }): Response | null {
  if (dinAltaParte(cerere) || (cuJson && !cerere.headers.get("content-type")?.startsWith("application/json"))) return gresit(403, "origine");
  if (!agentPornit()) return gresit(404, "oprit");
  return null;
}

/** Răspunsul unei comenzi pe o decizie: decizia nouă, sau eroarea cu decizia proaspătă când serverul spune 409. */
export async function raspunsDecizie(comanda: Comanda, id: string, iesire: Iesire, date: unknown): Promise<Response> {
  if (reusit(iesire)) {
    const d = decizieDinApi(date, { acumMs: await acumPeCeas(), numeLoc });
    return d.ok ? json({ ok: true, decizie: d.valoare }) : json(eroare(comanda, { fel: "forma" }).corp, 502);
  }
  const { status, corp } = eroare(comanda, iesire);
  if (iesire.fel === "raspuns" && iesire.status === 409) {
    // Contractul nu pune decizia în 409, deci o citim din nou, ca omul să vadă de ce nu se mai poate.
    const [proaspata, acumMs] = await Promise.all([cere(`${CALE}/agent/decisions/${id}`), acumPeCeas()]);
    const d = reusit(proaspata.iesire) ? decizieDinApi(proaspata.date, { acumMs, numeLoc }) : null;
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

/**
 * Mărimea corpului, verificată înainte de a citi ceva din el: `Content-Length` trebuie să existe (browserul îl trimite
 * mereu pentru un corp text) și să nu treacă de `limita` octeți. Altfel ruta răspunde 413 fără să citească corpul.
 */
export function marimeBuna(cerere: Request, limita: number): boolean {
  const n = cerere.headers.get("content-length");
  return n !== null && /^\d{1,10}$/.test(n) && Number(n) <= limita;
}

/** Corpul unei cereri prea mari sau fără `Content-Length`. */
export const preaMare = () => json({ ok: false, cod: "corp", text: TEXTE.corp } satisfies Eroare, 413);

/**
 * Corpul cererii ca text, citit cel mult până la `limita` octeți (după `marimeBuna`, o a doua pază, pe octeții care
 * chiar vin). `null` pentru un corp mai mare sau care nu e UTF-8.
 */
export async function corpLimitat(cerere: Request, limita: number): Promise<string | null> {
  if (!cerere.body) return "";
  const cititor = cerere.body.getReader();
  const bucati: Uint8Array[] = [];
  let n = 0;
  try {
    for (;;) {
      const { done, value } = await cititor.read();
      if (done) break;
      n += value.length;
      if (n > limita) {
        await cititor.cancel().catch(() => {});
        return null;
      }
      bucati.push(value);
    }
    const tot = new Uint8Array(n);
    let i = 0;
    for (const b of bucati) {
      tot.set(b, i);
      i += b.length;
    }
    return new TextDecoder("utf-8", { fatal: true }).decode(tot);
  } catch {
    return null;
  }
}
