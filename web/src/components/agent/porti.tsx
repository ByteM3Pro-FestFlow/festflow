import { Card } from "@/components/ui/card";
import { type Ton, aspectPoarta, linieCoada, textAngajati, textLipsa, textSosiri, textSursa } from "@/lib/agent/porti";
import type { PoartaPersonal } from "@/lib/agent/tipuri";
import { cn } from "@/lib/utils";

export type PropsPorti = {
  porti: PoartaPersonal[];
  oraSerii: string;
};

const TON: Record<Ton, string> = {
  lipsa: "font-semibold text-destructive",
  discret: "text-muted-foreground",
  vechi: "text-aproape-plin",
};

/** O poartă: sosirile din 15 minute, angajații față de necesar și câți lipsesc. Toate cifrele vin de la backend. */
function Poarta({ p }: { p: PoartaPersonal }) {
  const lipsa = textLipsa(p);
  const angajati = textAngajati(p);
  const aspect = aspectPoarta(p);
  const sursa = textSursa(p);
  const coada = linieCoada(p);
  return (
    <li className="min-w-0">
      <Card size="sm" className="h-full gap-0 px-3.5 py-2">
        <div className="flex items-baseline justify-between gap-3">
          <h3 title={p.nume} className={cn("truncate text-sm font-medium", aspect.rest === "estompat" && "text-muted-foreground")}>{p.nume}</h3>
          {lipsa && (
            // Pe date vechi, nici lipsa nu mai cere atenție: toate cifrele porții sunt estompate.
            <p className={cn("text-sm whitespace-nowrap", aspect.rest === "estompat" ? TON.discret : TON[lipsa.ton])}>{lipsa.text}</p>
          )}
        </div>
        <dl className="mt-1.5 grid grid-cols-2 gap-x-4">
          <div className="flex min-w-0 flex-col-reverse">
            <dt className="mt-0.5 text-xs text-muted-foreground">sosesc în 15 min</dt>
            <dd className={cn("font-heading text-3xl leading-none tabular-nums xl:text-4xl xl:leading-none", aspect.sosiri === "estompat" && "text-muted-foreground")}>
              {textSosiri(p.sosescIn15)}
            </dd>
          </div>
          <div className="flex min-w-0 flex-col-reverse">
            <dt className="mt-0.5 text-xs text-muted-foreground">{angajati.eticheta}</dt>
            <dd className={cn("font-heading text-3xl leading-none tabular-nums xl:text-4xl xl:leading-none", aspect.angajati === "angajat" ? "text-angajat" : "text-muted-foreground")}>
              {angajati.text}
            </dd>
          </div>
        </dl>
        {coada && <p className="mt-1 text-xs text-muted-foreground">{coada}</p>}
        <p className={cn("text-xs", coada ? "" : "mt-1", TON[sursa.ton])}>{sursa.text}</p>
      </Card>
    </li>
  );
}

/** Personalul fiecărei porți publice față de câți vizitatori sosesc acolo în următoarele 15 minute. */
export function CarduriPorti({ porti }: PropsPorti) {
  return (
    <section aria-labelledby="porti-titlu" className="flex flex-col gap-1.5">
      <div className="flex flex-wrap items-baseline gap-x-2 px-1">
        <h2 id="porti-titlu" className="text-xs font-semibold">
          Porți
        </h2>
        <p className="text-xs text-muted-foreground">sosiri în următoarele 15 minute</p>
      </div>
      {porti.length === 0 ? (
        <Card size="sm" className="px-3.5 py-2.5">
          <p className="text-sm text-muted-foreground">Nicio poartă în tabloul operațional.</p>
        </Card>
      ) : (
        <ul className="grid gap-3 md:grid-cols-3">
          {porti.map((p) => (
            <Poarta key={p.id} p={p} />
          ))}
        </ul>
      )}
    </section>
  );
}
