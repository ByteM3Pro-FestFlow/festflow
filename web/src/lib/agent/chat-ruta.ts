// Ruta chatului, după paza ei (`app/api/server/agent/chat/route.ts`): apelul spre API și fluxul rescris spre browser.
// Rețeaua vine din afară (`cereApi`), ca testele să o conducă. Limitele țin ca un singur om cu PIN-ul să nu poată ține
// deschise fără sfârșit nici panoul, nici cheia API-ului.
import { VIATA, traducator } from "./chat-flux.ts";
import { TEXTE, eroareChat } from "./rute.ts";

export type LimiteChat = {
  /** Cât se așteaptă răspunsul API-ului (antetele), înainte de flux. */
  ANTET_MS: number;
  /** Cât poate tăcea API-ul cât ruta așteaptă o bucată nouă; semnele de viață ale API-ului contează ca octeți. */
  TACERE_MS: number;
  /** Cât de des trimite ruta un semn de viață al ei, ca tunelul să nu închidă legătura. */
  VIATA_MS: number;
  /** Cât poate dura un flux în total, cu semne de viață sau fără; apoi eroare și închidere. */
  DURATA_MS: number;
  /** Câte fluxuri de chat pot fi deschise deodată în procesul panoului; următoarea cerere primește 429 `ocupat`. */
  FLUXURI: number;
  /**
   * Câți octeți pot aștepta în coada spre un browser care nu citește. Ruta nu mai citește din API cât coada e plină;
   * dacă semnele de viață o umplu totuși peste limită, fluxul se oprește cu eroare.
   */
  COADA_OCTETI: number;
};

export const LIMITE_CHAT: LimiteChat = {
  ANTET_MS: 15_000,
  TACERE_MS: 75_000,
  VIATA_MS: 15_000,
  DURATA_MS: 180_000,
  FLUXURI: 8,
  COADA_OCTETI: 256 * 1024,
};

/** Coada spre browser de la care ruta nu mai citește din API (cel mult un sfert din limită, cel mult 64 KiB). */
const pragCitire = (l: LimiteChat) =>
  Math.max(1, Math.min(64 * 1024, Math.floor(l.COADA_OCTETI / 4)));

export type CereApi = (
  cale: string,
  semnal: AbortSignal,
  corp?: string,
  metoda?: "POST" | "PUT" | "DELETE",
  optiuni?: { redirect?: RequestRedirect },
) => Promise<Response>;

const ANTETE_FLUX = {
  "Content-Type": "text/event-stream; charset=utf-8",
  "Cache-Control": "no-store, no-transform",
  "X-Accel-Buffering": "no",
};

/** Tipul media al răspunsului, fără parametri, cu litere mici. */
const tipMedia = (r: Response) =>
  (r.headers.get("Content-Type") ?? "").split(";")[0].trim().toLowerCase();

/** Un răspuns bun al API-ului e un flux SSE; o pagină HTML cu 200 (tunelul) nu e. */
const esteFlux = (r: Response) => tipMedia(r) === "text/event-stream";

/** Cât se citește din corpul unui 503 ca să se vadă dacă e eroarea contractului. */
const CORP_EROARE = 4096;

/**
 * Un 503 cu eroarea contractului (`Error`: `code` și `message`) cu codul `agent_unavailable`. Corpul se citește doar
 * dacă e JSON și doar până la `CORP_EROARE` octeți; peste, nu e eroarea contractului.
 */
async function agentIndisponibil(r: Response): Promise<boolean> {
  if (tipMedia(r) !== "application/json" || !r.body) return false;
  const cititor = r.body.getReader();
  const decodor = new TextDecoder();
  let text = "";
  let octeti = 0;
  try {
    for (;;) {
      const { done, value } = await cititor.read();
      if (done) break;
      octeti += value.byteLength;
      if (octeti > CORP_EROARE) return false;
      text += decodor.decode(value, { stream: true });
    }
    const x: unknown = JSON.parse(text + decodor.decode());
    if (typeof x !== "object" || x === null) return false;
    const { code, message } = x as { code?: unknown; message?: unknown };
    return code === "agent_unavailable" && typeof message === "string";
  } catch {
    return false;
  } finally {
    cititor.cancel().catch(() => {});
  }
}

const json = (corp: unknown, status: number) =>
  Response.json(corp, { status, headers: { "Cache-Control": "no-store" } });

