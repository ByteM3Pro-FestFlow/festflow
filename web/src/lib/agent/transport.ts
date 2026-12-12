// Rețeaua magazinului secțiunii „Agent”, în browser: doar rutele panoului, niciodată API-ul direct (tokenul rămâne pe
// serverul Next.js). Fluxul live este același cu al hărții, citit cu același cititor.
import { citesteFlux } from "../flux-live";
import { MESAJE_AGENT } from "./din-api";
import type { Transport } from "./magazin";

const NUME = new Set<string>(MESAJE_AGENT);
/** Cât așteaptă până redeschide un flux căzut, ca harta live. */
const REDESCHIDE_MS = 1500;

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
    const r = await fetch(cale, {
      method: metoda,
      cache: "no-store",
      ...(corp !== undefined && { headers: { "Content-Type": "application/json" }, body: JSON.stringify(corp) }),
    });
    try {
      return await r.json();
    } catch {
      return null;
    }
  },
  flux(pe) {
    const oprire = new AbortController();
    void (async () => {
      while (!oprire.signal.aborted) {
        await citesteFlux(oprire.signal, NUME, (nume, date) => pe.mesaj(nume, date), pe.deschis).catch(() => {});
        if (oprire.signal.aborted) return;
        pe.inchis();
        await new Promise((gata) => setTimeout(gata, REDESCHIDE_MS));
      }
    })();
    return () => oprire.abort();
  },
};
