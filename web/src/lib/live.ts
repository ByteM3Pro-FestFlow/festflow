"use client";

// Fluxul live al API-ului (contracts/openapi.yaml, `streamLive`), prin ruta /api/server/live.
import { useCallback, useEffect, useReducer, useState } from "react";
import type { components } from "./api/schema";
import { type Punct, ZONE, type ZonaId } from "./harta";

type Schemas = components["schemas"];
export type Estimare = Schemas["Estimate"];
export type Ocupare = Schemas["Occupancy"];
export type Senzor = Schemas["SensorCount"];
export type PunctLive = Schemas["LiveDot"];
export type Marioneta = Schemas["Puppet"] & { statistici?: Schemas["VisitorStats"] };

/** O sosire de arătat pe o zonă. Fără `cati`, au venit între 1 și 9, deci cifra nu se spune. */
export type Sosire = {
  id: number;
  zona: ZonaId;
  cati?: number;
  telefoane: string[];
  laMs: number;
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
  senzori: Senzor[];
  sosiri: Sosire[];
  /** Zonele din care tocmai a plecat cineva, fără ca altcineva să vină. */
  plecari: { id: number; zona: ZonaId }[];
  momente: Moment[];
  /** Când s-a scris ultima oară „a venit cineva” pe fiecare zonă. */
  anonimeLa: Record<ZonaId, number>;
};

const GOALA: StareLive = { legatura: "conectare", ceas: null, puncte: [], ocupare: null, senzori: [], sosiri: [], plecari: [], momente: [], anonimeLa: {} };
const MOMENTE = 6;
/** Cât stă pe hartă „iPhone 1 a intrat”, oricâte mesaje vin între timp. */
export const ANUNT_MS = 4_000;
/** Un salt înapoi mai mare de atât înseamnă altă rulare a serii. */
const SALT_MS = 3_600_000;
/** Cât timp real trece între două „a venit cineva”, în listă și pe aceeași zonă. Altfel ar acoperi restul. */
const PAUZA_LISTA_MS = 4_000;
const PAUZA_ZONA_MS = 8_000;

const NUME = new Map(ZONE.map((z) => [z.id, z.nume]));
export const numeZona = (id?: ZonaId) => (id && NUME.get(id)) ?? "promenadă";

type Mesaj =
  | { nume: "legatura"; stare: StareLive["legatura"]; laMs: number }
  | { nume: "clock"; date: Schemas["Clock"]; laMs: number }
  | { nume: "positions"; date: Schemas["LivePositions"]; laMs: number }
  | { nume: "occupancy"; date: Ocupare }
  | { nume: "sensors"; date: Schemas["SensorCounts"]; laMs: number }
  | { nume: "zone_activity"; date: Schemas["ZoneActivity"]; laMs: number };

let urmatorul = 0;

/** Ce se arată dintr-un mesaj despre zone: cine e numit, cine e numărat și cine rămâne „cineva”. */
function activitate(stare: StareLive, date: Schemas["ZoneActivity"], laMs: number): Pick<StareLive, "sosiri" | "plecari" | "momente" | "anonimeLa"> {
  const ora = Date.parse(date.as_of);
  const numiti = date.puppets.map((p) => ({ ...p, nume: p.label ?? "Telefon demo" }));
  const sosiri: Sosire[] = [];
  const plecari: StareLive["plecari"] = [];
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
    if (!numit && !anonimi) {
      if (z.left.hidden || (z.left.value ?? 0) > 0) plecari.push({ id: urmatorul++, zona: z.zone_id });
      continue;
    }
    sosiri.push({ id: urmatorul++, zona: z.zone_id, cati: cati || undefined, telefoane, text: numit, laMs });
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
  // Un telefon al nostru rămâne anunțat câteva secunde, deși mesajele vin în fiecare secundă.
  const inca = stare.sosiri.filter(
    (s) => s.telefoane.length > 0 && laMs - s.laMs < ANUNT_MS && !sosiri.some((n) => n.zona === s.zona && n.telefoane.length > 0),
  );
  return { sosiri: [...inca, ...sosiri], plecari, momente: [...momente, ...stare.momente].slice(0, MOMENTE), anonimeLa };
}

