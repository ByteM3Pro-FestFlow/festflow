"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { STARI, textCifra } from "@/lib/agent/text";
import type { ComenziAgent, Decizie, Raspuns } from "@/lib/agent/tipuri";

export type PropsInspector = {
  /** Decizia aleasă în flux; `null` când nu e aleasă niciuna. */
  decizie: Decizie | null;
  comenzi: Pick<ComenziAgent, "accepta" | "respinge" | "anuleaza">;
  oraSerii: string;
  onInchide: () => void;
};

/** Detaliile deciziei alese: de ce, pe ce cifre, ce acțiuni și ce a ieșit; aici omul acceptă, respinge sau anulează. */
export function Inspector({ decizie, comenzi, onInchide }: PropsInspector) {
  const [mesaj, setMesaj] = useState<string | null>(null);
  const [lucreaza, setLucreaza] = useState(false);
  const [pentru, setPentru] = useState(decizie?.id);
  if (pentru !== decizie?.id) {
    setPentru(decizie?.id);
    setMesaj(null);
  }

  const ruleaza = async (f: () => Promise<Raspuns>) => {
    setLucreaza(true);
    const r = await f();
    setLucreaza(false);
    setMesaj(r.ok ? null : r.mesaj);
  };

  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle>Detalii</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-4 text-sm">
        {decizie === null ? (
          <p className="text-muted-foreground">Alege o decizie din listă ca să vezi de ce a fost luată și ce a schimbat.</p>
        ) : (
          <>
            <div className="flex flex-col gap-1">
              <p className="font-mono text-xs text-muted-foreground">
                {decizie.laOra} · {decizie.declansator}
              </p>
              <p className="font-medium">{decizie.rezumat}</p>
              <p className="text-muted-foreground">{decizie.motiv}</p>
            </div>

            {decizie.dovezi.length > 0 && (
              <section className="flex flex-col gap-1">
                <h3 className="text-xs font-semibold text-muted-foreground">Pe ce cifre</h3>
                <ul className="flex flex-col gap-1">
                  {decizie.dovezi.map((d) => (
                    <li key={d.eticheta} className="flex items-baseline justify-between gap-3">
                      <span className="min-w-0">
                        {d.eticheta}
                        <span className="block text-xs text-muted-foreground">
                          {d.sursa}, la {d.laOra}
                        </span>
                      </span>
                      <span className="shrink-0 font-medium tabular-nums">{textCifra(d.cifra, d.unitate)}</span>
                    </li>
                  ))}
                </ul>
              </section>
            )}

            <section className="flex flex-col gap-1">
              <h3 className="text-xs font-semibold text-muted-foreground">Acțiuni</h3>
              <ul className="flex flex-col gap-2">
                {decizie.actiuni.map((a) => (
                  <li key={a.id} className="flex flex-col gap-0.5">
                    <span>{a.text}</span>
                    <span className="text-xs text-muted-foreground">
                      {STARI[a.stare]}
                      {a.treapta === "automata" ? " · automată" : " · cu accept"}
                      {a.stare === "propusa" && a.expiraInMin !== undefined && ` · expiră în ${a.expiraInMin} min`}
                      {a.aplicataLa && ` · aplicată la ${a.aplicataLa}`}
                    </span>
                    {a.motivRefuz && <span className="text-xs">{a.motivRefuz}</span>}
                  </li>
                ))}
              </ul>
            </section>

            {decizie.rezultat && (
              <section className="flex flex-col gap-1">
                <h3 className="text-xs font-semibold text-muted-foreground">Rezultat, măsurat la {decizie.rezultat.masuratLa}</h3>
                <ul className="flex flex-col gap-1">
                  {decizie.rezultat.randuri.map((r) => (
                    <li key={r.eticheta} className="flex items-baseline justify-between gap-3">
                      <span className="min-w-0">{r.eticheta}</span>
                      <span className="shrink-0 tabular-nums">
                        {textCifra(r.inainte, r.unitate)} → <span className="font-medium">{textCifra(r.dupa, r.unitate)}</span>
                      </span>
                    </li>
                  ))}
                </ul>
              </section>
            )}

            <div className="flex flex-wrap gap-2">
              {decizie.actiuni.some((a) => a.stare === "propusa") && (
                <>
                  <Button size="lg" disabled={lucreaza} onClick={() => ruleaza(() => comenzi.accepta(decizie.id))}>
                    Acceptă
                  </Button>
                  <Button size="lg" variant="secondary" disabled={lucreaza} onClick={() => ruleaza(() => comenzi.respinge(decizie.id))}>
                    Respinge
                  </Button>
                </>
              )}
              {decizie.actiuni.some((a) => a.stare === "aplicata" && a.sePoateAnula) && (
                <Button size="lg" variant="secondary" disabled={lucreaza} onClick={() => ruleaza(() => comenzi.anuleaza(decizie.id))}>
                  Anulează
                </Button>
              )}
              <Button size="lg" variant="ghost" className="ml-auto" onClick={onInchide}>
                Închide
              </Button>
            </div>
            <p role="status" className="text-sm empty:hidden">
              {mesaj}
            </p>
          </>
        )}
      </CardContent>
    </Card>
  );
}
