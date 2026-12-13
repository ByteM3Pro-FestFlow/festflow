import { Card } from "@/components/ui/card";
import { textFaraDate } from "@/lib/agent/text";
import { type Ton, aspectPoarta, esteCuvant, linieCoada, textAngajati, textLipsa, textSosiri, textSursa } from "@/lib/agent/porti";
import type { PoartaPersonal } from "@/lib/agent/tipuri";
import { idCardPoarta } from "@/lib/spre-intrari";
import { cn } from "@/lib/utils";

export type PropsPorti = {
  porti: PoartaPersonal[];
  oraSerii: string;
  /** De ce serverul nu a dat necesarul pe porți; atunci cardul spune „fără date”, nu „nicio poartă”. */
  faraDate?: string;
};

const TON: Record<Ton, string> = {
  lipsa: "font-semibold text-destructive",
  discret: "text-muted-foreground",
  vechi: "text-aproape-plin",
};

/** Rolul cifrei mari: îi dă și înălțimea rândului, deci un cuvânt mai mic din ea stă pe aceeași linie de bază. */
const CIFRA = "font-heading text-3xl whitespace-nowrap tabular-nums xl:text-4xl";

/** „prea puțini” sau „fără date” sunt cuvinte: un pas mai mici, în aceeași cutie și pe aceeași linie de bază ca o cifră. */
function Valoare({ text }: { text: string }) {
  return esteCuvant(text) ? <span className="text-2xl leading-none">{text}</span> : <>{text}</>;
}

/** O poartă: din 15 minute, angajații față de necesar și câți lipsesc. Toate cifrele vin de la backend. */
function Poarta({ p }: { p: PoartaPersonal }) {
  const lipsa = textLipsa(p);
  const angajati = textAngajati(p);
  const aspect = aspectPoarta(p);
  const sursa = textSursa(p);
  const coada = linieCoada(p);
  return (
    <li className="min-w-0">
      {/* Ținta legăturii din „Spre intrări” de pe harta drumului: primește focusul, fără să intre în ordinea tastei Tab. */}
      <Card id={idCardPoarta(p.id)} tabIndex={-1} size="sm" className="h-full scroll-mt-20 gap-0 px-3.5 py-2 outline-none focus-visible:ring-2 focus-visible:ring-ring">
        <div className="flex items-baseline justify-between gap-3">
          <h3 title={p.nume} className={cn("truncate text-sm font-medium", aspect.rest === "estompat" && "text-muted-foreground")}>{p.nume}</h3>
          {lipsa && (
            // Pe date vechi, nici lipsa nu mai cere atenție: toate cifrele porții sunt estompate.
            <p className={cn("text-sm whitespace-nowrap", aspect.rest === "estompat" ? TON.discret : TON[lipsa.ton])}>{lipsa.text}</p>
          )}
        </div>
        {/* Cele două cifre stau pe un rând care se rupe: angajații trec sub sosiri când nu încap amândouă. */}
        <dl className="mt-1.5 flex flex-wrap items-end gap-x-6 gap-y-2">
          <div className="flex flex-col-reverse">
            <dt className="mt-0.5 text-xs whitespace-nowrap text-muted-foreground">sosesc în 15 min</dt>
            <dd className={cn(CIFRA, aspect.sosiri === "estompat" && "text-muted-foreground")}>
              <Valoare text={textSosiri(p.sosescIn15)} />
            </dd>
          </div>
          <div className="flex flex-col-reverse">
            <dt className="mt-0.5 text-xs whitespace-nowrap text-muted-foreground">{angajati.eticheta}</dt>
            <dd className={cn(CIFRA, aspect.angajati === "angajat" ? "text-angajat" : "text-muted-foreground")}>
              <Valoare text={angajati.text} />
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
export function CarduriPorti({ porti, faraDate }: PropsPorti) {
  return (
    <section aria-labelledby="porti-titlu" className="flex flex-col gap-1.5">
      <div className="flex flex-wrap items-baseline gap-x-2 px-1">
        <h2 id="porti-titlu" className="text-xs font-semibold">
          Porți
        </h2>
        <p className="text-xs text-muted-foreground">sosiri în următoarele 15 minute</p>
      </div>
      {faraDate !== undefined ? (
        <Card size="sm" className="px-3.5 py-2.5">
          <p className="text-sm text-muted-foreground">{textFaraDate("Porți", faraDate)}</p>
        </Card>
      ) : porti.length === 0 ? (
        <Card size="sm" className="px-3.5 py-2.5">
          <p className="text-sm text-muted-foreground">Nicio poartă în tabloul operațional.</p>
        </Card>
      ) : (
        <ul className="grid grid-cols-[repeat(auto-fit,minmax(min(17rem,100%),1fr))] gap-3">
          {porti.map((p) => (
            <Poarta key={p.id} p={p} />
          ))}
        </ul>
      )}
    </section>
  );
}
