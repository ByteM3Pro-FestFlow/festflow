"use client";

// Angajații trimiși de agent, pentru harta panoului. Se încarcă prin `next/dynamic` din `staff/aplicatie.tsx` doar cu
// secțiunea „Agent” pornită; citește același magazin ca pagina „Agent” (o singură stare, un singur flux).
import { useEffect, useMemo } from "react";
import { CATALOG_HARTA } from "@/lib/agent/catalog-harta";
import { chipuriHarta } from "@/lib/agent/harta";
import { useAgent } from "@/lib/agent/use-agent";
import type { Selectie } from "@/lib/simulator";

export type AgentiiPeHarta = { selectie: Selectie; n: number }[];

/**
 * Nu desenează nimic: dă hărții, prin `onAgent`, angajații trimiși de agent pe locurile ei, de fiecare dată când se
 * schimbă deciziile. Harta rămâne în aplicație, pe același loc, cu secțiunea pornită sau oprită.
 */
export function AgentiiPeHarta({ onAgent }: { onAgent: (agent: AgentiiPeHarta) => void }) {
  const { tablou } = useAgent();
  const agent = useMemo(() => chipuriHarta(tablou.decizii, CATALOG_HARTA), [tablou.decizii]);
  useEffect(() => onAgent(agent), [agent, onAgent]);
  return null;
}
