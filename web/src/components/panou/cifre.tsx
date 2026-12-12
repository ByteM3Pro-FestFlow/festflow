import NumberFlow from "@number-flow/react";
import { Card, CardContent } from "@/components/ui/card";
import { nivel } from "@/lib/incarcare";
import { type Cifra as Valoare, type StareZona, afiseaza } from "@/lib/simulare";
import { cn } from "@/lib/utils";
import { Inel, Tendinta } from "./mici";

const LUMINI = {
  incinta: "[--lumina:var(--bilet)]",
  sosesc: "[--lumina:var(--promenada)]",
  plecati: "[--lumina:var(--ff-glow)]",
  zona: "[--lumina:var(--aproape-plin)]",
};
const procent = (x: number) => `${x * 100}%`;

function Numar({ valoare }: { valoare: Valoare }) {
  // Textele („prea puțini”, „–”) nu au ce anima.
  if (!valoare || valoare < 10) return <>{afiseaza(valoare)}</>;
  return <NumberFlow value={valoare} locales="ro-RO" transformTiming={{ duration: 450, easing: "ease-out" }} />;
}

/** Cardul unei cifre mari; îl folosește și pagina de business, ca cifrele să arate la fel peste tot. */
export function Cifra({
  titlu,
  children,
  nota,
  lumina,
  desen,
}: {
  titlu: string;
  children: React.ReactNode;
  nota: React.ReactNode;
  /** Clasa care dă culoarea liniei de sus. */
  lumina: string;
  /** Curba sau inelul din dreapta cifrei. */
  desen?: React.ReactNode;
}) {
  return (
    <Card className={cn("lumina transition duration-200 hover:-translate-y-px hover:ring-foreground/15", lumina)}>
      <CardContent className="flex h-full flex-col justify-between gap-2.5">
        <h2 className="text-xs text-muted-foreground">{titlu}</h2>
        <div className="flex items-center justify-between gap-2">
          <p className="font-heading text-3xl xl:text-4xl">{children}</p>
          {desen}
        </div>
        <div className="text-xs text-muted-foreground">{nota}</div>
      </CardContent>
    </Card>
  );
}

/** Zona cu cea mai mare încărcare; la fanii unui artist, capacitatea nu are sens, deci zona cu cei mai mulți. */
function ZonaDeVarf({ zone, filtrat }: { zone: StareZona[]; filtrat: boolean }) {
  const cat = (z: StareZona) => (filtrat ? z.oameni : z.incarcare) ?? 0;
  const z = zone.filter((x) => x.capacitate !== null).reduce((a, b) => (cat(b) > cat(a) ? b : a));
  const titlu = filtrat ? "Cei mai mulți fani" : "Cea mai plină zonă";
  if (!z.oameni || z.oameni < 10) return <Cifra lumina={LUMINI.zona} titlu={titlu} nota="Încă nu e aproape nimeni în zone">–</Cifra>;
  if (filtrat) return <Cifra lumina={LUMINI.zona} titlu={titlu} nota={z.nume}>{afiseaza(z.oameni)}</Cifra>;
  const n = nivel(z.incarcare ?? 0);
  return (
    <Cifra
      lumina={LUMINI.zona}
      titlu={titlu}
      desen={<Inel parte={z.incarcare ?? 0} className={n.text} />}
      nota={
        <>
          <span className="text-foreground">{z.nume}</span>
          {z.incarcareOra !== null && `, ${Math.round(z.incarcareOra * 100)}% peste o oră`}
        </>
      }
    >
      <span className="flex items-center gap-2">
        <NumberFlow value={Math.round((z.incarcare ?? 0) * 100)} suffix="%" transformTiming={{ duration: 450, easing: "ease-out" }} />
        {n.culoare !== "lejer" && <n.Icon role="img" aria-label={n.nume} className={cn("size-5", n.text)} />}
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
  /** Sosirile și plecările din ultimele două ore, pentru curbele mici; lipsesc când cifrele vin de pe server. */
  istoric?: { sosesc30: number; plecatiOra: number }[];
  zone: StareZona[];
  /** Doar fanii unui artist; cei de pe promenadă nu au favoriți. */
  filtrat: boolean;
}) {
  return (
    <section aria-label="Situația acum" className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <Cifra
        lumina={LUMINI.incinta}
        titlu="În incintă"
        nota={
          <>
          {!!p.total && !!p.bilet && !!p.promenada && (
            <span className="mb-2 flex h-1 gap-0.5 overflow-hidden rounded-full" aria-hidden>
              <i className="block h-full rounded-full bg-bilet transition-[width] duration-700" style={{ width: procent(p.bilet / p.total) }} />
              <i className="block h-full flex-1 rounded-full bg-promenada" />
            </span>
          )}
          <span className="flex flex-wrap justify-between gap-x-3">
            <span className="flex items-center gap-1.5">
              <i className="size-1.5 rounded-full bg-bilet" /> <span className="font-medium text-foreground"><Numar valoare={p.bilet} /></span> cu bilet
            </span>
            {!p.filtrat && (
              <span className="flex items-center gap-1.5">
                <i className="size-1.5 rounded-full bg-promenada" /> <span className="font-medium text-foreground"><Numar valoare={p.promenada} /></span> promenadă
              </span>
            )}
          </span>
          </>
        }
      >
        <Numar valoare={p.total} />
      </Cifra>
      <Cifra lumina={LUMINI.sosesc} desen={p.istoric && <Tendinta valori={p.istoric.map((x) => x.sosesc30)} culoare="var(--promenada)" />} titlu="Sosesc în 30 min" nota="cu bilet, după ETA">
        <Numar valoare={p.sosesc30} />
      </Cifra>
      <Cifra lumina={LUMINI.plecati} desen={p.istoric && <Tendinta valori={p.istoric.map((x) => x.plecatiOra)} culoare="var(--ff-glow)" />} titlu="Au plecat" nota="în ultima oră">
        <Numar valoare={p.plecatiOra} />
      </Cifra>
      <ZonaDeVarf zone={p.zone} filtrat={p.filtrat} />
    </section>
  );
}
