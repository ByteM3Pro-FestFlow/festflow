"use client";

import type { ReactNode } from "react";
import { chipuri, eticheta, etichetaActiune, locDecizie, randuriRezultat, titluRezultat } from "@/lib/agent/flux";
import type { CeasSerii, ComenziAgent, Decizie } from "@/lib/agent/tipuri";
import { cn } from "@/lib/utils";
import { ButoaneDecizie, ButonHarta, EtichetaStare, ID_FILTRU, ID_TITLU_INSPECTOR, type LaLoc, idCard } from "./decizie-piese";

type PropsCard = {
  decizie: Decizie;
  ales: boolean;
  onAlege: (id: string | null) => void;
  comenzi: Pick<ComenziAgent, "accepta" | "respinge" | "anuleaza">;
  /** Ceasul serii pus la zi, pentru termenul unei propuneri. */
  ceas: CeasSerii | null;
  /** Arată locul deciziei pe harta panoului; fără el, cardul nu oferă „Arată pe hartă”. */
  onLoc?: LaLoc;
};

/**
 * Cadrul comun: tot cardul se alege printr-un singur buton (titlul), întins peste card; butoanele deciziei stau
 * deasupra lui, deci un clic pe ele nu schimbă alegerea. Cardul ales are fundalul rândului ales din bara laterală.
 */
function Cadru({
  decizie,
  ales,
  onAlege,
  antet,
  titlu,
  clasaTitlu,
  linistit,
  children,
}: Omit<PropsCard, "comenzi" | "ceas" | "onLoc"> & { antet: ReactNode; titlu: string; clasaTitlu: string; linistit?: boolean; children?: ReactNode }) {
  const id = idCard(decizie.id);
  return (
    <article
      aria-labelledby={id}
      className={cn(
        "relative isolate flex flex-col rounded-xl ring-1",
        linistit ? "gap-1 px-4 py-3" : "gap-2.5 p-4",
        linistit && !ales ? "ring-foreground/8" : "bg-card",
        ales ? "ring-foreground/20" : "ring-foreground/8 hover:ring-foreground/15",
      )}
    >
      {ales && <span aria-hidden className="absolute inset-0 -z-10 rounded-xl bg-foreground/10" />}
      <p className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5 text-xs">{antet}</p>
      <h3 className={clasaTitlu}>
        <button
          id={id}
          type="button"
          aria-pressed={ales}
          onClick={() => onAlege(ales ? null : decizie.id)}
          className="text-left outline-none after:absolute after:inset-0 after:rounded-xl after:content-[''] focus-visible:after:ring-2 focus-visible:after:ring-ring"
        >
          {titlu}
        </button>
      </h3>
      {children}
    </article>
  );
}

const Ora = ({ d, apoi }: { d: Decizie; apoi?: string | null }) => (
  <span className="text-muted-foreground">
    <time className="font-mono">{d.laOra}</time>
    {apoi && ` · ${apoi}`}
  </span>
);

/** O decizie cu acțiuni: ora și locul, ce a hotărât, de ce, primele trei cifre, butoanele și rezultatul. */
function CardActiune({ decizie: d, ales, onAlege, comenzi, ceas, onLoc }: PropsCard) {
  const rezultat = d.rezultat ? randuriRezultat(d.rezultat).slice(0, 2) : [];
  const dovezi = chipuri(d);
  return (
    <Cadru
      decizie={d}
      ales={ales}
      onAlege={onAlege}
      titlu={d.rezumat}
      clasaTitlu="text-base font-semibold"
      antet={
        <>
          <span>
            <Ora d={d} apoi={locDecizie(d)} />
            {/* Deasupra butonului întins peste card, ca un clic să nu aleagă cardul. */}
            <ButonHarta decizie={d} onLoc={onLoc} className="relative z-10" />
          </span>
          <EtichetaStare e={eticheta(d, ceas)} className="sm:text-right" />
        </>
      }
    >
      <p className="-mt-1 text-sm text-muted-foreground">{d.motiv}</p>

      {dovezi.length > 0 && (
        <ul aria-label="Cifrele pe care s-a sprijinit" className="flex flex-wrap gap-1.5">
          {dovezi.map((c, i) => (
            <li key={`${i}-${c.eticheta}`} className="max-w-full rounded-md bg-foreground/5 px-2 py-1 text-xs">
              <span className="text-muted-foreground">{c.eticheta}</span>{" "}
              <span className={cn("font-medium whitespace-nowrap tabular-nums", c.angajati && "text-angajat")}>{c.valoare}</span>{" "}
              <span className="font-mono whitespace-nowrap text-muted-foreground">· {c.laOra}</span>
            </li>
          ))}
        </ul>
      )}

      {d.actiuni.length >= 2 && (
        <ul aria-label="Acțiuni" className="flex flex-col gap-1 text-sm">
          {d.actiuni.map((a) => (
            <li key={a.id} className="flex flex-wrap items-baseline justify-between gap-x-4">
              <span className="min-w-0">{a.text}</span>
              <EtichetaStare e={etichetaActiune(a, ceas)} className="text-xs sm:text-right" />
            </li>
          ))}
        </ul>
      )}

      <ButoaneDecizie
        decizie={d}
        comenzi={comenzi}
        revino={[idCard(d.id), ID_TITLU_INSPECTOR, ID_FILTRU]}
        alerta={!ales}
        className="relative z-10 self-start"
      />

      {d.rezultat && rezultat.length > 0 && (
        <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-2 text-sm text-muted-foreground">
          <dt className={cn(rezultat.length > 1 && "row-span-2")}>{titluRezultat(d.rezultat)}:</dt>
          {rezultat.map((r, i) => (
            <dd key={`${i}-${r.eticheta}`} className="col-start-2">
              {r.eticheta}{" "}
              <span className={cn("tabular-nums text-foreground", r.angajati && "text-angajat")}>
                {r.inainte} → {r.dupa}
              </span>
              {r.sens && `, ${r.sens}`}
            </dd>
          ))}
        </dl>
      )}
    </Cadru>
  );
}

/** Rândul liniștit al unei decizii fără acțiune sau al unei întrebări: fără butoane și fără cifre. */
function RandLinistit({ decizie: d, ales, onAlege }: Omit<PropsCard, "comenzi" | "ceas" | "onLoc">) {
  const intrebare = d.fel === "intrebare";
  return (
    <Cadru
      decizie={d}
      ales={ales}
      onAlege={onAlege}
      linistit
      titlu={intrebare ? (d.intrebare ?? d.rezumat) : d.motiv}
      clasaTitlu={cn("text-sm", intrebare && "font-medium")}
      antet={<Ora d={d} apoi={eticheta(d).text} />}
    >
      {intrebare && <p className="text-xs text-muted-foreground">Răspunsul se dă în chat.</p>}
    </Cadru>
  );
}

export function CardDecizie(p: PropsCard) {
  return p.decizie.fel === "actiune" ? <CardActiune {...p} /> : <RandLinistit decizie={p.decizie} ales={p.ales} onAlege={p.onAlege} />;
}
