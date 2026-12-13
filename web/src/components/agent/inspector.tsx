"use client";

import { type ReactNode, useEffect, useEffectEvent, useRef } from "react";
import { FlaskConical } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { esteAngajati, eticheta, etichetaActiune, etichetaSimulat, randuriRezultat, textValoare, tintaFocus } from "@/lib/agent/flux";
import type { CeasSerii, ComenziAgent, Decizie } from "@/lib/agent/tipuri";
import { cn } from "@/lib/utils";
import { ButoaneDecizie, ButonHarta, EtichetaStare, ID_FILTRU, ID_TITLU_INSPECTOR, type LaLoc, idCard, locPeHarta } from "./decizie-piese";

export type PropsInspector = {
  /** Decizia aleasă în flux; `null` când nu e aleasă niciuna. */
  decizie: Decizie | null;
  comenzi: Pick<ComenziAgent, "accepta" | "respinge" | "anuleaza">;
  /** Ceasul serii pus la zi, pentru termenul unei propuneri. */
  ceas: CeasSerii | null;
  onInchide: () => void;
  /** Arată locul deciziei pe harta panoului; fără el, inspectorul nu oferă „Arată pe hartă”. */
  onLoc?: LaLoc;
};

const ID_INCHIDE = "inspector-inchide";

const Sectiune = ({ titlu, children }: { titlu: string; children: ReactNode }) => (
  <section className="flex flex-col gap-1.5">
    <h3 className="text-xs font-semibold text-muted-foreground">{titlu}</h3>
    {children}
  </section>
);

/**
 * Detaliile deciziei alese: ce a hotărât agentul și de ce, toate cifrele, fiecare acțiune și rezultatul după 10 minute.
 * De aici omul acceptă, respinge sau anulează, cu aceleași butoane ca pe card. „Închide” sau Escape îl închide.
 */
export function Inspector({ decizie, ...rest }: PropsInspector) {
  if (!decizie) return null;
  return <Detalii decizie={decizie} {...rest} />;
}

