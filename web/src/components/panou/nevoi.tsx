import { ArrowRight, CircleCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { type Cerere, situatie } from "@/lib/cereri";
import { nivel } from "@/lib/incarcare";
import type { Nevoie } from "@/lib/personal";
import { ora } from "@/lib/program";
import { plural } from "@/lib/romana";
import { cn } from "@/lib/utils";

const procent = (x: number) => `${Math.round(x * 100)}%`;

/**
 * Eticheta de lângă titlu (blocul acesta și tabelul zonelor) când, cu AGENT_UI=1, personalul nu vine de pe server și
 * panoul îl calculează singur (`lib/personal.ts`): fără server, sau cu un server care nu are încă tabloul operațional.
 */
export const ETICHETA_LOCAL = "Calcul local, fără server";
export const ETICHETA_PANOU = "Calcul în panou: serverul nu trimite încă personalul";

/** Titlul unui card, cu eticheta de mai sus lângă el când există; fără ea, titlul simplu, ca înainte. */
export function TitluCuEticheta({ children, eticheta }: { children: React.ReactNode; eticheta?: string }) {
  if (!eticheta) return <CardTitle>{children}</CardTitle>;
  return (
    <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-1">
      <CardTitle>{children}</CardTitle>
      <span className="rounded-full bg-foreground/8 px-2 py-0.5 text-xs text-muted-foreground">{eticheta}</span>
    </div>
  );
}
/** „1 angajat”, „2 angajați”, „20 de angajați”: aceeași regulă ca în blocul de pe server (`lib/romana.ts`). */
export const angajati = (n: number) => plural(n, "angajat", "angajați");

/** Primele nume, ca o zonă cu mulți angajați să nu umple cardul. */
const nume = (alesi: { nume: string }[]) =>
  alesi.slice(0, 4).map((r) => r.nume).join(", ") + (alesi.length > 4 ? ` și încă ${alesi.length - 4}` : "");

function Zona({ nevoie, onIntreaba }: { nevoie: Nevoie; onIntreaba: () => void }) {
  const { zona, prezenti, lipsa, mutari, neacoperit } = nevoie;
  const n = nivel(Math.max(zona.incarcare ?? 0, zona.incarcareOra ?? 0));
  return (
    <li className="flex flex-col gap-2.5 rounded-lg border border-foreground/8 bg-foreground/3 p-3.5">
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="flex items-center gap-2 font-heading text-base font-semibold">
          <n.Icon aria-hidden className={cn("size-4", n.text)} /> {zona.nume}
        </h3>
        <p className="text-xs whitespace-nowrap text-muted-foreground">
          ai <span className="text-foreground">{prezenti}</span> din{" "}
          <span className="text-foreground">{zona.necesar}</span>
        </p>
      </div>
      <p className="font-heading text-2xl">Mai trebuie {angajati(lipsa)}</p>
      {zona.incarcare !== null && (
        <p className="flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
          Plină <span className="text-foreground">{procent(zona.incarcare)}</span> acum
          {zona.incarcareOra !== null && (
            <>
              <ArrowRight aria-hidden className="size-3.5" />
              <span className="text-foreground">{procent(zona.incarcareOra)}</span> peste o oră
            </>
          )}
        </p>
      )}
      <ul className="text-xs text-muted-foreground">
        {mutari.map((m) => (
          <li key={m.de}>
            {m.nume} are {m.inPlus} în plus
          </li>
        ))}
        {neacoperit > 0 && (
          <li>
            {neacoperit} din rezervă: nicio {mutari.length > 0 ? "altă " : ""}zonă nu are în plus
          </li>
        )}
      </ul>
      {mutari.length > 0 && (
        <Button size="lg" className="mt-auto h-11 self-start px-4 lg:h-9" onClick={onIntreaba}>
          Întreabă echipa
        </Button>
      )}
    </li>
  );
}

/** O cerere trimisă, cu răspunsurile primite până acum. */
export function InAsteptare({
  cerere,
  acum,
  onConfirma,
  onAnuleaza,
}: {
  cerere: Cerere;
  acum: number;
  onConfirma: () => void;
  onAnuleaza: () => void;
}) {
  const s = situatie(cerere, acum);
  const n = s.alesi.length;
  return (
    <li className="flex flex-col gap-3 rounded-lg border border-primary/28 bg-foreground/3 p-4 inset-shadow-[0_1px_0] inset-shadow-primary/12 @md:col-span-full">
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="flex items-center gap-2 font-heading text-base font-semibold">
          <i aria-hidden className="size-1.5 rounded-full bg-primary motion-safe:animate-pulse" /> {cerere.numeZona}
        </h3>
        <p className="font-mono text-xs text-muted-foreground">Cerere trimisă la {ora(cerere.trimisa)}</p>
      </div>
      <p className="font-heading text-2xl">
        {n} din {s.ceruti} {n === 1 ? "poate" : "pot"} merge
      </p>
      <div className="flex h-[5px] gap-0.5 overflow-hidden rounded-full bg-foreground/8" aria-hidden>
        <i className="bg-lejer transition-[flex-grow] duration-500" style={{ flexGrow: s.pot }} />
        <i className="bg-muted-foreground/45 transition-[flex-grow] duration-500" style={{ flexGrow: s.nuPot }} />
        <i className="transition-[flex-grow] duration-500" style={{ flexGrow: s.intrebati - s.pot - s.nuPot }} />
      </div>
      {cerere.promovare && <p className="text-sm">Stau la {cerere.promovare.numeLoc} și invită oamenii aici.</p>}
      <p className="text-xs text-muted-foreground">
        <span className="font-medium text-foreground">{s.pot}</span> pot,{" "}
        <span className="text-foreground">{s.nuPot}</span> nu pot,{" "}
        <span className="text-foreground">{s.intrebati - s.pot - s.nuPot}</span> nu au răspuns
      </p>
      <ul className="flex flex-col gap-1 text-xs">
        {s.grupuri.map((g) => (
          <li key={g.de}>
            {g.nume}, {g.alesi.length} din {g.cati}
            {g.alesi.length > 0 && <span className="text-muted-foreground">: {nume(g.alesi)}</span>}
          </li>
        ))}
      </ul>
      <div className="mt-auto flex flex-wrap gap-2">
        <Button size="lg" className="h-11 flex-1 px-4 lg:h-9" disabled={n === 0} onClick={onConfirma}>
          {n === 0 ? "Aștept răspunsuri" : `Trimite ${angajati(n)}`}
        </Button>
        <Button size="lg" variant="ghost" className="h-11 px-4 lg:h-9" onClick={onAnuleaza}>
          Anulează
        </Button>
      </div>
    </li>
  );
}

export function Nevoi({
  lista,
  server,
  cereri,
  acum,
  onIntreaba,
  onConfirma,
  onAnuleaza,
  eticheta,
}: {
  lista: Nevoie[];
  /** Serverul nu are prognoză pe zone, deci nevoia e cea de acum. */
  server: boolean;
  cereri: Cerere[];
  acum: number;
  onIntreaba: (n: Nevoie) => void;
  onConfirma: (c: Cerere) => void;
  onAnuleaza: (c: Cerere) => void;
  /** Cu AGENT_UI=1: de ce personalul se calculează în panou (`ETICHETA_LOCAL`, `ETICHETA_PANOU`). */
  eticheta?: string;
}) {
  const deschise = cereri.filter((c) => !c.inchisa);
  // O zonă cu o cerere deschisă apare doar ca cerere, ca echipa să nu fie întrebată de două ori.
  const deRezolvat = lista.filter((n) => !deschise.some((c) => c.zona === n.zona.id));
  return (
    <Card>
      <CardHeader>
        <TitluCuEticheta eticheta={eticheta}>Unde e nevoie de oameni</TitluCuEticheta>
        <CardDescription>{server ? "Pentru câți oameni sunt acum" : "Pentru ora următoare"}, cea mai plină zonă întâi</CardDescription>
      </CardHeader>
      <CardContent className="@container">
        {deRezolvat.length + deschise.length === 0 ? (
          <p className="flex items-center gap-2 text-base">
            <CircleCheck aria-hidden className="size-5 text-muted-foreground" />
            Toate zonele au destui angajați{server ? "" : " pentru ora următoare"}.
          </p>
        ) : (
          <ul className="grid gap-2.5 @md:grid-cols-2">
            {deschise.map((c) => (
              <InAsteptare
                key={c.id}
                cerere={c}
                acum={acum}
                onConfirma={() => onConfirma(c)}
                onAnuleaza={() => onAnuleaza(c)}
              />
            ))}
            {deRezolvat.map((n) => (
              <Zona key={n.zona.id} nevoie={n} onIntreaba={() => onIntreaba(n)} />
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
