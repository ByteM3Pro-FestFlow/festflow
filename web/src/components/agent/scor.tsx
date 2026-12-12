import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { textProcent, textSecunde } from "@/lib/agent/text";
import type { Scor, TreiScoruri } from "@/lib/agent/tipuri";

export type PropsScor = {
  /** `null` cât simulatorul nu a dat încă un scor. */
  scor: TreiScoruri | null;
};

const RULARI = [
  { cheie: "acum", nume: "Cu agentul" },
  { cheie: "doarDispecer", nume: "Doar dispecerul" },
  { cheie: "faraDispecer", nume: "Fără dispecer" },
] as const;

const RANDURI: { nume: string; text: (s: Scor) => string }[] = [
  { nume: "Acoperire", text: (s) => textProcent(s.acoperire) },
  { nume: "Minute neacoperite", text: (s) => `${s.minuteNeacoperite.toLocaleString("ro-RO")} min-om` },
  { nume: "Așteptarea cea mai lungă", text: (s) => textSecunde(s.asteptareMaxSec) },
  { nume: "Incidente rezolvate", text: (s) => s.incidenteRezolvate.toLocaleString("ro-RO") },
  { nume: "Incidente pierdute", text: (s) => s.incidentePierdute.toLocaleString("ro-RO") },
  { nume: "Răspuns mediu", text: (s) => (s.raspunsMediuSec === null ? "–" : textSecunde(s.raspunsMediuSec)) },
];

/** Scorul simulatorului: rularea de acum, cu agentul, față de cele două rulări de referință. */
export function BandaScor({ scor }: PropsScor) {
  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle>Scorul simulatorului</CardTitle>
        {scor && (
          <CardDescription>
            La {scor.laOra}
            {scor.aceeasiOra ? "; rulările de referință sunt luate la aceeași oră a serii." : "; rulările de referință sunt de la finalul serii."}
          </CardDescription>
        )}
      </CardHeader>
      <CardContent>
        {scor === null ? (
          <p className="text-sm text-muted-foreground">Simulatorul nu a dat încă un scor.</p>
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs text-muted-foreground">
                <th scope="col" className="py-1 pr-3 font-normal">
                  <span className="sr-only">Măsură</span>
                </th>
                {RULARI.map((r) => (
                  <th key={r.cheie} scope="col" className="py-1 pr-3 text-right font-normal">
                    {r.nume}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {RANDURI.map((rand) => (
                <tr key={rand.nume} className="border-t border-foreground/8">
                  <th scope="row" className="py-1.5 pr-3 text-left font-normal text-muted-foreground">
                    {rand.nume}
                  </th>
                  {RULARI.map((r) => {
                    const s = scor[r.cheie];
                    return (
                      <td key={r.cheie} className="py-1.5 pr-3 text-right whitespace-nowrap tabular-nums">
                        {s ? rand.text(s) : "–"}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </CardContent>
    </Card>
  );
}
