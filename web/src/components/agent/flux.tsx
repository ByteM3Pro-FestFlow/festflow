"use client";

import { type ReactNode, useLayoutEffect, useRef, useState } from "react";
import { type Filtru, filtreaza, numarAsteapta } from "@/lib/agent/flux";
import { MAX_DECIZII } from "@/lib/agent/stare";
import { textFaraDate, textNecitite, textTaiate } from "@/lib/agent/text";
import type { CeasSerii, ComenziAgent, Decizie } from "@/lib/agent/tipuri";
import { cn } from "@/lib/utils";
import { ID_FILTRU, type LaLoc } from "./decizie-piese";
import { CardDecizie } from "./flux-card";

export type PropsFlux = {
  /** Cele mai noi întâi. */
  decizii: Decizie[];
  /** Id-ul deciziei arătate în inspector. */
  aleasa: string | null;
  onAlege: (id: string | null) => void;
  /** Comenzile pe care fluxul le poate oferi direct pe rând. */
  comenzi: Pick<ComenziAgent, "accepta" | "respinge" | "anuleaza">;
  /** Ceasul serii pus la zi, pentru termenele propunerilor. */
  ceas: CeasSerii | null;
  /** De ce serverul nu a dat lista deciziilor; cele știute rămân pe ecran, cu acest rând deasupra. */
  faraDate?: string;
  /** Pagina a tăiat lista la cele mai noi decizii. */
  taiate: boolean;
  /** Câte decizii trimise de server nu au putut fi citite. */
  necitite: number;
  /** Arată locul unei decizii pe harta panoului. */
  onLoc?: LaLoc;
};

/** Fluxul deciziilor agentului, cele mai noi întâi: un card pe decizie, iar un clic pe card o deschide în inspector. */
export function FluxDecizii({ decizii, aleasa, onAlege, comenzi, ceas, faraDate, taiate, necitite, onLoc }: PropsFlux) {
  const [filtru, setFiltru] = useState<Filtru>("toate");
  const optiuni: { id: Filtru; nume: string }[] = [
    { id: "toate", nume: "Toate" },
    { id: "asteapta", nume: `Așteaptă acceptul (${numarAsteapta(decizii)})` },
  ];
  const vizibile = filtreaza(decizii, filtru);

  return (
    <section aria-labelledby="flux-titlu" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <h2 id="flux-titlu" className="font-heading text-lg">
          Decizii
        </h2>
        <div role="group" aria-label="Arată deciziile" className="inline-flex rounded-md bg-foreground/8 p-0.5">
            {optiuni.map((o) => (
              <button
                key={o.id}
                id={o.id === filtru ? ID_FILTRU : undefined}
                type="button"
                aria-pressed={o.id === filtru}
                onClick={() => setFiltru(o.id)}
                className={cn(
                  "flex h-7 items-center rounded-sm px-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring",
                  o.id === filtru ? "bg-foreground/15 font-medium" : "text-muted-foreground hover:text-foreground",
                )}
              >
                {o.nume}
              </button>
            ))}
        </div>
      </div>

      {faraDate !== undefined && (
        <p role="status" className="text-sm text-muted-foreground">
          {textFaraDate("Decizii", faraDate)}
        </p>
      )}
      {decizii.length === 0 ? (
        faraDate === undefined &&
        necitite === 0 && <p className="text-sm text-muted-foreground">Agentul nu a luat încă nicio decizie în seara aceasta.</p>
      ) : vizibile.length === 0 ? (
        <p className="text-sm text-muted-foreground">Nicio decizie nu așteaptă acceptul.</p>
      ) : (
        <ul className="flex flex-col gap-2">
          {vizibile.map((d) => (
            <RandFlux key={d.id}>
              <CardDecizie decizie={d} ales={d.id === aleasa} onAlege={onAlege} comenzi={comenzi} ceas={ceas} onLoc={onLoc} />
            </RandFlux>
          ))}
        </ul>
      )}
      {necitite > 0 && <p className="text-sm text-muted-foreground">{textNecitite(necitite)}</p>}
      {taiate && <p className="text-sm text-muted-foreground">{textTaiate(MAX_DECIZII)}</p>}
    </section>
  );
}

/**
 * Un rând al fluxului. Cardul poate pleca din listă oricând: filtrul „Așteaptă acceptul” după un accept, limita de 200,
 * golirea serii, un mesaj live. Dacă focusul e în el, trece pe filtrul ales chiar înainte ca rândul să fie scos din
 * pagină (curățarea efectului de layout rulează cât rândul mai e acolo), deci nu ajunge niciodată pe <body>.
 */
function RandFlux({ children }: { children: ReactNode }) {
  const rand = useRef<HTMLLIElement>(null);
  useLayoutEffect(() => {
    const el = rand.current;
    return () => {
      const activ = document.activeElement;
      if (el && activ && el.contains(activ)) document.getElementById(ID_FILTRU)?.focus();
    };
  }, []);
  return <li ref={rand}>{children}</li>;
}
