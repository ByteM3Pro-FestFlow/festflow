import { VIATA, traducator } from "@/lib/agent/chat-flux";
import { LIMITA_CORP_CHAT, TEXTE, chatDinCorp, eroare } from "@/lib/agent/rute";
import { cereApi } from "@/lib/api/server";
import { CALE, corpLimitat, gresit, json, marimeBuna, pazaScriere, preaMare } from "../comun";

// Fără `export const dynamic = "force-dynamic"`: cu `cacheComponents` pornit, Next.js îl refuză la build, iar un
// handler POST rulează oricum la fiecare cerere, fără cache.

/** Cât se așteaptă răspunsul API-ului (antetele), înainte de flux. */
const ANTET_MS = 15_000;
/** Cât poate tăcea fluxul API-ului; semnele de viață contează ca octeți. */
const TACERE_MS = 75_000;
/** Cât de des trimite ruta un semn de viață al ei, ca tunelul să nu închidă legătura. */
const VIATA_MS = 15_000;

const ANTETE_FLUX = {
  "Content-Type": "text/event-stream; charset=utf-8",
  "Cache-Control": "no-store, no-transform",
  "X-Accel-Buffering": "no",
};

/**
 * Întrebarea către agent. Corpul, în cuvintele panoului: `{ "mesaje": [{ "rol": "om" | "agent", "text": "…" }] }`.
 * Răspunsul este un flux SSE al panoului (`lib/agent/chat-flux.ts`): fluxul API-ului se citește aici și se rescrie,
 * deci în browser ajung doar `delta`, `policy_proposal`, `done` și `error`, cu câmpurile panoului. Agentul doar citește:
 * din chat nu pleacă nicio comandă.
 */
export async function POST(cerere: Request) {
  const paza = pazaScriere(cerere, { json: true });
  if (paza) return paza;
  // Nimic din corp nu se citește înainte de mărime: fără `Content-Length` sau peste 256 KiB, 413.
  if (!marimeBuna(cerere, LIMITA_CORP_CHAT)) return preaMare();
  const corp = await corpLimitat(cerere, LIMITA_CORP_CHAT);
  const mesaje = corp === null ? null : chatDinCorp(corp);
  if (mesaje === null) return gresit(400, "corp");

  // Apelul se oprește când browserul pleacă, când antetele nu vin în 15 s sau când fluxul tace 75 s.
  const oprire = new AbortController();
  const semnal = AbortSignal.any([cerere.signal, oprire.signal]);
  const asteptare = setTimeout(() => oprire.abort(new DOMException("antete", "TimeoutError")), ANTET_MS);
  let r: Response;
  try {
    r = await cereApi(`${CALE}/agent/chat`, semnal, JSON.stringify({ messages: mesaje }), "POST");
  } catch {
    const { status, corp: e } = eroare("chat", oprire.signal.aborted ? { fel: "timp" } : { fel: "retea" });
    return json(e, status);
  } finally {
    clearTimeout(asteptare);
  }

  if (r.status !== 200 || !r.body) {
    // Corpul unei erori nu se citește: nu ajunge nicăieri.
    await r.body?.cancel().catch(() => {});
    if (r.status === 503) return json({ ok: false, cod: "indisponibil", text: TEXTE.indisponibil }, 503);
    if (r.status === 422) return gresit(400, "corp");
    const { status, corp: e } = eroare("chat", r.status === 200 ? { fel: "forma" } : { fel: "raspuns", status: r.status });
    return json(e, status);
  }

  const sursa = r.body.getReader();
  const t = traducator();
  const codor = new TextEncoder();
  let tacere: ReturnType<typeof setTimeout> | undefined;
  let viata: ReturnType<typeof setInterval> | undefined;
  let inchis = false;

  const opreste = () => {
    clearTimeout(tacere);
    clearInterval(viata);
    oprire.abort();
    sursa.cancel().catch(() => {});
  };

  const flux = new ReadableStream<Uint8Array>({
    start(iesire) {
      const scrie = (text: string) => {
        if (inchis || text === "") return;
        try {
          iesire.enqueue(codor.encode(text));
        } catch {
          // Browserul a plecat între timp.
        }
      };
      const inchide = () => {
        if (inchis) return;
        inchis = true;
        opreste();
        try {
          iesire.close();
        } catch {
          // Deja închis.
        }
      };
      const numaraTacerea = () => {
        clearTimeout(tacere);
        tacere = setTimeout(() => {
          scrie(t.inactiv());
          inchide();
        }, TACERE_MS);
      };
      numaraTacerea();
      viata = setInterval(() => scrie(VIATA), VIATA_MS);

      void (async () => {
        try {
          for (;;) {
            const { done, value } = await sursa.read();
            if (done) {
              // Fără `done` sau `error` înainte, răspunsul s-a rupt: `sfarsit` scrie eroarea.
              scrie(t.sfarsit());
              break;
            }
            numaraTacerea();
            const { text, gata } = t.bucata(value);
            scrie(text);
            if (gata) break;
          }
        } catch {
          // Legătura cu API-ul a căzut în mijlocul răspunsului.
          scrie(t.inactiv());
        }
        inchide();
      })();
    },
    cancel() {
      // Browserul a închis cererea („Oprește”, pagina părăsită): se oprește și apelul spre API.
      inchis = true;
      opreste();
    },
  });

  return new Response(flux, { headers: ANTETE_FLUX });
}
