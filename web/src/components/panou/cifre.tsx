import NumberFlow from "@number-flow/react";
import { Card, CardContent } from "@/components/ui/card";
import { nivel } from "@/lib/incarcare";
import { type Cifra as Valoare, type StareZona, afiseaza } from "@/lib/simulare";
import { cn } from "@/lib/utils";

function Numar({ valoare }: { valoare: Valoare }) {
  // Textele („prea puțini”, „–”) nu au ce anima.
  if (!valoare || valoare < 10) return <>{afiseaza(valoare)}</>;
  return <NumberFlow value={valoare} locales="ro-RO" transformTiming={{ duration: 450, easing: "ease-out" }} />;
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

/** Zona cu cea mai mare încărcare; la fanii unui artist, capacitatea nu are sens, deci zona cu cei mai mulți. */
function ZonaDeVarf({ zone, filtrat }: { zone: StareZona[]; filtrat: boolean }) {
  const cat = (z: StareZona) => (filtrat ? z.oameni : z.incarcare) ?? 0;
  const z = zone.filter((x) => x.capacitate !== null).reduce((a, b) => (cat(b) > cat(a) ? b : a));
  const titlu = filtrat ? "Cei mai mulți fani" : "Cea mai plină zonă";
  if (!z.oameni || z.oameni < 10) return <Cifra titlu={titlu} nota="Încă nu e aproape nimeni în zone">–</Cifra>;
  if (filtrat) return <Cifra titlu={titlu} nota={z.nume}>{afiseaza(z.oameni)}</Cifra>;
  const n = nivel(z.incarcare ?? 0);
  return (
    <Cifra
      titlu={titlu}
      nota={
        <>
          <span className="text-foreground">{z.nume}</span>
          {z.incarcareOra !== null && `, ${Math.round(z.incarcareOra * 100)}% peste o oră`}
        </>
      }
    >
      <span className="flex items-center gap-2">
        <NumberFlow value={Math.round((z.incarcare ?? 0) * 100)} suffix="%" transformTiming={{ duration: 450, easing: "ease-out" }} />
        {n.culoare !== "lejer" && <n.Icon role="img" aria-label={n.nume} className={cn("size-6", n.text)} />}
      </span>
    </Cifra>
  );
}

export function Cifre(p: {
  total: Valoare;
  bilet: Valoare;
  promenada: Valoare;
  sosesc30: Valoare;
  plecatiOra: Valoare;
  zone: StareZona[];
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
      <ZonaDeVarf zone={p.zone} filtrat={p.filtrat} />
    </section>
  );
}
