import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { Personal } from "@/lib/personal";
import type { ZonaId } from "@/lib/harta";
import { intensitate, nivel } from "@/lib/incarcare";
import { VIZITATORI_PER_ANGAJAT, afiseaza, type stareZone } from "@/lib/simulare";
import { cn } from "@/lib/utils";

function Incarcare({ valoare }: { valoare: number | null }) {
  if (valoare === null) return <span className="text-xs text-muted-foreground">fără capacitate în hartă</span>;
  const n = nivel(valoare);
  return (
    <div className="flex flex-col gap-1">
      <span className="flex items-center gap-1.5 text-xs">
        <n.Icon aria-hidden className={cn("size-3.5", n.text)} /> {n.nume}
        <span className="ml-auto font-mono tabular-nums">{Math.round(valoare * 100)}%</span>
      </span>
      <span className="h-1.5 overflow-hidden rounded-full bg-muted" aria-hidden>
        <span
          className={cn("block h-full rounded-full transition-[width] duration-700", n.bara)}
          style={{ width: `${Math.min(100, valoare * 100)}%`, opacity: 0.35 + 0.65 * intensitate(valoare) }}
        />
      </span>
    </div>
  );
}

export function TabelZone({
  zone,
  ales,
  filtrat,
  editabil,
  personal,
  onPersonal,
}: {
  zone: ReturnType<typeof stareZone>;
  /** Zona aleasă pe hartă. */
  ales: ZonaId | null;
  filtrat: boolean;
  /** Doar adminul schimbă numărul de angajați. */
  editabil: boolean;
  personal: Personal;
  onPersonal: (zona: ZonaId, cati: number) => void;
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Zone</CardTitle>
        <CardDescription>
          {editabil && "Scrie câți angajați sunt în fiecare zonă. "}Necesarul e de 1 angajat la {VIZITATORI_PER_ANGAJAT} de vizitatori, pentru ora
          următoare.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Zonă</TableHead>
              <TableHead className="text-right">Oameni</TableHead>
              {!filtrat && <TableHead className="min-w-34">Încărcare</TableHead>}
              <TableHead className="text-right whitespace-normal">Față de acum 30 min</TableHead>
              <TableHead className="text-right whitespace-normal">Timp mediu</TableHead>
              {!filtrat && <TableHead className="text-right">Angajați</TableHead>}
              {!filtrat && <TableHead className="text-right whitespace-normal">Treceri senzor</TableHead>}
            </TableRow>
          </TableHeader>
          <TableBody>
            {zone.map((z) => {
              return (
                <TableRow key={z.id} data-state={z.id === ales ? "selected" : undefined} className="h-13">
                  <TableCell className="font-medium">{z.nume}</TableCell>
                  <TableCell className="text-right font-mono text-base tabular-nums">{afiseaza(z.oameni)}</TableCell>
                  {!filtrat && (
                    <TableCell>
                      <Incarcare valoare={z.incarcare} />
                    </TableCell>
                  )}
                  <TableCell className="text-right font-mono tabular-nums">
                    {Math.abs(z.tendinta) < 10 ? "stabil" : `${z.tendinta > 0 ? "+" : "−"}${Math.abs(z.tendinta).toLocaleString("ro-RO")}`}
                  </TableCell>
                  <TableCell className="text-right font-mono tabular-nums">
                    {z.timpMediu === null ? "–" : `${z.timpMediu} min`}
                  </TableCell>
                  {!filtrat && (
                    <TableCell className="text-right font-mono tabular-nums">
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
                        className="h-11 w-16 rounded-md border border-input bg-background px-2 text-right text-base outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      />
                      ) : (
                        <span className="text-base">{personal[z.id]}</span>
                      )}
                      <span className="ml-2 inline-block w-12 text-left text-muted-foreground">din {z.necesar}</span>
                    </TableCell>
                  )}
                  {!filtrat && (
                    <TableCell className="text-right font-mono tabular-nums">
                      {z.treceri === null ? (
                        <span className="font-sans text-muted-foreground">fără senzor</span>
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