export function creeazaRutaChat({
  cale,
  cereApi,
  limite = LIMITE_CHAT,
  traducator: fabricaTraducator = traducator,
}: {
  cale: string;
  cereApi: CereApi;
  limite?: LimiteChat;
  /** Doar pentru teste: traducătorul fluxului. */
  traducator?: () => Pick<
    ReturnType<typeof traducator>,
    "bucata" | "inactiv" | "sfarsit"
  >;
}) {
  let deschise = 0;

  /** Conversația, deja verificată, spre agent; răspunsul este fluxul panoului sau o eroare JSON. */
  async function raspunde(
    mesaje: { role: "user" | "assistant"; text: string }[],
    semnalCerere: AbortSignal,
  ): Promise<Response> {
    if (deschise >= limite.FLUXURI)
      return json({ ok: false, cod: "ocupat", text: TEXTE.ocupat }, 429);
    deschise++;
    let eliberat = false;
    // Locul se eliberează o singură dată, oricum s-ar termina cererea.
    const elibereaza = () => {
      if (eliberat) return;
      eliberat = true;
      deschise--;
    };

    // Apelul se oprește când browserul pleacă, când antetele nu vin la timp, când fluxul tace prea mult sau durează prea mult.
    const oprire = new AbortController();
    const semnal = AbortSignal.any([semnalCerere, oprire.signal]);
    const asteptare = setTimeout(
      () => oprire.abort(new DOMException("antete", "TimeoutError")),
      limite.ANTET_MS,
    );
    let r: Response;
    try {
      // Fără redirecționări: un 3xx nu duce conversația (și tokenul) spre altă adresă; devine „Serverul nu răspunde”.
      r = await cereApi(
        cale,
        semnal,
        JSON.stringify({ messages: mesaje }),
        "POST",
        { redirect: "error" },
      );
    } catch {
      clearTimeout(asteptare);
      elibereaza();
      const { status, corp } = eroareChat(
        oprire.signal.aborted ? { fel: "timp" } : { fel: "retea" },
      );
      return json(corp, status);
    }

    if (!r.ok || !r.body || !esteFlux(r)) {
      // Doar eroarea JSON a contractului pentru un agent indisponibil se citește, cel mult `CORP_EROARE` octeți și tot
      // în timpul antetelor; orice alt corp (o pagină a tunelului, un 200 care nu e flux) se aruncă necitit.
      const indisponibil = r.status === 503 && (await agentIndisponibil(r));
      clearTimeout(asteptare);
      oprire.abort();
      await r.body?.cancel().catch(() => {});
      elibereaza();
      if (indisponibil)
        return json(
          { ok: false, cod: "indisponibil", text: TEXTE.indisponibil },
          503,
        );
      if (r.status === 422)
        return json({ ok: false, cod: "corp", text: TEXTE.corp }, 400);
      const { status, corp } = eroareChat(
        r.ok ? { fel: "forma" } : { fel: "raspuns", status: r.status },
      );
      return json(corp, status);
    }
    clearTimeout(asteptare);

    const sursa = r.body.getReader();
    const t = fabricaTraducator();
    const codor = new TextEncoder();
    const prag = pragCitire(limite);
    let iesire: ReadableStreamDefaultController<Uint8Array> | null = null;
    let inchis = false;
    let tacere: ReturnType<typeof setTimeout> | undefined;
    let viata: ReturnType<typeof setInterval> | undefined;
    let durata: ReturnType<typeof setTimeout> | undefined;

    const inchide = () => {
      if (inchis) return;
      inchis = true;
      clearTimeout(tacere);
      clearInterval(viata);
      clearTimeout(durata);
      semnalCerere.removeEventListener("abort", inchide);
      oprire.abort();
      sursa.cancel().catch(() => {});
      elibereaza();
      try {
        iesire?.close();
      } catch {
        // Deja închis sau anulat de browser.
      }
    };

    const scrie = (text: string) => {
      if (inchis || text === "" || !iesire) return;
      try {
        iesire.enqueue(codor.encode(text));
      } catch {
        inchide();
        return;
      }
      // Coada spre un browser care nu citește: peste limită, fluxul se oprește.
      const inCoada = prag - (iesire.desiredSize ?? 0);
      if (inCoada > limite.COADA_OCTETI) {
        try {
          iesire.enqueue(codor.encode(t.inactiv()));
        } catch {
          // Coada nu mai primește nimic.
        }
        inchide();
      }
    };

    /** Eroarea panoului (dacă fluxul nu s-a încheiat deja), apoi închiderea. */
    const opresteCuEroare = () => {
      scrie(t.inactiv());
      inchide();
    };

    const flux = new ReadableStream<Uint8Array>(
      {
        start(c) {
          iesire = c;
          // Semnul de viață al rutei pleacă doar când coada spre browser e goală: nu se adună la un browser care nu citește.
          viata = setInterval(() => {
            if ((iesire?.desiredSize ?? 0) >= prag) scrie(VIATA);
          }, limite.VIATA_MS);
          durata = setTimeout(opresteCuEroare, limite.DURATA_MS);
          if (semnalCerere.aborted) inchide();
          else semnalCerere.addEventListener("abort", inchide, { once: true });
        },
        // Ruta citește din API doar când coada spre browser are loc: un browser care nu citește oprește citirea. O
        // bucată care nu dă nimic de trimis (semne de viață, evenimente necunoscute) nu oprește citirea: fluxul cere o
        // citire nouă doar după ce primește ceva, deci aici se citește până iese ceva sau până se închide.
        async pull() {
          try {
            await pompa();
          } catch {
            // Orice eroare neprevăzută (în traducător, de pildă) închide fluxul pe loc și eliberează locul.
            clearTimeout(tacere);
            opresteCuEroare();
          }
        },
        cancel() {
          // Browserul a închis cererea („Oprește”, pagina părăsită): se oprește și apelul spre API.
          inchide();
        },
      },
      new ByteLengthQueuingStrategy({ highWaterMark: prag }),
    );

    async function pompa() {
      while (!inchis) {
        clearTimeout(tacere);
        tacere = setTimeout(opresteCuEroare, limite.TACERE_MS);
        let x: ReadableStreamReadResult<Uint8Array>;
        try {
          x = await sursa.read();
        } catch {
          // Legătura cu API-ul a căzut în mijlocul răspunsului.
          clearTimeout(tacere);
          opresteCuEroare();
          return;
        }
        clearTimeout(tacere);
        if (inchis) return;
        if (x.done) {
          // Fără `done` sau `error` înainte, răspunsul s-a rupt: `sfarsit` scrie eroarea.
          scrie(t.sfarsit());
          inchide();
          return;
        }
        const { text, gata } = t.bucata(x.value);
        scrie(text);
        if (gata) inchide();
        if (text !== "") return;
      }
    }

    return new Response(flux, { headers: ANTETE_FLUX });
  }

  return { raspunde, deschise: () => deschise };
}
