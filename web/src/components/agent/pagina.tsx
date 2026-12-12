"use client";

import { useState } from "react";
import { FlaskConical } from "lucide-react";
import { useAgent } from "@/lib/agent/use-agent";
import { FluxDecizii } from "./flux";
import { Inspector } from "./inspector";
import { ModAgent } from "./mod";
import { CarduriPorti } from "./porti";
import { BandaScor } from "./scor";

/**
 * Secțiunea „Agent”: de aici omul supraveghează agentul de operațiuni. Pe un ecran lat: modul, scorul, porțile,
 * apoi fluxul deciziilor cu inspectorul în dreapta. Pe unul îngust, o coloană: modul, porțile, fluxul, inspectorul,
 * scorul. Ordinea din pagină este cea îngustă, ca tastatura să treacă prin carduri în ordinea în care se citesc.
 */
export function PaginaAgent() {
  const { tablou, comenzi } = useAgent();
  const [decizieAleasa, setDecizieAleasa] = useState<string | null>(null);
  const decizie = tablou.decizii.find((d) => d.id === decizieAleasa) ?? null;

  return (
    <div className="flex flex-col gap-4 lg:grid lg:grid-cols-[minmax(0,1fr)_24rem] lg:items-start">
      {tablou.simulat && (
        <p className="flex items-center gap-1.5 text-xs font-medium lg:col-span-2 lg:row-start-1">
          <FlaskConical aria-hidden className="size-3.5" />
          Date simulate
          <span className="font-normal text-muted-foreground">· decizii de probă, seara la {tablou.oraSerii}</span>
        </p>
      )}
      <div className="min-w-0 lg:col-span-2 lg:row-start-2">
        <ModAgent mod={tablou.mod} stare={tablou.stare} reguli={tablou.reguli} onMod={comenzi.schimbaModul} onStergeRegula={comenzi.stergeRegula} />
      </div>
      <div className="min-w-0 lg:col-span-2 lg:row-start-4">
        <CarduriPorti porti={tablou.porti} oraSerii={tablou.oraSerii} />
      </div>
      <div className="min-w-0 lg:col-start-1 lg:row-start-5">
        <FluxDecizii decizii={tablou.decizii} aleasa={decizieAleasa} onAlege={setDecizieAleasa} comenzi={comenzi} oraSerii={tablou.oraSerii} />
      </div>
      <div className="min-w-0 lg:sticky lg:top-17 lg:col-start-2 lg:row-start-5">
        <Inspector decizie={decizie} comenzi={comenzi} oraSerii={tablou.oraSerii} onInchide={() => setDecizieAleasa(null)} />
      </div>
      <div className="min-w-0 lg:col-span-2 lg:row-start-3">
        <BandaScor scor={tablou.scor} />
      </div>
    </div>
  );
}