function Detalii({ decizie: d, comenzi, ceas, onInchide, onLoc }: Omit<PropsInspector, "decizie"> & { decizie: Decizie }) {
  const radacina = useRef<HTMLDivElement>(null);

  // La închidere, focusul care era în inspector se întoarce pe cardul deciziei, ca tastatura să nu-și piardă locul;
  // dacă filtrul a scos cardul din listă, pe filtru. Se mută înainte ca inspectorul să dispară, deci nu trece pe <body>.
  const inchide = () => {
    const activ = document.activeElement;
    const inauntru = !activ || activ === document.body || radacina.current?.contains(activ);
    if (inauntru) {
      const id = tintaFocus([idCard(d.id), ID_FILTRU], (x) => document.getElementById(x) !== null);
      if (id) document.getElementById(id)?.focus();
    }
    onInchide();
  };
  const laEscape = useEffectEvent((e: KeyboardEvent) => {
    if (e.key === "Escape" && !e.defaultPrevented) inchide();
  });

  useEffect(() => {
    const tasta = (e: KeyboardEvent) => laEscape(e);
    document.addEventListener("keydown", tasta);
    return () => document.removeEventListener("keydown", tasta);
  }, []);

  // Pe un ecran îngust inspectorul stă sub flux: îl aducem în ecran când se alege o decizie.
  useEffect(() => {
    if (!window.matchMedia("(min-width: 64rem)").matches) radacina.current?.scrollIntoView({ block: "start" });
  }, [d.id]);

  const rezultat = d.rezultat ? randuriRezultat(d.rezultat) : [];
  const loc = locPeHarta(d, onLoc)?.loc;

  return (
    <Card
      ref={radacina}
      size="sm"
      role="region"
      aria-labelledby={ID_TITLU_INSPECTOR}
      className="scroll-mt-36 gap-4 lg:scroll-mt-4"
    >
      <div className="flex items-start justify-between gap-3 px-(--card-spacing)">
        <div className="flex min-w-0 flex-col gap-1">
          <h2 id={ID_TITLU_INSPECTOR} tabIndex={-1} className="rounded-sm font-heading text-lg outline-none focus-visible:ring-2 focus-visible:ring-ring">
            {d.rezumat}
          </h2>
          <p className="text-xs text-muted-foreground">
            <time className="font-mono">{d.laOra}</time> · <EtichetaStare e={eticheta(d, ceas)} />
          </p>
          {loc && (
            <p className="text-xs text-muted-foreground">
              {loc.nume}
              <ButonHarta decizie={d} onLoc={onLoc} />
            </p>
          )}
        </div>
        <Button id={ID_INCHIDE} variant="ghost" size="sm" className="motion-reduce:transition-none motion-reduce:active:scale-100" onClick={inchide}>
          Închide
        </Button>
      </div>

      <div className="flex flex-col gap-4 px-(--card-spacing) text-sm">
        <div className="flex flex-col gap-1.5">
          {etichetaSimulat(d) && (
            <p className="flex items-center gap-1.5 text-xs font-medium">
              <FlaskConical aria-hidden className="size-3.5" />
              {etichetaSimulat(d)}
            </p>
          )}
          <p className="text-muted-foreground">{d.motiv}</p>
          <p className="text-xs text-muted-foreground">Declanșator: {d.declansator}</p>
        </div>

        {d.fel === "intrebare" && d.intrebare && (
          <div className="flex flex-col gap-0.5">
            <p className="font-medium">{d.intrebare}</p>
            <p className="text-xs text-muted-foreground">Răspunsul se dă în chat.</p>
          </div>
        )}

        <ButoaneDecizie decizie={d} comenzi={comenzi} tinta={ID_TITLU_INSPECTOR} alerta />

        {d.dovezi.length > 0 && (
          <Sectiune titlu="Pe ce cifre">
            <table className="w-full text-sm">
              <thead className="sr-only">
                <tr>
                  <th scope="col">Cifra și sursa</th>
                  <th scope="col">Valoare</th>
                  <th scope="col">Ora</th>
                </tr>
              </thead>
              <tbody>
                {d.dovezi.map((x, i) => (
                  <tr key={`${i}-${x.eticheta}`} className="border-t border-foreground/8 align-baseline first:border-t-0">
                    <th scope="row" className="py-1.5 pr-3 text-left font-normal">
                      {x.eticheta}
                      <span className="block text-xs text-muted-foreground">{x.sursa}</span>
                    </th>
                    <td className={cn("py-1.5 pr-3 text-right font-medium whitespace-nowrap tabular-nums", esteAngajati(x.unitate) && "text-angajat")}>
                      {textValoare(x.cifra, x.unitate, x.vizitatori)}
                    </td>
                    <td className="py-1.5 text-right font-mono text-xs whitespace-nowrap text-muted-foreground">{x.laOra}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Sectiune>
        )}

        {d.actiuni.length > 0 && (
          <Sectiune titlu={d.actiuni.length === 1 ? "Acțiunea" : "Acțiunile"}>
            <ul className="flex flex-col gap-2">
              {d.actiuni.map((a) => (
                <li key={a.id} className="flex flex-col gap-0.5">
                  <span>{a.text}</span>
                  <span className="text-xs">
                    <span className="text-muted-foreground">{a.treapta === "automata" ? "Se aplică automat" : "Cere acceptul omului"} · </span>
                    <EtichetaStare e={etichetaActiune(a, ceas)} />
                  </span>
                </li>
              ))}
            </ul>
          </Sectiune>
        )}

        {d.rezultat && rezultat.length > 0 && (
          <Sectiune titlu={`Rezultatul, măsurat la ${d.rezultat.masuratLa}`}>
            <table className="w-full text-sm">
              <thead>
                <tr className="text-xs text-muted-foreground">
                  <th scope="col" className="pb-1 text-left font-normal">
                    <span className="sr-only">Cifra</span>
                  </th>
                  <th scope="col" className="pr-3 pb-1 text-right font-normal">
                    Înainte
                  </th>
                  <th scope="col" className="pb-1 text-right font-normal">
                    După 10 minute
                  </th>
                </tr>
              </thead>
              <tbody>
                {rezultat.map((r, i) => (
                  <tr key={`${i}-${r.eticheta}`} className="border-t border-foreground/8 align-baseline">
                    <th scope="row" className="py-1.5 pr-3 text-left font-normal">
                      {r.eticheta}
                    </th>
                    <td className={cn("py-1.5 pr-3 text-right whitespace-nowrap tabular-nums", r.angajati && "text-angajat")}>{r.inainte}</td>
                    <td className="py-1.5 text-right whitespace-nowrap">
                      <span className={cn("font-medium tabular-nums", r.angajati && "text-angajat")}>{r.dupa}</span>
                      {r.sens && <span className="block text-xs text-muted-foreground">{r.sens}</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Sectiune>
        )}
      </div>
    </Card>
  );
}
