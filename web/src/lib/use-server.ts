"use client";

import { useEffect, useState } from "react";
import { type Instantaneu, type Seara, raspunde } from "./date-server";

const LA_LEGAT = 2000;
const LA_CAUTARE = 10_000;

/** `cauta` până la primul răspuns; `local` când nu există sau nu răspunde niciun server. */
export type Sursa = "cauta" | "server" | "local";

/**
 * Răspunsurile serverului, sau `null` cât timp nu răspunde niciunul.
 * Odată legat, panoul nu se mai întoarce singur la simularea locală: la o cădere rămân ultimele cifre, marcate ca vechi.
 */
export function useServer() {
  const [s, setS] = useState<{ brut: Seara | null; sursa: Sursa; cazut: boolean }>({ brut: null, sursa: "cauta", cazut: false });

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
      if (nou && raspunde(nou)) {
        legat = true;
        setS({ brut: nou, sursa: "server", cazut: false });
      } else if (legat) setS((v) => ({ ...v, cazut: true }));
      else setS((v) => (v.sursa === "local" ? v : { ...v, sursa: "local" }));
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
