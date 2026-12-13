"use client";

import { useRef, useState } from "react";
import { flushSync } from "react-dom";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { type EvRegula, RAND_LINISTIT, REGULI, type RandRegula, pasRegula } from "@/lib/agent/mod";
import { textFaraDate } from "@/lib/agent/text";
import type { Raspuns, Regula } from "@/lib/agent/tipuri";
import { cn } from "@/lib/utils";

export type PropsReguli = {
  /** În ordinea în care au fost adăugate, cea mai veche întâi. */
  reguli: Regula[];
  onSterge: (id: string) => Promise<Raspuns>;
  /** De ce serverul nu a dat regulile. */
  faraDate?: string;
  /** Regulile a căror ștergere e pe drum, din magazin: rândul arată „Se șterge…” și după ce omul revine în secțiune. */
  inZbor: string[];
};

const FARA_RASPUNS = "Regula nu s-a șters: serverul nu a răspuns.";

/** Regulile permanente date agentului din chat; fiecare se poate șterge, după o întrebare pe rândul ei. */
export function ReguliPermanente({ reguli, onSterge, faraDate, inZbor: inZborMagazin }: PropsReguli) {
  const [randuri, setRanduri] = useState<Record<string, RandRegula>>({});
  const butoane = useRef<Record<string, HTMLButtonElement | null>>({});
  const titlu = useRef<HTMLDivElement>(null);

  const rand = (id: string) => randuri[id] ?? RAND_LINISTIT;
  const schimba = (id: string, ev: EvRegula) => setRanduri((x) => ({ ...x, [id]: pasRegula(x[id] ?? RAND_LINISTIT, ev) }));

  /** Închide întrebarea și pune focusul pe butonul rândului, după ce acesta e iar în pagină (nu trece pe <body>). */
  function renunta(id: string) {
    flushSync(() => schimba(id, { fel: "renunta" }));
    butoane.current[id]?.focus();
  }

  function sterge(id: string) {
    if (rand(id).faza !== "intreaba") return;
    // Rândul dispare când ștergerea reușește: focusul trece întâi, sincron, pe regula următoare sau pe titlu, și rămâne
    // acolo orice ar sosi.
    const urmatoarea = reguli[reguli.findIndex((r) => r.id === id) + 1]?.id;
    const buton = urmatoarea ? butoane.current[urmatoarea] : null;
    (buton?.isConnected ? buton : titlu.current)?.focus();
    schimba(id, { fel: "confirma" });
    onSterge(id)
      .then(
        (r) => r,
        (): Raspuns => ({ ok: false, mesaj: FARA_RASPUNS }),
      )
      .then((r) => {
        if (r.ok) {
          // Rândul dispare din date; focusul e deja pe regula următoare sau pe titlu.
          setRanduri((x) => {
            const rest = { ...x };
            delete rest[id];
            return rest;
          });
        } else {
          // Rândul rămâne: focusul revine pe butonul lui, de unde a pornit ștergerea.
          flushSync(() => schimba(id, r.anulat ? { fel: "anulat" } : { fel: "esuat", mesaj: r.mesaj }));
          butoane.current[id]?.focus();
        }
      });
  }

  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle ref={titlu} tabIndex={-1} role="heading" aria-level={3} className="outline-none">
          {REGULI.titlu}
        </CardTitle>
        <CardDescription>{REGULI.descriere}</CardDescription>
      </CardHeader>
      <CardContent>
        {faraDate !== undefined ? (
          <p className="text-sm text-muted-foreground">{textFaraDate("Reguli", faraDate)}</p>
        ) : reguli.length === 0 ? (
          <p className="text-sm text-muted-foreground">{REGULI.gol}</p>
        ) : (
          <ul className="flex flex-col">
            {reguli.map((r) => {
              const { faza: fazaLocala, eroare } = rand(r.id);
              const faza = inZborMagazin.includes(r.id) ? "in_zbor" : fazaLocala;
              const inZbor = faza === "in_zbor";
              return (
                <li
                  key={r.id}
                  aria-busy={inZbor}
                  className={cn("flex flex-col gap-2 border-t border-foreground/8 py-3 first:border-t-0 first:pt-0 last:pb-0", inZbor && "opacity-60")}
                >
                  <div className="flex items-start gap-3">
                    <div className="min-w-0 flex-1">
                      <p className="text-sm">{r.text}</p>
                      <p className="text-xs text-muted-foreground">
                        Adăugată la <time>{r.adaugataLa}</time>
                      </p>
                    </div>
                    {faza === "linistit" && (
                      <Button
                        ref={(b: HTMLButtonElement | null) => {
                          butoane.current[r.id] = b;
                        }}
                        variant="ghost"
                        className="motion-reduce:transition-none"
                        onClick={() => schimba(r.id, { fel: "cere" })}
                      >
                        Șterge<span className="sr-only"> regula: {r.text}</span>
                      </Button>
                    )}
                  </div>
                  {faza !== "linistit" && (
                    <div
                      role="group"
                      aria-label={`Confirmă ștergerea regulii: ${r.text}`}
                      onKeyDown={(e) => {
                        if (e.key === "Escape" && !inZbor) {
                          // Escape închide doar întrebarea, nu și altceva care ascultă tastatura.
                          e.preventDefault();
                          e.stopPropagation();
                          renunta(r.id);
                        }
                      }}
                      className="flex flex-wrap items-center justify-end gap-2"
                    >
                      <p className="mr-auto text-sm font-medium">{inZbor ? "Se șterge…" : REGULI.intrebare}</p>
                      <Button
                        autoFocus
                        variant="secondary"
                        disabled={inZbor}
                        className="motion-reduce:transition-none"
                        onClick={() => renunta(r.id)}
                      >
                        Renunță
                      </Button>
                      <Button variant="destructive" disabled={inZbor} className="motion-reduce:transition-none" onClick={() => sterge(r.id)}>
                        Șterge
                      </Button>
                    </div>
                  )}
                  {eroare && (
                    <p role="alert" className="text-sm text-destructive">
                      {eroare}
                    </p>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
