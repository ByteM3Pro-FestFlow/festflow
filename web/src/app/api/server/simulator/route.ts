import { type NextRequest } from "next/server";
import { COMENZI, arePin, pinBun, simulator } from "@/lib/api/simulator";

/** Starea simulatorului, ca flux: ceas, zone, porți, personal, provocări, setări și jurnal. */
export async function GET(cerere: NextRequest) {
  let opreste = () => {};
  const flux = new ReadableStream({
    start(control) {
      const text = new TextEncoder();
      const scrie = (nume: string, date: unknown) => {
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

export async function POST(cerere: Request) {
  // Fără asta, orice pagină deschisă în același browser ar putea conduce simularea.
  const dinAltaParte = !["same-origin", null].includes(cerere.headers.get("sec-fetch-site"));
  if (dinAltaParte || !cerere.headers.get("content-type")?.startsWith("application/json")) return new Response(null, { status: 403 });
  if (!pinBun(cerere)) return Response.json({ type: "error", message: "PIN greșit." }, { status: 401 });
  let comanda;
  try {
    comanda = await cerere.json();
  } catch {
    return new Response(null, { status: 422 });
  }
  if (!COMENZI.has(comanda?.cmd)) return Response.json({ type: "error", message: "Comandă necunoscută." }, { status: 422 });
  return Response.json(await simulator.comanda(comanda));
}
