"use client";

import { useEffect, useRef, useState } from "react";
import { FlaskConical } from "lucide-react";
import { useAgent } from "@/lib/agent/use-agent";
import { FluxDecizii } from "./flux";
import { Inspector } from "./inspector";
import { ModAgent } from "./mod";
import { CarduriPorti } from "./porti";
import { ReguliPermanente } from "./reguli";
import { BandaScor } from "./scor";

/**
 * Secțiunea „Agent”: de aici omul supraveghează agentul de operațiuni.
 *
 * Pe un ecran lat (lg): bara modului, scorul, porțile, apoi fluxul deciziilor cu o coloană în dreapta, care arată
 * inspectorul deciziei alese sau, fără nicio decizie aleasă, regulile permanente. De la xl, bara modului stă deasupra
 * fluxului și scorul deasupra coloanei din dreapta, pe același rând; mai jos de xl, scorul trece sub bara modului.
 * Bara modului rămâne lipită sub bara de instrumente, deci modul se vede la orice derulare; coloana din dreapta se
 * lipește sub ea (sub xl, când bara ține toată lățimea) sau alături (de la xl, când bara ține doar coloana fluxului).
 *
 * Pe un ecran îngust, o coloană: modul, porțile, fluxul, coloana din dreapta, scorul. Ordinea din pagină este cea
 * îngustă, ca tastatura să treacă prin carduri în ordinea în care se citesc.
 */
export function PaginaAgent() {
  const { tablou, comenzi } = useAgent();
  const [decizieAleasa, setDecizieAleasa] = useState<string | null>(null);
  const decizie = tablou.decizii.find((d) => d.id === decizieAleasa) ?? null;

  // Înălțimea barei modului (crește cu pauza, confirmarea sau o eroare): sub xl, coloana din dreapta se lipește sub ea.
  const pagina = useRef<HTMLDivElement>(null);
  const bara = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const p = pagina.current;
    const b = bara.current;
    if (!p || !b) return;
    const masoara = () => p.style.setProperty("--bara-mod", `${b.getBoundingClientRect().height}px`);
    masoara();
    const o = new ResizeObserver(masoara);
    o.observe(b);
    return () => o.disconnect();
  }, []);

  return (
    <div
      ref={pagina}
      className="flex flex-col gap-4 [--bara-sus:calc(3.25rem+1px)] lg:grid lg:grid-cols-[minmax(0,1fr)_24rem] lg:items-start"
    >
      {tablou.simulat && (
        <p className="flex items-center gap-1.5 text-xs font-medium lg:col-span-2 lg:row-start-1">
          <FlaskConical aria-hidden className="size-3.5" />
          Date simulate
          <span className="font-normal text-muted-foreground">· decizii de probă, seara la {tablou.oraSerii}</span>
        </p>
      )}
      {/* Lipită sub bara de instrumente; fundalul și cei 0,75rem de sus și de jos acoperă ce trece pe dedesubt. */}
      <div
        ref={bara}
        className="min-w-0 lg:sticky lg:top-(--bara-sus) lg:z-20 lg:col-span-2 lg:row-start-2 lg:-my-3 lg:bg-background lg:py-3 xl:col-span-1"
      >
        <ModAgent mod={tablou.mod} stare={tablou.stare} onMod={comenzi.schimbaModul} />
      </div>
      <div className="min-w-0 lg:col-span-2 lg:row-start-4 xl:row-start-3">
        <CarduriPorti porti={tablou.porti} oraSerii={tablou.oraSerii} />
      </div>
      <div className="min-w-0 lg:col-start-1 lg:row-start-5 xl:row-start-4">
        <FluxDecizii decizii={tablou.decizii} aleasa={decizieAleasa} onAlege={setDecizieAleasa} comenzi={comenzi} oraSerii={tablou.oraSerii} />
      </div>
      <div
        className={
          "min-w-0 lg:sticky lg:top-[calc(var(--bara-sus)+var(--bara-mod,5rem))] lg:col-start-2 lg:row-start-5 lg:-m-px lg:max-h-[calc(100svh-var(--bara-sus)-var(--bara-mod,5rem)-1rem)] lg:overflow-y-auto lg:p-px " +
          "xl:top-[calc(var(--bara-sus)+0.75rem)] xl:row-start-4 xl:max-h-[calc(100svh-var(--bara-sus)-1.75rem)]"
        }
      >
        {decizie ? (
          <Inspector decizie={decizie} comenzi={comenzi} oraSerii={tablou.oraSerii} onInchide={() => setDecizieAleasa(null)} />
        ) : (
          <ReguliPermanente reguli={tablou.reguli} onSterge={comenzi.stergeRegula} />
        )}
      </div>
      <div className="min-w-0 lg:col-span-2 lg:row-start-3 xl:col-span-1 xl:col-start-2 xl:row-start-2">
        <BandaScor scor={tablou.scor} />
      </div>
    </div>
  );
}
