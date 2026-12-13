"use client";

// Camera de control a simulatorului, prin /api/server/simulator. Formele sunt cele din simulator/PROTOCOL.md.
import { createContext, use, useCallback, useEffect, useReducer, useRef, useState } from "react";
import { PORTI, type Punct, type ZonaId } from "./harta";

export type Loc = { zone?: ZonaId; gate?: string; at?: [number, number] };
export type Setare = {
  key: string; label: string; group: string; type: "number" | "bool" | "select"; min?: number; max?: number; step?: number;
  unit?: string; live: boolean; value: number | boolean | string; help?: string; options?: { value: string; label: string }[];
};
export type Camp = {
  key: string; label: string; type: "number" | "bool" | "select" | "zone" | "gate" | "place"; required?: boolean; min?: number;
  max?: number; step?: number; default?: number | boolean | string; unit?: string; site_only?: boolean;
  options?: { value: string; label: string }[];
};
export type FelProvocare = { kind: string; label: string; description: string; fields: Camp[] };
export type Salut = {
  run_id: number; scenario: string; scenarios: { id: string; name: string; description: string }[]; settings: Setare[];
  lineup: { performance_id: string; name: string }[]; staff_roles: { id: string; name: string }[]; challenges?: FelProvocare[];
  map: { gates: { id: string; x: number; y: number }[] };
  /** Momentele de urmărit ale scenariului, în secunde simulate; lipsesc la un simulator mai vechi. Se citesc cu `citesteMomente`. */
  moments?: { id: string; title: string; text: string; start_t: number; end_t: number }[];
};
export type ZonaSim = { id: ZonaId; people: number; capacity: number; closed: boolean; pull: number; in_5m: number; out_5m: number };
export type PoartaSim = {
  id: string; open: boolean; queue: number; lanes: number; base_lanes: number; staff: number; in_total: number; out_total: number;
  in_5m: number; wait_s: number;
};
export type OmPersonal = {
  id: number; role: string; label: string; state: "post" | "moving" | "patrol" | "responding" | "working"; pinned: boolean;
  task: string; eta_s: number | null;
};
export type Nevoie = { id: string; label: string; required: number; present: number; en_route: number; shortfall: number; severity: number; detail: string; x: number; y: number };
export type Provocare = {
  id: number; label: string; state: "open" | "responding" | "working" | "resolved" | "failed"; x: number; y: number;
  deadline_t: number | null; progress: number; text: string;
};
export type StareSim = {
  t: number; mode: "auto" | "manual"; run_id?: number;
  clock: { running: boolean; speed: number; local: string; finished: boolean };
  totals: { people: number; inside: number; approaching: number; queued: number; departed: number; staff: number; held: number };
  zones: ZonaSim[]; gates: PoartaSim[]; paths: { id: string; n: number; closed: boolean; density: number }[];
  incidents: { id: number; kind: string; label: string }[]; now_playing: { name: string } | null; next_up: { name: string } | null;
  publisher: { enabled: boolean; online: boolean; queued: number; phones_offline: boolean; last_error: string };
  staffing?: {
    auto: boolean; staff: OmPersonal[]; needs: Nevoie[]; decisions: { seq: number; t: number; text: string }[];
    score: { coverage: number; staff_shortfall: number; max_gate_wait_s: number; challenges_resolved: number; challenges_failed: number };
  };
  challenges?: Provocare[];
};
export type Intrare = { seq: number; t: number; level: "info" | "warn" | "error"; text: string };
export type Comanda = { cmd: string } & Record<string, unknown>;

type Stare = {
  activa: boolean; cerePin: boolean; salut: Salut | null; stare: StareSim | null; setari: Record<string, number | boolean | string>;
  personal: [number, number, number][]; jurnal: Intrare[];
};
const GOALA: Stare = { activa: false, cerePin: false, salut: null, stare: null, setari: {}, personal: [], jurnal: [] };
const JURNAL = 60;

// Mesajele vin din flux, cu forma din PROTOCOL.md.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
function reduce(s: Stare, { nume, date }: { nume: string; date: any }): Stare {
  switch (nume) {
    case "acces":
      return { ...s, cerePin: date.pin };
    case "legatura":
      return date.activa ? { ...s, activa: true } : { ...GOALA, cerePin: s.cerePin };
    case "hello":
      return {
        ...s, salut: date, jurnal: s.salut?.run_id === date.run_id ? s.jurnal : [],
        setari: Object.fromEntries((date as Salut).settings.map((x) => [x.key, x.value])),
      };
    case "status":
      return { ...s, stare: date };
    case "settings":
      return { ...s, setari: { ...s.setari, ...date.values } };
    case "personal":
      return { ...s, personal: date };
    case "log": {
      const vazute = new Set(s.jurnal.map((x) => x.seq));
      return { ...s, jurnal: [...s.jurnal, ...(date as Intrare[]).filter((x) => !vazute.has(x.seq))].slice(-JURNAL) };
    }
    default:
      return s;
  }
}

