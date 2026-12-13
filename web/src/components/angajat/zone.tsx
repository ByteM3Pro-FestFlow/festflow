import { Users } from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { DinServer } from "@/lib/agent/posturi";
import type { ZonaId } from "@/lib/harta";
import { intensitate, nivel } from "@/lib/incarcare";
import type { Personal } from "@/lib/personal";
import { type StareZona, VIZITATORI_PER_ANGAJAT, afiseaza } from "@/lib/simulare";
import { numar } from "@/lib/romana";
import { cn } from "@/lib/utils";
import { tendinta } from "./piese";

/** Angajații unei zone de pe server, „3/6” (doar „3” fără necesar); „–” fără post, „fără date” când tabloul nu vine. */
function PeZonaDinServer({ vedere, zona }: { vedere: DinServer; zona: ZonaId }) {
  if (vedere.fel === "fara_date") return <span className="text-muted-foreground">fără date</span>;
  const p = vedere.fel === "server" ? vedere.peZona[zona] : undefined;
  if (!p) return <span className="font-mono text-muted-foreground">–</span>;
  return (
    <span className="font-mono">
      <span className="text-angajat">{numar(p.prezenti)}</span>
      {p.necesar > 0 && <span className="text-muted-foreground">/{numar(p.necesar)}</span>}
    </span>
  );
}

/** Toate zonele, cea mai plină întâi: oameni, încărcare și angajați, cât să încapă pe un telefon. */
export function Zone({
  zone,
  personal,
  aMea,
  aleasa,
  server,
  onZona,
  dinServer,
}: {
  zone: StareZona[];
  personal: Personal;
  aMea: ZonaId;
  aleasa: ZonaId | null;
  server: boolean;
  onZona: (z: ZonaId) => void;
  /** Cu AGENT_UI=1 și personalul de pe server: angajații pe zone vin din tabloul operațional. */
  dinServer?: DinServer;
}) {
  // Promenada nu are capacitate, deci rămâne ultima.
  const lista = [...zone].sort((a, b) => (b.incarcare ?? -1) - (a.incarcare ?? -1));
  return (
    <Card>
      <CardHeader>
        <CardTitle>Zone</CardTitle>
        {dinServer ? (
          <CardDescription>Angajați prezenți din câți trebuie, din tabloul operațional al serverului.</CardDescription>
        ) : (
          <CardDescription>
            Angajați prezenți din câți trebuie: 1 la {VIZITATORI_PER_ANGAJAT} de vizitatori, pentru {server ? "câți sunt acum" : "ora următoare"}.
          </CardDescription>
        )}
      </CardHeader>
      <CardContent className="-mb-(--card-spacing) flex flex-col px-0">
        {lista.map((z) => {
          const n = z.incarcare === null ? null : nivel(z.incarcare);
          return (
            <button
              key={z.id}
              type="button"
              aria-pressed={aleasa === z.id}
              onClick={() => onZona(z.id)}
              className={cn(
                "flex flex-col gap-2 border-t border-foreground/8 px-(--card-spacing) py-3 text-left outline-none hover:bg-foreground/5 focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset",
                aleasa === z.id && "bg-primary/13 hover:bg-primary/13",
              )}
            >
              <span className="flex w-full items-center gap-2">
                <span className="truncate text-base font-medium">{z.nume}</span>
                {z.id === aMea && <span className="shrink-0 rounded-full bg-angajat/20 px-2 py-0.5 text-xs text-angajat">ești aici</span>}
                <span className="ml-auto flex shrink-0 items-center gap-1.5 text-sm" title="Angajați prezenți din câți trebuie">
                  <Users aria-hidden className="size-4 text-angajat" />
                  {dinServer ? (
                    <PeZonaDinServer vedere={dinServer} zona={z.id} />
                  ) : (
                    <span className="font-mono">
                      {personal[z.id] ?? 0}
                      <span className="text-muted-foreground">/{z.necesar ?? "–"}</span>
                    </span>
                  )}
                </span>
              </span>
              <span className="flex w-full items-center gap-3 text-xs text-muted-foreground">
                <span>
                  <span className="text-sm text-foreground">{afiseaza(z.oameni)}</span> oameni
                </span>
                <span>{tendinta(z.tendinta)}</span>
                {n && z.incarcare !== null ? (
                  <span className="ml-auto flex items-center gap-1.5">
                    <n.Icon aria-hidden className={cn("size-3.5", n.text)} /> {n.nume}
                    <span className="font-mono text-sm text-foreground">{Math.round(z.incarcare * 100)}%</span>
                  </span>
                ) : (
                  <span className="ml-auto">fără capacitate în hartă</span>
                )}
              </span>
              {n && z.incarcare !== null && (
                <span className="h-1 w-full overflow-hidden rounded-full bg-foreground/8" aria-hidden>
                  <span
                    className={cn("block h-full rounded-full transition-[width] duration-700", n.bara)}
                    style={{ width: `${Math.min(100, z.incarcare * 100)}%`, opacity: 0.35 + 0.65 * intensitate(z.incarcare) }}
                  />
                </span>
              )}
            </button>
          );
        })}
      </CardContent>
    </Card>
  );
}
