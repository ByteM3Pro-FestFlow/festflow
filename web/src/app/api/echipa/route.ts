import { connection } from "next/server";

// Echipa demo-ului: câți angajați sunt în fiecare zonă și cererile adminului, cu răspunsurile lor.
// Stă în memoria serverului panoului, ca laptopul adminului și telefonul angajatului să vadă același lucru.
// Ține locul endpoint-urilor de personal din docs/06-backend.md și se pierde la repornirea containerului `web`.

type Echipa = { epoca: string; versiune: number; personal: Record<string, number> | null; cereri: object[] };

const MAXIM_OCTETI = 256 * 1024;
const MAXIM_CERERI = 200;
// În dezvoltare, modulul se reîncarcă la fiecare schimbare; starea rămâne pe `globalThis`.
const tine = globalThis as { festflowEchipa?: Echipa };
/** `epoca` se schimbă la fiecare repornire, ca un browser să nu scrie peste o echipă pe care nu a citit-o. */
const echipa = () => (tine.festflowEchipa ??= { epoca: crypto.randomUUID(), versiune: 0, personal: null, cereri: [] });

const faraCache = { "Cache-Control": "no-store" };
const obiect = (x: unknown): x is Record<string, unknown> => typeof x === "object" && x !== null && !Array.isArray(x);

function citeste(text: string): Pick<Echipa, "epoca" | "versiune" | "personal" | "cereri"> | null {
  try {
    const c: unknown = JSON.parse(text);
    if (!obiect(c) || typeof c.epoca !== "string" || typeof c.versiune !== "number") return null;
    if (!obiect(c.personal) || !Array.isArray(c.cereri) || c.cereri.length > MAXIM_CERERI || !c.cereri.every(obiect)) return null;
    const personal = Object.entries(c.personal);
    if (personal.length > 50 || !personal.every(([, n]) => Number.isInteger(n) && (n as number) >= 0 && (n as number) <= 10_000)) return null;
    return { epoca: c.epoca, versiune: c.versiune, personal: c.personal as Record<string, number>, cereri: c.cereri };
  } catch {
    return null;
  }
}

export async function GET() {
  await connection();
  return Response.json(echipa(), { headers: faraCache });
}

/**
 * Scrie echipa doar dacă browserul pleacă de la versiunea de pe server. Altfel răspunde 409 cu echipa de acum,
 * iar browserul își reface schimbarea peste ea: două dispozitive nu își șterg una alteia răspunsurile.
 */
export async function POST(cerere: Request) {
  const dinAltaParte = !["same-origin", null].includes(cerere.headers.get("sec-fetch-site"));
  if (dinAltaParte || !cerere.headers.get("content-type")?.startsWith("application/json")) return new Response(null, { status: 403 });
  const text = await cerere.text();
  if (text.length > MAXIM_OCTETI) return new Response(null, { status: 413 });
  const noua = citeste(text);
  if (!noua) return new Response(null, { status: 400 });
  const acum = echipa();
  if (noua.epoca !== acum.epoca || noua.versiune !== acum.versiune) return Response.json(acum, { status: 409, headers: faraCache });
  tine.festflowEchipa = { ...noua, versiune: acum.versiune + 1 };
  return Response.json(tine.festflowEchipa, { headers: faraCache });
}