export function useFluxSimulator() {
  const [stare, trimite] = useReducer(reduce, GOALA);
  const [refuz, setRefuz] = useState<string | null>(null);
  const [pinGresit, setPinGresit] = useState(false);
  const pin = useRef("");

  useEffect(() => {
    pin.current = sessionStorage.getItem("festflow-pin") ?? "";
    // Ruta e a panoului, fără antete proprii, deci `EventSource` ajunge și se reconectează singur.
    const flux = new EventSource("/api/server/simulator");
    const nume = ["acces", "legatura", "hello", "status", "settings", "personal", "log"];
    for (const n of nume) flux.addEventListener(n, (e) => trimite({ nume: n, date: JSON.parse((e as MessageEvent).data) }));
    flux.onerror = () => trimite({ nume: "legatura", date: { activa: false } });
    return () => flux.close();
  }, []);

  /** Trimite o comandă; un refuz se arată în panou. Întoarce rezultatul sau `null`. */
  const comanda = useCallback(async (c: Comanda): Promise<Record<string, unknown> | null> => {
    try {
      const r = await fetch("/api/server/simulator", {
        method: "POST",
        headers: { "Content-Type": "application/json", "x-control-pin": pin.current },
        body: JSON.stringify(c),
      });
      setPinGresit(r.status === 401);
      const raspuns = await r.json();
      setRefuz(raspuns.type === "error" ? raspuns.message : null);
      return raspuns.type === "error" ? null : (raspuns.result ?? {});
    } catch {
      setRefuz("Panoul nu ajunge la server.");
      return null;
    }
  }, []);
  const punePin = useCallback((valoare: string) => {
    pin.current = valoare;
    sessionStorage.setItem("festflow-pin", valoare);
    setPinGresit(false);
  }, []);

  return { ...stare, refuz, inchideRefuz: () => setRefuz(null), comanda, pinGresit, punePin };
}

export type Simulator = ReturnType<typeof useFluxSimulator>;
export const ContextSimulator = createContext<Simulator | null>(null);
export const useSimulator = () => use(ContextSimulator)!;

/**
 * Trecerea între metrii simulatorului și coordonate. La scara complexului este o transformare afină, iar porțile, cu
 * loc știut în ambele, o determină.
 */
export function transformare(porti: Salut["map"]["gates"]) {
  const puncte = porti.flatMap((g) => {
    const p = PORTI.find((x) => x.id === g.id);
    return p ? [{ x: g.x, y: g.y, lon: p.pct[0], lat: p.pct[1] }] : [];
  });
  if (puncte.length < 3) return null;
  const [a, b, c] = puncte;
  const [bx, by, cx, cy] = [b.x - a.x, b.y - a.y, c.x - a.x, c.y - a.y];
  const det = bx * cy - by * cx;
  if (Math.abs(det) < 1) return null;
  const spreGrade = ([x, y]: readonly [number, number]): Punct => {
    const u = ((x - a.x) * cy - (y - a.y) * cx) / det;
    const v = ((y - a.y) * bx - (x - a.x) * by) / det;
    return [a.lon + u * (b.lon - a.lon) + v * (c.lon - a.lon), a.lat + u * (b.lat - a.lat) + v * (c.lat - a.lat)];
  };
  const [bl, bt, cl, ct] = [b.lon - a.lon, b.lat - a.lat, c.lon - a.lon, c.lat - a.lat];
  const invers = bl * ct - bt * cl;
  const spreMetri = ([lon, lat]: Punct): [number, number] => {
    const u = ((lon - a.lon) * ct - (lat - a.lat) * cl) / invers;
    const v = ((lat - a.lat) * bl - (lon - a.lon) * bt) / invers;
    const rotund = (n: number) => Math.round(n * 10) / 10;
    return [rotund(a.x + u * bx + v * cx), rotund(a.y + u * by + v * cy)];
  };
  return { spreGrade, spreMetri };
}
export type Transformare = NonNullable<ReturnType<typeof transformare>>;

/** Ce e ales pe hartă: o zonă, o poartă sau o alee. */
export type Selectie = { fel: "zona" | "poarta" | "alee"; id: string };
/** Cât operatorul alege un loc, următorul clic pe hartă nu selectează, ci răspunde. */
export type Alegere = { ce: string; gata: (loc: Loc, pct: Punct) => void };
