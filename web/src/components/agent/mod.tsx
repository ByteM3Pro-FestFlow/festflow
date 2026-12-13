"use client";

import { type ReactNode, useRef, useState } from "react";
import { CirclePause } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { CONFIRMARE_AUTONOM, type EvComutator, comutator, linieMod, modAfisat, pas, textStare } from "@/lib/agent/mod";
import { MODURI } from "@/lib/agent/text";
import type { ModAgent as Mod, Raspuns, StareAgent } from "@/lib/agent/tipuri";
import { cn } from "@/lib/utils";

export type PropsMod = {
  mod: Mod;
  stare: StareAgent;
  onMod: (mod: Mod) => Promise<Raspuns>;
  /** Modul cerut cât serverul nu a răspuns, din magazin: ține și după ce omul pleacă din secțiune și revine. */
  inZbor: Mod | null;
  /** Ce stă în rând imediat după comutator (butonul „Întreabă agentul”). */
  langaComutator?: ReactNode;
};

const FARA_RASPUNS = "Modul nu s-a schimbat: serverul nu a răspuns.";

/**
 * Bara modului: comutatorul Oprit / Supravegheat / Autonom, starea agentului și ce înseamnă modul ales.
 * Mai puțină autonomie merge dintr-un clic; trecerea pe Autonom se confirmă aici, în card.
 */
export function ModAgent({ mod, stare, onMod, inZbor: inZborMagazin, langaComutator }: PropsMod) {
  const [s, setS] = useState(() => comutator(mod));
  // Modul din date (alt tab, serverul) ține comutatorul la zi.
  const [vazut, setVazut] = useState(mod);
  if (vazut !== mod) {
    setVazut(mod);
    setS(pas(s, { fel: "din_date", mod }));
  }
  const zbor = useRef(false);
  const butoane = useRef<Partial<Record<Mod, HTMLButtonElement | null>>>({});

  const indisponibil = stare.fel === "indisponibil" || stare.fel === "necitit";
  // Cererea pornită de pe altă instanță a barei (omul a plecat și a revenit) se vede ca și cum ar fi a ei.
  const cuMagazin = s.inZbor === null && inZborMagazin !== null ? { ...s, inZbor: inZborMagazin } : s;
  const afisat = modAfisat(cuMagazin);
  const blocat = indisponibil || cuMagazin.inZbor !== null;

  function trimite(ev: EvComutator) {
    // Al doilea clic cât serverul nu a răspuns nu face nimic.
    if (zbor.current || inZborMagazin !== null) return;
    const nou = pas(s, ev, { indisponibil });
    if (nou === s) return;
    setS(nou);
    const tinta = nou.inZbor;
    if (tinta === null) return;
    zbor.current = true;
    onMod(tinta)
      .then(
        (r): EvComutator => (r.ok ? { fel: "reusit" } : r.anulat ? { fel: "anulat" } : { fel: "esuat", mesaj: r.mesaj }),
        (): EvComutator => ({ fel: "esuat", mesaj: FARA_RASPUNS }),
      )
      .then((raspuns) => {
        zbor.current = false;
        setS((x) => pas(x, raspuns));
        // Omul a renunțat la PIN: focusul revine pe modul cerut, de unde a pornit comanda.
        if (raspuns.fel === "anulat") requestAnimationFrame(() => butoane.current[tinta]?.focus());
      });
  }

  /** Închide întrebarea și duce focusul înapoi pe „Autonom”, de unde a pornit. */
  function inchide(ev: EvComutator) {
    trimite(ev);
    butoane.current.autonom?.focus();
  }

  return (
    // Un singur rând subțire; nota de pauză, confirmarea și eroarea îl lungesc în jos doar cât apar.
    <Card size="sm" className="py-2.5">
      {/* Escape închide doar întrebarea despre Autonom și nu mai ajunge la inspector; fără întrebare, bara nu îl consumă. */}
      <CardContent
        className="flex flex-col gap-2.5"
        onKeyDown={(e) => {
          if (e.key !== "Escape" || s.deConfirmat === null) return;
          e.preventDefault();
          e.stopPropagation();
          inchide({ fel: "renunta" });
        }}
      >
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <div
            role="group"
            aria-label="Modul agentului"
            aria-busy={cuMagazin.inZbor !== null}
            className="inline-flex shrink-0 items-center rounded-full border border-foreground/8 bg-background p-0.5"
          >
            {MODURI.map((m) => {
              const ales = m.id === afisat;
              return (
                <button
                  key={m.id}
                  ref={(b) => {
                    butoane.current[m.id] = b;
                  }}
                  type="button"
                  aria-pressed={ales}
                  aria-disabled={blocat || undefined}
                  onClick={() => trimite({ fel: "cere", mod: m.id })}
                  className={cn(
                    "min-h-10 rounded-full px-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring sm:min-h-7",
                    ales ? "bg-primary font-medium text-primary-foreground" : "text-muted-foreground",
                    blocat ? "cursor-not-allowed" : !ales && "hover:text-foreground",
                    indisponibil && "opacity-50",
                  )}
                >
                  {m.nume}
                </button>
              );
            })}
          </div>
          {langaComutator}
          {stare.fel !== "pauza" && (
            <p role="status" className="text-sm font-medium">
              {textStare(stare)}
            </p>
          )}
          {/* Pe un ecran lat stă pe același rând; când nu încape, trece dedesubt. */}
          <p className="min-w-0 flex-1 basis-80 text-sm text-muted-foreground">{linieMod(cuMagazin)}</p>
        </div>

        {stare.fel === "pauza" && (
          <div role="status" className="flex items-start gap-2 rounded-md border border-border px-3 py-2 text-sm">
            <CirclePause aria-hidden className="mt-0.5 size-4 shrink-0" />
            <p className="font-medium">{textStare(stare)}</p>
          </div>
        )}

        {s.deConfirmat === "autonom" && (
          <div
            role="group"
            aria-label="Confirmă modul Autonom"
            className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-foreground/8 pt-2.5"
          >
            <p className="min-w-0 flex-1 basis-64 text-sm">{CONFIRMARE_AUTONOM}</p>
            <div className="flex gap-2">
              <Button variant="secondary" className="motion-reduce:transition-none" onClick={() => inchide({ fel: "renunta" })}>
                Renunță
              </Button>
              <Button className="motion-reduce:transition-none" onClick={() => inchide({ fel: "confirma" })}>
                Treci pe Autonom
              </Button>
            </div>
          </div>
        )}

        {s.eroare && (
          <p role="alert" className="text-sm text-destructive">
            {s.eroare}
          </p>
        )}
      </CardContent>
    </Card>
  );
}
