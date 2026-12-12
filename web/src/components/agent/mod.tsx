"use client";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { MODURI } from "@/lib/agent/text";
import type { ModAgent as Mod, Raspuns, Regula, StareAgent } from "@/lib/agent/tipuri";
import { cn } from "@/lib/utils";

export type PropsMod = {
  mod: Mod;
  stare: StareAgent;
  /** Regulile permanente date agentului, în ordinea în care au fost adăugate. */
  reguli: Regula[];
  onMod: (mod: Mod) => Promise<Raspuns>;
  onStergeRegula: (id: string) => Promise<Raspuns>;
};

const textStare = (s: StareAgent) =>
  s.fel === "activ" ? "Agentul lucrează" : s.fel === "oprit" ? "Agentul este oprit" : `În pauză din ${s.din}: ${s.text}`;

/** Bara de sus: modul agentului, starea lui și regulile permanente. */
export function ModAgent({ mod, stare, reguli, onMod, onStergeRegula }: PropsMod) {
  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle>Modul agentului</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <div role="group" aria-label="Modul agentului" className="inline-flex rounded-md bg-foreground/8 p-0.5">
            {MODURI.map((m) => (
              <button
                key={m.id}
                type="button"
                aria-pressed={m.id === mod}
                onClick={() => onMod(m.id)}
                className={cn(
                  "flex h-7 items-center rounded-sm px-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring",
                  m.id === mod ? "bg-foreground/15 font-medium" : "text-muted-foreground hover:text-foreground",
                )}
              >
                {m.nume}
              </button>
            ))}
          </div>
          <p role="status" className="text-sm text-muted-foreground">
            {textStare(stare)}
          </p>
        </div>
        {reguli.length > 0 && (
          <ul aria-label="Reguli permanente" className="flex flex-col gap-1">
            {reguli.map((r) => (
              <li key={r.id} className="flex items-baseline gap-3 text-sm">
                <span className="font-mono text-xs text-muted-foreground">{r.adaugataLa}</span>
                <span className="min-w-0 flex-1">{r.text}</span>
                <button
                  type="button"
                  onClick={() => onStergeRegula(r.id)}
                  className="shrink-0 rounded-sm text-sm text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring"
                >
                  Șterge<span className="sr-only"> regula: {r.text}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
