"use client";

// Comenzile în zbor, comune pentru tot fluxul și inspector: cardul și inspectorul aceleiași decizii văd aceeași stare,
// deci nu pot trimite amândouă câte o comandă.
import { useSyncExternalStore } from "react";
import { ZBOR_GOL, creeazaZbor } from "@/lib/agent/flux";

const zbor = creeazaZbor();

export function useZbor() {
  const stare = useSyncExternalStore(zbor.abonare, zbor.stare, () => ZBOR_GOL);
  return { stare, ruleaza: zbor.ruleaza };
}
