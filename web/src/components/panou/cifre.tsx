import NumberFlow from "@number-flow/react";
import { Card, CardContent } from "@/components/ui/card";
import { cn } from "@/lib/utils";

function Numar({ valoare }: { valoare: number }) {
  return valoare < 10 ? <>sub 10</> : <NumberFlow value={valoare} locales="ro-RO" transformTiming={{ duration: 450, easing: "ease-out" }} />;
}

function Cifra({ titlu, children, nota }: { titlu: string; children: React.ReactNode; nota: React.ReactNode }) {
  return (
    <Card>
      <CardContent className="flex flex-col gap-1">
        <h2 className="text-sm text-muted-foreground">{titlu}</h2>
        <p className="font-mono text-3xl font-medium tracking-tight xl:text-4xl">{children}</p>
        <div className="text-sm text-muted-foreground">{nota}</div>
      </CardContent>
    </Card>
  );
}

export function Cifre(p: {
  total: number;
  bilet: number;
  promenada: number;
  sosesc30: number;
  plecatiOra: number;
  live: boolean;
  /** Doar fanii unui artist; cei de pe promenadă nu au favoriți. */
  filtrat: boolean;
}) {
  return (
    <section aria-label="Situația acum" className="grid grid-cols-2 gap-4 lg:grid-cols-4">
      <Cifra
        titlu="În incintă"
        nota={
          <span className="flex flex-wrap gap-x-3">
            <span className="flex items-center gap-1.5">
              <i className="size-2 rounded-full bg-bilet" /> <Numar valoare={p.bilet} /> cu bilet
            </span>
            {!p.filtrat && (
              <span className="flex items-center gap-1.5">
                <i className="size-2 rounded-full bg-promenada" /> <Numar valoare={p.promenada} /> promenadă
              </span>
            )}
          </span>
        }
      >
        <Numar valoare={p.total} />
      </Cifra>
      <Cifra titlu="Sosesc în 30 min" nota="cu bilet, după ETA">
        <Numar valoare={p.sosesc30} />
      </Cifra>
      <Cifra titlu="Au plecat" nota="în ultima oră">
        <Numar valoare={p.plecatiOra} />
      </Cifra>
      <Cifra titlu="Starea datelor" nota="simulare locală, fără API">
        <span className="flex items-center gap-3">
          <i
            className={cn(
              "size-3 rounded-full",
              p.live ? "bg-foreground motion-safe:animate-pulse" : "bg-muted-foreground",
            )}
          />
          {p.live ? "Live" : "Pauză"}
        </span>
      </Cifra>
    </section>
  );
}
