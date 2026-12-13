import { Card, CardContent, CardDescription, CardHeader } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { TitluCuEticheta } from "@/components/panou/nevoi";
import type { DinServer } from "@/lib/agent/posturi";
import type { Personal } from "@/lib/personal";
import type { ZonaId } from "@/lib/harta";
import { intensitate, nivel } from "@/lib/incarcare";
import { VIZITATORI_PER_ANGAJAT, type StareZona, afiseaza } from "@/lib/simulare";
import { numar } from "@/lib/romana";
import { cn } from "@/lib/utils";

function tendinta(t: StareZona["tendinta"]) {
  if (t === null) return "–";
  if (t === "up") return "crește";
  if (t === "down") return "scade";
  if (t === "flat" || Math.abs(t) < 10) return "stabil";
  return `${t > 0 ? "+" : "−"}${Math.abs(t).toLocaleString("ro-RO")}`;
}

function Incarcare({ zona: { incarcare: valoare, capacitate } }: { zona: StareZona }) {
  if (valoare === null) {
    return <span className="text-xs text-muted-foreground">{capacitate === null ? "fără capacitate în hartă" : "–"}</span>;
  }
  const n = nivel(valoare);
  return (
    <div className="flex flex-col gap-1">
      <span className="flex items-center gap-1.5 text-xs">
        <n.Icon aria-hidden className={cn("size-3.5", n.text)} /> {n.nume}
        <span className="ml-auto">{Math.round(valoare * 100)}%</span>
      </span>
      <span className="h-1 overflow-hidden rounded-full bg-foreground/8" aria-hidden>
        <span
          className={cn("block h-full rounded-full transition-[width] duration-700", n.bara)}
          style={{ width: `${Math.min(100, valoare * 100)}%`, opacity: 0.35 + 0.65 * intensitate(valoare) }}
        />
      </span>
    </div>
  );
}

/**
 * Angajații unei zone din tabloul serverului: „5 din 6”, doar „3” când zona nu mai cere pe nimeni (necesar zero), „–”
 * fără post pe server, „fără date” când tabloul nu vine. Când posturile zonei, adunate, au lipsă, dedesubt „lipsesc N” („lipsește 1”),
 * cu tonul pe care cardurile porților îl dau lipsei. Cifrele trec prin același format ca restul panoului („1.500”).
 */
function AngajatiServer({ vedere, zona }: { vedere: DinServer; zona: ZonaId }) {
  if (vedere.fel === "fara_date") return <span className="text-muted-foreground">fără date</span>;
  const p = vedere.fel === "server" ? vedere.peZona[zona] : undefined;
  if (!p) return <span className="text-muted-foreground">–</span>;
  return (
    <>
      <span className="text-base text-angajat">{numar(p.prezenti)}</span>
      <span className="ml-2 inline-block min-w-12 text-left text-muted-foreground">{p.necesar > 0 && `din ${numar(p.necesar)}`}</span>
      {p.lipsa > 0 && <span className="block text-xs font-semibold text-destructive">{p.lipsa === 1 ? "lipsește 1" : `lipsesc ${numar(p.lipsa)}`}</span>}
    </>
  );
}