/** O trecere pe la intrarea personalului este un om adevărat, în fața senzorului real: se anunță de fiecare dată. */
function treceri(stare: StareLive, date: Schemas["SensorCounts"], laMs: number): Moment[] {
  return date.sensors.flatMap((s) => {
    const vechi = stare.senzori.find((x) => x.sensor_id === s.sensor_id);
    if (s.access !== "staff" || !vechi) return [];
    const intrati = (s.total_in ?? 0) - (vechi.total_in ?? 0);
    const iesiti = (s.total_out ?? 0) - (vechi.total_out ?? 0);
    const fel = intrati > 0 ? `${intrati === 1 ? "a intrat cineva" : `au intrat ${intrati}`}` : iesiti > 0 ? `${iesiti === 1 ? "a ieșit cineva" : `au ieșit ${iesiti}`}` : null;
    return fel ? [{ id: urmatorul++, ora: Date.parse(date.as_of), laMs, zona: "", text: `Intrare personal · ${fel}`, numit: true }] : [];
  });
}

/** Ora serii, la un moment al paginii. */
const oraLa = (c: Ceas, laMs: number) => c.acum + (c.merge ? (laMs - c.laMs) * c.viteza : 0);

/** Pune ceasul la ora de pe server. Dacă seara a fost luată de la capăt, momentele rulării vechi dispar. */
function potriveste(stare: StareLive, ceas: Ceas): StareLive {
  const reluata = stare.ceas !== null && ceas.acum < oraLa(stare.ceas, ceas.laMs) - SALT_MS;
  const curat = reluata ? { sosiri: [], plecari: [], momente: [], anonimeLa: {} } : {};
  return { ...stare, ...curat, legatura: "live", ceas };
}

function reduce(stare: StareLive, mesaj: Mesaj): StareLive {
  switch (mesaj.nume) {
    case "legatura":
      // La reconectare serverul trimite din nou starea completă; până atunci rămân ultimele cifre.
      // Ceasul se oprește: fără server nu știm cât a trecut, iar cronometrele ar număra în gol.
      return {
        ...stare,
        legatura: mesaj.stare,
        ceas: stare.ceas && { ...stare.ceas, acum: oraLa(stare.ceas, mesaj.laMs), laMs: mesaj.laMs, merge: false },
      };
    case "clock":
      return potriveste(stare, {
        acum: Date.parse(mesaj.date.now), laMs: mesaj.laMs, viteza: mesaj.date.speed, merge: mesaj.date.running,
      });
    case "positions":
      return {
        ...(stare.ceas ? potriveste(stare, { ...stare.ceas, acum: Date.parse(mesaj.date.as_of), laMs: mesaj.laMs }) : stare),
        puncte: mesaj.date.dots,
      };
    case "occupancy":
      return { ...stare, ocupare: mesaj.date };
    case "sensors":
      return { ...stare, senzori: mesaj.date.sensors, momente: [...treceri(stare, mesaj.date, mesaj.laMs), ...stare.momente].slice(0, MOMENTE) };
    case "zone_activity":
      return { ...stare, ...activitate(stare, mesaj.date, mesaj.laMs) };
  }
}

const CUNOSCUTE = new Set(["clock", "positions", "occupancy", "sensors", "zone_activity"]);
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

/** `activ` fals: fără server, panoul nu mai încearcă fluxul. */
export function useLive(activ = true): StareLive {
  const [stare, trimite] = useReducer(reduce, GOALA);
  useEffect(() => {
    if (!activ) return;
    const oprire = new AbortController();
    (async () => {
      while (!oprire.signal.aborted) {
        await citeste(oprire.signal, trimite).catch(() => {});
        if (oprire.signal.aborted) return;
        trimite({ nume: "legatura", stare: "pierduta", laMs: performance.now() });
        await new Promise((gata) => setTimeout(gata, 1500));
      }
    })();
    return () => oprire.abort();
  }, [activ]);
  return stare;
}

/** Ora serii, în milisecunde, la fiecare sfert de secundă. */
export function useOra(ceas: Ceas | null) {
  const [acum, setAcum] = useState<number | null>(null);
  useEffect(() => {
    if (!ceas) return;
    const bate = () => setAcum(oraLa(ceas, performance.now()));
    bate();
    const id = setInterval(bate, 250);
    return () => clearInterval(id);
  }, [ceas]);
  return acum;
}

export const oraLocala = (ms: number) =>
  new Date(ms).toLocaleTimeString("ro-RO", { hour: "2-digit", minute: "2-digit", timeZone: "Europe/Bucharest" });

export function useMarionete(activ = true) {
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
    if (!activ) return;
    const prima = setTimeout(reia, 0);
    const id = setInterval(reia, 1500);
    return () => {
      clearTimeout(prima);
      clearInterval(id);
    };
  }, [reia, activ]);

  /** Spune dacă mutarea a ajuns la server. */
  const muta = useCallback(async (id: string, [lon, lat]: Punct) => {
    try {
      const raspuns = await fetch(`/api/server/marionete/${id}/muta`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ lat, lon }),
      });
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
