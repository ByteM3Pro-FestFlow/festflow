"use client";

// Fluxul live al API-ului (contracts/openapi.yaml, `streamLive`), prin ruta /api/server/live.
import { useCallback, useEffect, useReducer, useState } from "react";
import type { components } from "./api/schema";
import { type Punct, ZONE, type ZonaId } from "./harta";

type Schemas = components["schemas"];
export type Estimare = Schemas["Estimate"];
export type Ocupare = Schemas["Occupancy"];
export type PunctLive = Schemas["LiveDot"];
export type Marioneta = Schemas["Puppet"] & { statistici?: Schemas["VisitorStats"] };

/** O sosire de arătat pe o zonă. Fără `cati`, au venit între 1 și 9, deci cifra nu se spune. */
export type Sosire = {
  id: number;
  zona: ZonaId;
  cati?: number;
  telefoane: string[];
  /** Fals când zona doar se luminează, fără text. */
  text: boolean;
};
export type Moment = { id: number; ora: number; laMs: number; text: string; zona: ZonaId; numit: boolean };

type Ceas = { acum: number; laMs: number; viteza: number; merge: boolean };
export type StareLive = {
  legatura: "conectare" | "live" | "pierduta";
  ceas: Ceas | null;
  puncte: PunctLive[];
  ocupare: Ocupare | null;
  sosiri: Sosire[];
  momente: Moment[];
  /** Când s-a scris ultima oară „a venit cineva” pe fiecare zonă. */
  anonimeLa: Record<ZonaId, number>;
};

const GOALA: StareLive = { legatura: "conectare", ceas: null, puncte: [], ocupare: null, sosiri: [], momente: [], anonimeLa: {} };
const MOMENTE = 6;
/** Cât timp real trece între două „a venit cineva”, în listă și pe aceeași zonă. Altfel ar acoperi restul. */
const PAUZA_LISTA_MS = 4_000;
const PAUZA_ZONA_MS = 8_000;

const NUME = new Map(ZONE.map((z) => [z.id, z.nume]));
export const numeZona = (id?: ZonaId) => (id && NUME.get(id)) ?? "promenadă";

type Mesaj =
  | { nume: "legatura"; stare: StareLive["legatura"] }
  | { nume: "clock"; date: Schemas["Clock"]; laMs: number }
  | { nume: "positions"; date: Schemas["LivePositions"]; laMs: number }
  | { nume: "occupancy"; date: Ocupare }
  | { nume: "zone_activity"; date: Schemas["ZoneActivity"]; laMs: number };

let urmatorul = 0;

/** Ce se arată dintr-un mesaj despre zone: cine e numit, cine e numărat și cine rămâne „cineva”. */
function activitate(stare: StareLive, date: Schemas["ZoneActivity"], laMs: number): Pick<StareLive, "sosiri" | "momente" | "anonimeLa"> {
  const ora = Date.parse(date.as_of);
  const numiti = date.puppets.map((p) => ({ ...p, nume: p.label ?? "Telefon demo" }));
  const sosiri: Sosire[] = [];
  const anonimeLa = { ...stare.anonimeLa };
  const momente: Moment[] = numiti.map((p) => ({
    id: urmatorul++,
    ora,
    laMs,
    zona: p.to_zone_id ?? p.from_zone_id ?? "",
    text: p.to_zone_id ? `${p.nume} a intrat în ${numeZona(p.to_zone_id)}` : `${p.nume} a ieșit din ${numeZona(p.from_zone_id)}`,
    numit: true,
  }));

  for (const z of date.zones) {
    const telefoane = numiti.filter((p) => p.to_zone_id === z.zone_id).map((p) => p.nume);
    const cati = z.entered.value;
    // Într-o zonă aproape goală, „a venit cineva” ar putea arăta un om anume.
    const aproapeGoala = stare.ocupare?.zones.find((o) => o.zone_id === z.zone_id)?.people.total.hidden ?? true;
    const anonimi = z.entered.hidden && !aproapeGoala;
    const numit = telefoane.length > 0 || (cati ?? 0) > 0;
    if (!numit && !anonimi) continue;
    sosiri.push({ id: urmatorul++, zona: z.zone_id, cati: cati || undefined, telefoane, text: numit });
  }
  // Un singur „a venit cineva” pe mesaj, la zona care a așteptat cel mai mult; celelalte doar se luminează.
  const deCand = (s: Sosire) => anonimeLa[s.zona] ?? -Infinity;
  const [anonima] = sosiri.filter((s) => !s.text).sort((a, b) => deCand(a) - deCand(b));
  if (anonima && laMs - deCand(anonima) >= PAUZA_ZONA_MS) {
    anonima.text = true;
    anonimeLa[anonima.zona] = laMs;
  }

  // În listă intră doar zona cu cele mai multe sosiri: la viteză mare s-ar schimba toate în fiecare secundă.
  const varf = sosiri.filter((s) => s.cati).sort((a, b) => b.cati! - a.cati!)[0] ?? (anonima?.text ? anonima : undefined);
  const ultimul = stare.momente.find((m) => !m.numit);
  if (varf && (varf.cati || !ultimul || laMs - ultimul.laMs >= PAUZA_LISTA_MS))
    momente.push({
      id: urmatorul++,
      ora,
      laMs,
      zona: varf.zona,
      text: `${numeZona(varf.zona)} · ${varf.cati ? `+${varf.cati}` : "a venit cineva"}`,
      numit: false,
    });
  return { sosiri, momente: [...momente, ...stare.momente].slice(0, MOMENTE), anonimeLa };
}

