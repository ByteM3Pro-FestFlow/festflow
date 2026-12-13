"use client";

import { Fragment, useId, useState } from "react";
import { ChevronDown, ChevronUp, FlaskConical } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { COLOANE, SCOR_VECHI, arataScor, celule, randuri, valoareSiUnitate } from "@/lib/agent/scor";
import type { TreiScoruri } from "@/lib/agent/tipuri";
import { cn } from "@/lib/utils";

/** Grila versiunii înguste: o coloană pe rulare. */
const GRILA: Record<number, string> = { 1: "grid-cols-1", 3: "grid-cols-3" };

function Separator({ className }: { className?: string }) {
  return (
    <span aria-hidden className={cn("font-normal text-muted-foreground", className)}>
      ·
    </span>
  );
}

/** O valoare cu unitatea ei: numărul nu se rupe, iar unitatea, mai mică, poate trece sub el întreagă. */
function Valoare({ text, numar }: { text: string; numar: string }) {
  const [n, unitate] = valoareSiUnitate(text);
  return (
    <span className="flex min-w-0 flex-wrap items-baseline gap-x-1">
      <span className={cn("whitespace-nowrap", numar)}>{n}</span>
      {unitate && <span className="text-xs whitespace-nowrap">{unitate}</span>}
    </span>
  );
}

export type PropsScor = {
  /** `null` cât simulatorul nu a dat încă un scor. */
  scor: TreiScoruri | null;
  /** De ce serverul nu a dat scorul; atunci banda spune „fără date”. */
  faraDate?: string;
};

/**
 * Scorul simulatorului: rularea de acum (cu agentul pornit sau oprit, cum e acum) lângă cele două rulări de referință ale aceleiași seri, luate la
 * aceeași oră. Cifrele se arată cum sunt: fără culori de câștigător, fără săgeți.
 */
export function BandaScor({ scor, faraDate }: PropsScor) {
  const [deschis, setDeschis] = useState(false);
  const idTabel = useId();
  const mesaj = arataScor(scor, faraDate);

  if (mesaj !== null || scor === null) {
    return (
      <Card size="sm" className="px-3.5 py-2.5">
        <p className="text-sm text-muted-foreground">{mesaj}</p>
      </Card>
    );
  }

  const cel = celule(scor) ?? [];
  const rand = randuri(scor) ?? [];
  const coloane = COLOANE(scor);

  return (
    <Card size="sm" className="gap-2 px-3.5 py-2.5">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        {/* Separatorul stă la sfârșitul bucății dinainte, ca un rând rupt să nu înceapă cu „·”. */}
        <span className="flex items-center gap-x-2 whitespace-nowrap">
          <h2 className="text-xs font-semibold">Scorul simulatorului</h2>
          <Separator />
        </span>
        <span className="flex items-center gap-1 text-xs font-medium whitespace-nowrap">
          <FlaskConical aria-hidden className="size-3.5" />
          Date simulate
          <Separator className="ml-1" />
        </span>
        <span className="text-xs whitespace-nowrap text-muted-foreground">
          la {scor.laOra}
          {(scor.vechi || !scor.referinte) && <span aria-hidden> ·</span>}
        </span>
        {/* Tabloul nu mai vine: cifrele sunt ultimele primite și o spun. */}
        {scor.vechi && (
          <span className="text-xs font-medium text-aproape-plin">
            {SCOR_VECHI}
            {!scor.referinte && <span aria-hidden> ·</span>}
          </span>
        )}
        {!scor.referinte && <span className="text-xs text-muted-foreground">fără rulări de referință pentru seara aceasta</span>}
        <Button
          variant="ghost"
          size="xs"
          className="ml-auto h-9 px-2.5 motion-reduce:transition-none lg:h-6"
          aria-expanded={deschis}
          aria-controls={idTabel}
          onClick={() => setDeschis((d) => !d)}
        >
          {deschis ? "Mai puține" : "Toate cifrele"}
          {deschis ? <ChevronUp aria-hidden /> : <ChevronDown aria-hidden />}
        </Button>
      </div>

      <div id={idTabel}>
        {deschis ? (
          <>
            {/* Pe un ecran îngust: fiecare cifră pe rândul ei, cu valorile sub numele coloanelor, fără derulare laterală. */}
            <div className="flex flex-col gap-2 tabular-nums md:hidden">
              <div aria-hidden className={cn("grid gap-x-3 text-xs text-muted-foreground", GRILA[coloane.length])}>
                {coloane.map((c) => (
                  <span key={c} className="min-w-0">
                    {c}
                  </span>
                ))}
              </div>
              <dl className="flex flex-col divide-y divide-foreground/8 border-t border-foreground/8">
                {rand.map((r) => (
                  <div key={r.eticheta} className="flex flex-col gap-0.5 py-1.5">
                    <dt className="text-xs text-muted-foreground">{r.eticheta}</dt>
                    <dd className={cn("grid gap-x-3 text-sm", GRILA[coloane.length])}>
                      {r.valori.map((v, i) => (
                        <span key={coloane[i]} className="min-w-0">
                          <span className="sr-only">{coloane[i]}: </span>
                          <Valoare text={v} numar="" />
                        </span>
                      ))}
                    </dd>
                  </div>
                ))}
              </dl>
            </div>
            <div className="hidden md:block">
              <Table className="tabular-nums sm:w-auto">
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead className="h-7 pl-0">
                      <span className="sr-only">Cifra</span>
                    </TableHead>
                    {coloane.map((c) => (
                      <TableHead key={c} scope="col" className="h-7 pl-8 text-right">
                        {c}
                      </TableHead>
                    ))}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rand.map((r) => (
                    <TableRow key={r.eticheta} className="hover:bg-transparent">
                      <TableHead scope="row" className="h-auto py-1 pl-0 font-normal">
                        {r.eticheta}
                      </TableHead>
                      {r.valori.map((v, i) => (
                        <TableCell key={coloane[i]} className="py-1 pl-8 text-right">
                          {v}
                        </TableCell>
                      ))}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </>
        ) : (
          <dl className="grid grid-cols-2 gap-x-5 gap-y-2 sm:grid-cols-[repeat(4,auto)] sm:justify-between">
            {cel.map((c) => (
              <div key={c.eticheta} className="flex min-w-0 flex-col">
                <dt className="text-xs text-muted-foreground">{c.eticheta}</dt>
                <dd>
                  <span className="sr-only">{coloane[0]}: </span>
                  <Valoare text={c.acum} numar="font-heading text-2xl tabular-nums" />
                </dd>
                {c.referinte && (
                  // Se poate rupe între numele rulării și valoare, niciodată în valoare.
                  <dd className="flex flex-wrap gap-x-1 text-xs text-muted-foreground">
                    {c.referinte.map((r, i) => (
                      <Fragment key={r.nume}>
                        <span>{r.nume}</span>
                        <span className="whitespace-nowrap">
                          {r.valoare}
                          {i === 0 && " ·"}
                        </span>
                      </Fragment>
                    ))}
                  </dd>
                )}
              </div>
            ))}
          </dl>
        )}
      </div>
    </Card>
  );
}
