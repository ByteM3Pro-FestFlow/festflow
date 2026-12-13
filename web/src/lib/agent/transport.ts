// Rețeaua magazinului secțiunii „Agent”, în browser: doar rutele panoului, niciodată API-ul direct (tokenul rămâne pe
// serverul Next.js). Fluxul live este același cu al hărții, citit cu același cititor.
import { citesteFlux } from "../flux-live";
import { MESAJE_AGENT } from "./din-api";
import type { Transport } from "./magazin";
import { ANTET_PIN, cuPin } from "./pin";
import { creeazaReconectare } from "./reconectare";
import { type Eroare, TEXTE } from "./rute";

const NUME = new Set<string>(MESAJE_AGENT);

async function json(r: Response) {
  if (!r.ok && r.headers.get("content-type")?.includes("application/json") !== true) throw new Error(`HTTP ${r.status}`);
  return r.json();
}

export const transportBrowser: Transport = {
  async citeste(parti) {
    const r = await fetch(`/api/server/agent${parti ? `?parti=${parti.join(",")}` : ""}`, { cache: "no-store" });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return r.json();
  },
  async citesteDupa(revizie) {
    return json(await fetch(`/api/server/agent/decizii?dupa=${revizie}`, { cache: "no-store" }));
  },
  async trimite(cale, metoda, corp) {
    // Fiecare scriere pleacă cu PIN-ul operatorului; la 401 `pin` fereastra îl cere și comanda se repetă.
    const r = await cuPin((pin) =>
      fetch(cale, {
        method: metoda,
        cache: "no-store",
        headers: { [ANTET_PIN]: pin, ...(corp !== undefined && { "Content-Type": "application/json" }) },
        ...(corp !== undefined && { body: JSON.stringify(corp) }),
      }),
    );
    if (r === null) return { ok: false, cod: "anulat", text: TEXTE.anulat } satisfies Eroare;
    try {
      return await r.json();
    } catch {
      return null;
    }
  },
  flux(pe) {
    const oprire = new AbortController();
    const reconectare = creeazaReconectare();
    void (async () => {
      while (!oprire.signal.aborted) {
        let deschisLa: number | null = null;
        const deschis = () => {
          deschisLa = performance.now();
          pe.deschis();
        };
        await citesteFlux(oprire.signal, NUME, (nume, date) => pe.mesaj(nume, date), deschis).catch(() => {});
        if (oprire.signal.aborted) return;
        pe.inchis();
        // Tot mai rar cât serverul nu răspunde; de la capăt după o legătură care a ținut.
        const ms = reconectare.pauza(deschisLa === null ? null : performance.now() - deschisLa);
        await new Promise((gata) => setTimeout(gata, ms));
      }
    })();
    return () => oprire.abort();
  },
};
