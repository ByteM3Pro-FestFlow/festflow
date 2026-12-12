import { type NextRequest } from "next/server";
import { COMENZI, arePin, pinBun, simulator } from "@/lib/api/simulator";

/** Ce primește harta când cere doar oamenii: pozițiile lor și porțile, pentru trecerea de la metri la coordonate. */
const PENTRU_HARTA = new Set(["legatura", "hello", "oameni", "semn"]);

/**
 * Starea simulatorului, ca flux: ceas, zone, porți, personal, provocări, setări și jurnal. Cu `?oameni`, fluxul duce
 * în schimb pozițiile tuturor oamenilor din simulare, pentru hartă. Citirea nu cere PIN; comenzile, da.
 */
export async function GET(cerere: NextRequest) {
  const doarOameni = cerere.nextUrl.searchParams.has("oameni");
  let opreste = () => {};
  const flux = new ReadableStream({
    start(control) {
      const text = new TextEncoder();
      const scrie = (nume: string, date: unknown) => {
        if (doarOameni ? !PENTRU_HARTA.has(nume) : nume === "oameni") return;
        try {
          control.enqueue(text.encode(`event: ${nume}\ndata: ${JSON.stringify(date)}\n\n`));
        } catch {
          opreste();
        }
      };
      scrie("acces", { pin: arePin });
      const dezaboneaza = simulator.aboneaza(scrie);
      const semn = setInterval(() => scrie("semn", {}), 5000);
      opreste = () => {
        clearInterval(semn);
        dezaboneaza();
      };
      cerere.signal.addEventListener("abort", opreste);
    },
    cancel: () => opreste(),
  });
  return new Response(flux, {
    headers: { "Content-Type": "text/event-stream", "Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no" },
  });
}

/** Fără asta, un HEAD ar porni fluxul din GET fără să îl citească vreodată, iar abonarea ar rămâne. */
export function HEAD() {
  return new Response(null, { headers: { "Content-Type": "text/event-stream" } });
}

const CEL_MULT = 20_000;

export async function POST(cerere: Request) {
  // Fără asta, orice pagină deschisă în același browser ar putea conduce simularea.
  const origine = cerere.headers.get("origin");
  const dinAltaParte =
    !["same-origin", null].includes(cerere.headers.get("sec-fetch-site")) || (origine !== null && origine !== new URL(cerere.url).origin);
  if (dinAltaParte || !cerere.headers.get("content-type")?.startsWith("application/json")) return new Response(null, { status: 403 });
  if (!pinBun(cerere)) return Response.json({ type: "error", message: "PIN greșit." }, { status: 401 });
  if (Number(cerere.headers.get("content-length") ?? 0) > CEL_MULT) return new Response(null, { status: 413 });
  let comanda;
  try {
    const text = await cerere.text();
    if (text.length > CEL_MULT) return new Response(null, { status: 413 });
    comanda = JSON.parse(text);
  } catch {
    return new Response(null, { status: 422 });
  }
  if (!COMENZI.has(comanda?.cmd)) return Response.json({ type: "error", message: "Comandă necunoscută." }, { status: 422 });
  return Response.json(await simulator.comanda(comanda));
}
