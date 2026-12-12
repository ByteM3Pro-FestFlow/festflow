"use client";

import { useEffect, useState } from "react";
import type { components } from "./api/schema";
import { type DateServer, type Instantaneu, areSeara, dinServer } from "./date-server";
import type { PunctHarta } from "./simulare";

const LA_LEGAT = 2000;
const LA_CAUTARE = 10_000;

/**
 * Cifrele de pe server, sau `null` cât timp serverul nu are o seară pornită.
 * Odată legat, panoul nu se mai întoarce singur la simulare: la o cădere rămân ultimele cifre, marcate ca vechi.
 */
export function useServer() {
  const [s, setS] = useState<{ date: DateServer | null; cazut: boolean }>({ date: null, cazut: false });

  useEffect(() => {
    let inchis = false;
    let ceas: ReturnType<typeof setTimeout>;
    let legat = false;
    const citeste = async () => {
      let nou: Instantaneu | null = null;
      try {
        const r = await fetch("/api/server", { signal: AbortSignal.timeout(8000) });
        if (r.ok) nou = await r.json();
      } catch {
        // Tratat mai jos, ca o cădere.
      }
      if (inchis) return;
      if (nou && areSeara(nou)) {
        legat = true;
        setS({ date: dinServer(nou), cazut: false });
      } else if (legat) setS((v) => ({ ...v, cazut: true }));
      ceas = setTimeout(citeste, legat ? LA_LEGAT : LA_CAUTARE);
    };
    citeste();
    return () => {
      inchis = true;
      clearTimeout(ceas);
    };
  }, []);

  return s;
}

type Puncte = components["schemas"]["LivePositions"]["dots"];

/** Punctele de pe hartă, din fluxul live. Între două mesaje alunecă, după `dot_id`. */
export function usePuncteLive(activ: boolean): (() => PunctHarta[]) | null {
  const [puncte, setPuncte] = useState<(() => PunctHarta[]) | null>(null);

  useEffect(() => {
    if (!activ) return;
    const oprire = new AbortController();
    let ceas: ReturnType<typeof setTimeout>;
    let dinainte = new Map<string, [number, number]>();
    let acum: Puncte = [];
    let sosit = 0;

    const pozitii = () => {
      const k = Math.min(1, (performance.now() - sosit) / 1000);
      return acum.map((d) => {
        const [lon, lat] = dinainte.get(d.dot_id) ?? [d.lon, d.lat];
        return { id: d.dot_id, pct: [lon + (d.lon - lon) * k, lat + (d.lat - lat) * k] as [number, number], bilet: d.audience === "ticket" };
      });
    };
    const primeste = (bloc: string) => {
      const linii = bloc.split(/\r?\n/);
      if (!linii.some((l) => l.trim() === "event: positions")) return;
      const date = linii.find((l) => l.startsWith("data:"));
      if (!date) return;
      dinainte = new Map(pozitii().map((p) => [p.id, p.pct]));
      acum = (JSON.parse(date.slice(5)) as components["schemas"]["LivePositions"]).dots;
      sosit = performance.now();
    };
    const asculta = async () => {
      try {
        const r = await fetch("/api/server/live", { signal: oprire.signal });
        if (r.ok && r.body) {
          setPuncte(() => pozitii);
          const cititor = r.body.pipeThrough(new TextDecoderStream()).getReader();
          let rest = "";
          for (let pas = await cititor.read(); !pas.done; pas = await cititor.read()) {
            const blocuri = (rest + pas.value).split(/\r?\n\r?\n/);
            rest = blocuri.pop() ?? "";
            blocuri.forEach(primeste);
          }
        }
      } catch {
        // Flux căzut sau inexistent: se încearcă din nou.
      }
      if (!oprire.signal.aborted) ceas = setTimeout(asculta, LA_CAUTARE);
    };
    asculta();
    return () => {
      oprire.abort();
      clearTimeout(ceas);
    };
  }, [activ]);

  return puncte;
}