function reduce(stare: StareLive, mesaj: Mesaj): StareLive {
  switch (mesaj.nume) {
    case "legatura":
      // La reconectare serverul trimite din nou starea completă; până atunci rămân ultimele cifre.
      return { ...stare, legatura: mesaj.stare };
    case "clock":
      return {
        ...stare,
        legatura: "live",
        ceas: { acum: Date.parse(mesaj.date.now), laMs: mesaj.laMs, viteza: mesaj.date.speed, merge: mesaj.date.running },
      };
    case "positions":
      return {
        ...stare,
        legatura: "live",
        puncte: mesaj.date.dots,
        ceas: stare.ceas && { ...stare.ceas, acum: Date.parse(mesaj.date.as_of), laMs: mesaj.laMs },
      };
    case "occupancy":
      return { ...stare, ocupare: mesaj.date };
    case "zone_activity":
      return { ...stare, ...activitate(stare, mesaj.date, mesaj.laMs) };
  }
}

const CUNOSCUTE = new Set(["clock", "positions", "occupancy", "zone_activity"]);
/** Pozițiile vin la fiecare secundă, deci o tăcere atât de lungă înseamnă că legătura a căzut. */
const TACERE_MS = 8_000;

async function citeste(semnal: AbortSignal, trimite: (m: Mesaj) => void) {
  const inchide = new AbortController();
  const opreste = () => inchide.abort();
  semnal.addEventListener("abort", opreste);
  let garda = setTimeout(opreste, TACERE_MS);
  try {
    const raspuns = await fetch("/api/server/live", { signal: inchide.signal });
    if (!raspuns.ok || !raspuns.body) throw new Error(`HTTP ${raspuns.status}`);
    const cititor = raspuns.body.pipeThrough(new TextDecoderStream()).getReader();
    let rest = "";
    for (;;) {
      const { done, value } = await cititor.read();
      if (done) return;
      clearTimeout(garda);
      garda = setTimeout(opreste, TACERE_MS);
      const mesaje = (rest + value).split("\n\n");
      rest = mesaje.pop()!;
      for (const text of mesaje) {
        const nume = /^event: (.*)$/m.exec(text)?.[1];
        const date = /^data: (.*)$/m.exec(text)?.[1];
        if (nume && date && CUNOSCUTE.has(nume)) trimite({ nume, date: JSON.parse(date), laMs: performance.now() } as Mesaj);
      }
    }
  } finally {
    clearTimeout(garda);
    semnal.removeEventListener("abort", opreste);
  }
}

export function useLive(): StareLive {
  const [stare, trimite] = useReducer(reduce, GOALA);
  useEffect(() => {
    const oprire = new AbortController();
    (async () => {
      while (!oprire.signal.aborted) {
        await citeste(oprire.signal, trimite).catch(() => {});
        if (oprire.signal.aborted) return;
        trimite({ nume: "legatura", stare: "pierduta" });
        await new Promise((gata) => setTimeout(gata, 1500));
      }
    })();
    return () => oprire.abort();
  }, []);
  return stare;
}

/** Ora serii, în milisecunde, la fiecare sfert de secundă. */
export function useOra(ceas: Ceas | null) {
  const [acum, setAcum] = useState<number | null>(null);
  useEffect(() => {
    if (!ceas) return;
    const bate = () => setAcum(ceas.acum + (ceas.merge ? (performance.now() - ceas.laMs) * ceas.viteza : 0));
    bate();
    const id = setInterval(bate, 250);
    return () => clearInterval(id);
  }, [ceas]);
  return acum;
}

export const oraLocala = (ms: number) =>
  new Date(ms).toLocaleTimeString("ro-RO", { hour: "2-digit", minute: "2-digit", timeZone: "Europe/Bucharest" });

export function useMarionete() {
  const [lista, setLista] = useState<Marioneta[]>([]);
  const reia = useCallback(async () => {
    try {
      const raspuns = await fetch("/api/server/marionete");
      if (raspuns.ok) setLista(await raspuns.json());
    } catch {
      // Rămâne ultima listă; legătura pierdută se vede din flux.
    }
  }, []);
  useEffect(() => {
    const prima = setTimeout(reia, 0);
    const id = setInterval(reia, 1500);
    return () => {
      clearTimeout(prima);
      clearInterval(id);
    };
  }, [reia]);

  /** Spune dacă mutarea a ajuns la server. */
  const muta = useCallback(async (id: string, [lon, lat]: Punct) => {
    try {
      const raspuns = await fetch(`/api/server/marionete/${id}/muta`, { method: "POST", body: JSON.stringify({ lat, lon }) });
      if (!raspuns.ok) return false;
      const mutata: Schemas["Puppet"] = await raspuns.json();
      setLista((l) => l.map((m) => (m.device_id === id ? { ...m, ...mutata } : m)));
      return true;
    } catch {
      return false;
    }
  }, []);
  return { lista, muta };
}
