import { memo } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ora } from "@/lib/program";
import { type CardArtist, afiseaza } from "@/lib/simulare";
import { cn } from "@/lib/utils";

const STARI = [
  { cheie: "inauntru", nume: "înăuntru", culoare: "bg-bilet" },
  { cheie: "laTimp", nume: "pe drum, la timp", culoare: "bg-bilet/60" },
  { cheie: "intarzie", nume: "pe drum, întârzie", culoare: "bg-bilet/30" },
  { cheie: "neplecati", nume: "neplecați", culoare: "bg-input" },
  { cheie: "plecati", nume: "au plecat acasă", culoare: "bg-muted-foreground" },
] as const;

function cand(start: number, t: number) {
  if (start <= t) return "acum pe scenă";
  const m = start - t;
  return m < 60 ? `în ${m} min` : `în ${Math.floor(m / 60)} h ${m % 60} min`;
}

export const Artisti = memo(function Artisti({
  artisti,
  timp,
  ales,
  onAlege,
}: {
  artisti: CardArtist[];
  timp: number;
  ales: number | null;
  /** Lipsește când cifrele vin de pe server: API-ul nu poate arăta doar fanii unui artist. */
  onAlege?: (i: number) => void;
}) {
  // Întâi cine urmează, apoi restul; cel de pe scenă rămâne la final, ca reper.
  const urmeaza = artisti.map((_, i) => i).filter((i) => artisti[i].start > timp);
  const peScena = artisti.findIndex((a) => a.start <= timp && timp < a.final);
  const lista = [...urmeaza.slice(0, 3), ...(peScena >= 0 ? [peScena] : [])];
  // Artistul ales rămâne vizibil și după ce iese din listă.
  if (ales !== null && !lista.includes(ales)) lista.push(ales);

  return (
    <Card>
      <CardHeader>
        <CardTitle>Artiștii care urmează</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-2">
        {lista.length === 0 && <p className="text-sm text-muted-foreground">{artisti.length === 0 ? "Serverul nu dă încă cifrele pe artiști." : "Programul s-a încheiat."}</p>}
        {lista.map((i) => {
          const a = artisti[i];
          return (
            <button
              key={a.id}
              type="button"
              aria-pressed={ales === i}
              disabled={!onAlege}
              onClick={() => onAlege?.(i)}
              className={cn(
                "flex flex-col gap-2 rounded-lg bg-muted/50 p-3 text-left outline-none transition-colors enabled:hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring",
                ales === i && "bg-muted ring-2 ring-bilet",
              )}
            >
              <span className="flex w-full flex-wrap items-baseline gap-x-2">
                <span className="text-base font-medium">{a.nume}</span>
                <span className="text-sm text-muted-foreground">
                  {ora(a.start)}, {cand(a.start, timp)}
                </span>
                <span className="ml-auto text-sm text-muted-foreground">
                  <span className="font-mono text-base text-foreground">{afiseaza(a.total)}</span> l-au ales
                </span>
              </span>
              <span className="flex h-2 w-full gap-0.5 overflow-hidden rounded-full" aria-hidden>
                {STARI.map((x) =>
                  a[x.cheie] ? <span key={x.cheie} className={x.culoare} style={{ flexGrow: a[x.cheie] ?? 0 }} /> : null,
                )}
              </span>
              <span className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
                {STARI.map((x) =>
                  a[x.cheie] || a[x.cheie] === null ? (
                    <span key={x.cheie} className="flex items-center gap-1.5">
                      <i className={cn("size-2 rounded-full", x.culoare)} />
                      <span className="font-mono text-foreground">{afiseaza(a[x.cheie])}</span> {x.nume}
                    </span>
                  ) : null,
                )}
              </span>
            </button>
          );
        })}
      </CardContent>
    </Card>
  );
});
