"use client";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { STARI, stareaDeciziei } from "@/lib/agent/text";
import type { ComenziAgent, Decizie } from "@/lib/agent/tipuri";
import { cn } from "@/lib/utils";

export type PropsFlux = {
  /** Cele mai noi întâi. */
  decizii: Decizie[];
  /** Id-ul deciziei arătate în inspector. */
  aleasa: string | null;
  onAlege: (id: string | null) => void;
  /** Comenzile pe care fluxul le poate oferi direct pe rând. */
  comenzi: Pick<ComenziAgent, "accepta" | "respinge" | "anuleaza">;
  oraSerii: string;
};

/** Fluxul deciziilor agentului: ora, ce a hotărât și starea; un clic pe rând o deschide în inspector. */
export function FluxDecizii({ decizii, aleasa, onAlege }: PropsFlux) {
  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle>Decizii</CardTitle>
      </CardHeader>
      <CardContent>
        {decizii.length === 0 ? (
          <p className="text-sm text-muted-foreground">Agentul nu a luat încă nicio decizie în seara asta.</p>
        ) : (
          <ul className="-mx-1.5 flex flex-col gap-0.5">
            {decizii.map((d) => {
              const stare = stareaDeciziei(d);
              const ales = d.id === aleasa;
              return (
                <li key={d.id}>
                  <button
                    type="button"
                    aria-pressed={ales}
                    onClick={() => onAlege(ales ? null : d.id)}
                    className={cn(
                      "grid w-full grid-cols-[3rem_minmax(0,1fr)] items-baseline gap-x-3 gap-y-0.5 rounded-md px-1.5 py-2 text-left text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring sm:grid-cols-[3rem_minmax(0,1fr)_auto]",
                      ales ? "bg-foreground/10" : "hover:bg-foreground/5",
                    )}
                  >
                    <time className="font-mono text-xs text-muted-foreground">{d.laOra}</time>
                    <span className={cn(ales && "font-medium")}>{d.rezumat}</span>
                    {stare && (
                      <span className={cn("col-start-2 text-xs sm:col-start-3", stare === "propusa" ? "font-medium text-primary" : "text-muted-foreground")}>
                        {STARI[stare]}
                      </span>
                    )}
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