export function TabelZone({
  zone,
  ales,
  filtrat,
  server,
  editabil,
  personal,
  onPersonal,
  dinServer,
  eticheta,
}: {
  zone: StareZona[];
  /** Zona aleasă pe hartă. */
  ales: ZonaId | null;
  filtrat: boolean;
  /** Cifrele vin de pe server: fără prognoză pe zone și cu tendința față de acum 15 minute. */
  server: boolean;
  /** Doar adminul schimbă numărul de angajați. */
  editabil: boolean;
  personal: Personal;
  onPersonal: (zona: ZonaId, cati: number) => void;
  /**
   * Cu AGENT_UI=1 și personalul de pe server: angajații pe zone vin din tabloul operațional, doar de citit. Fără el
   * (flag oprit sau calcul în panou), tabelul de dinainte, în care adminul scrie numărul.
   */
  dinServer?: DinServer;
  /** Cu AGENT_UI=1 și personalul calculat în panou: de ce (`ETICHETA_LOCAL`, `ETICHETA_PANOU` din `nevoi.tsx`). */
  eticheta?: string;
}) {
  return (
    <Card>
      <CardHeader>
        <TitluCuEticheta eticheta={dinServer ? undefined : eticheta}>Zone</TitluCuEticheta>
        {dinServer ? (
          <CardDescription>Angajații pe zone vin din tabloul operațional al serverului.</CardDescription>
        ) : (
          <CardDescription>
            {editabil && "Scrie câți angajați sunt în fiecare zonă. "}Necesarul e de 1 angajat la {VIZITATORI_PER_ANGAJAT} de vizitatori, pentru{" "}
            {server ? "câți sunt acum" : "ora următoare"}.
          </CardDescription>
        )}
      </CardHeader>
      <CardContent>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Zonă</TableHead>
              <TableHead className="text-right">Oameni</TableHead>
              {!filtrat && <TableHead className="min-w-34">Încărcare</TableHead>}
              <TableHead className="text-right whitespace-normal">Față de acum {server ? 15 : 30} min</TableHead>
              <TableHead className="text-right whitespace-normal">Timp mediu</TableHead>
              {!filtrat && <TableHead className="text-right">Angajați</TableHead>}
              {!filtrat && <TableHead className="text-right whitespace-normal">Treceri senzor</TableHead>}
            </TableRow>
          </TableHeader>
          <TableBody>
            {zone.map((z) => {
              return (
                <TableRow key={z.id} data-state={z.id === ales ? "selected" : undefined} className="h-11">
                  <TableCell className="font-medium">{z.nume}</TableCell>
                  <TableCell className="text-right text-sm font-medium">{afiseaza(z.oameni)}</TableCell>
                  {!filtrat && (
                    <TableCell>
                      <Incarcare zona={z} />
                    </TableCell>
                  )}
                  <TableCell className="text-right">
                    {tendinta(z.tendinta)}
                  </TableCell>
                  <TableCell className="text-right">
                    {z.timpMediu === null ? "–" : `${z.timpMediu} min`}
                  </TableCell>
                  {!filtrat && dinServer && (
                    <TableCell className="text-right">
                      <AngajatiServer vedere={dinServer} zona={z.id} />
                    </TableCell>
                  )}
                  {!filtrat && !dinServer && (
                    <TableCell className="text-right">
                      {editabil ? (
                      <input
                        id={`personal-${z.id}`}
                        aria-label={`Angajați prezenți: ${z.nume}`}
                        type="number"
                        inputMode="numeric"
                        min={0}
                        max={999}
                        value={personal[z.id]}
                        onChange={(e) => onPersonal(z.id, Math.min(999, Math.max(0, Math.trunc(Number(e.target.value)))))}
                        className="h-11 w-16 rounded-md border border-foreground/8 bg-foreground/3 px-2 text-right text-base lg:h-8.5 lg:w-14 lg:text-sm outline-none focus-visible:border-primary focus-visible:ring-3 focus-visible:ring-ring/25"
                      />
                      ) : (
                        <span className="text-base">{personal[z.id]}</span>
                      )}
                      <span className="ml-2 inline-block w-12 text-left text-muted-foreground">{z.necesar !== null && `din ${z.necesar}`}</span>
                    </TableCell>
                  )}
                  {!filtrat && (
                    <TableCell className="text-right">
                      {z.treceri === null ? (
                        <span className="font-sans text-muted-foreground">{z.senzor ? "fără semnal" : "fără senzor"}</span>
                      ) : (
                        z.treceri.toLocaleString("ro-RO")
                      )}
                    </TableCell>
                  )}
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}
