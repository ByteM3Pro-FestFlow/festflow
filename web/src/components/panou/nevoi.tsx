import { ArrowRight, CircleCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { type Cerere, situatie } from "@/lib/cereri";
import { nivel } from "@/lib/incarcare";
import type { Nevoie } from "@/lib/personal";
import { ora } from "@/lib/program";
import { cn } from "@/lib/utils";

const procent = (x: number) => `${Math.round(x * 100)}%`;
export const angajati = (n: number) => (n === 1 ? "1 angajat" : `${n} angajați`);

/** Primele nume, ca o zonă cu mulți angajați să nu umple cardul. */
const nume = (alesi: { nume: string }[]) =>
  alesi.slice(0, 4).map((r) => r.nume).join(", ") + (alesi.length > 4 ? ` și încă ${alesi.length - 4}` : "");

function Zona({ nevoie, onIntreaba }: { nevoie: Nevoie; onIntreaba: () => void }) {
  const { zona, prezenti, lipsa, mutari, neacoperit } = nevoie;
  const n = nivel(Math.max(zona.incarcare ?? 0, zona.incarcareOra ?? 0));
  return (
    <li className="flex flex-col gap-3 rounded-lg bg-muted/60 p-4">
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="flex items-center gap-2 text-base font-medium">
          <n.Icon aria-hidden className={cn("size-4", n.text)} /> {zona.nume}
        </h3>
        <p className="text-sm text-muted-foreground">
          ai <span className="font-mono text-foreground">{prezenti}</span> din{" "}
          <span className="font-mono text-foreground">{zona.necesar}</span>
        </p>
      </div>
      <p className="text-2xl font-semibold tracking-tight">Mai trebuie {angajati(lipsa)}</p>
      {zona.incarcare !== null && (
        <p className="flex flex-wrap items-center gap-x-2 text-sm text-muted-foreground">
          Plină <span className="font-mono text-foreground">{procent(zona.incarcare)}</span> acum
          {zona.incarcareOra !== null && (
            <>
              <ArrowRight aria-hidden className="size-3.5" />
              <span className="font-mono text-foreground">{procent(zona.incarcareOra)}</span> peste o oră
            </>
          )}
        </p>
      )}
      <ul className="text-sm">
        {mutari.map((m) => (
          <li key={m.de}>
            {m.nume} are <span className="font-mono">{m.inPlus}</span> în plus
          </li>
        ))}
        {neacoperit > 0 && (
          <li>
            <span className="font-mono">{neacoperit}</span> din rezervă: nicio {mutari.length > 0 ? "altă " : ""}zonă nu are în plus
          </li>
        )}
      </ul>
      {mutari.length > 0 && (
        <Button size="lg" className="mt-auto h-11 self-start px-4" onClick={onIntreaba}>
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
    <li className="flex flex-col gap-3 rounded-lg bg-muted/60 p-4 ring-1 ring-primary">
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="text-base font-medium">{cerere.numeZona}</h3>
        <p className="text-sm text-muted-foreground">întrebați la {ora(cerere.trimisa)}</p>
      </div>
      <p className="text-2xl font-semibold tracking-tight">
        {n} din {s.ceruti} {n === 1 ? "poate" : "pot"} merge
      </p>
      {cerere.promovare && <p className="text-sm">Stau la {cerere.promovare.numeLoc} și invită oamenii aici.</p>}
      <p className="text-sm text-muted-foreground">
        <span className="font-mono text-foreground">{s.pot}</span> pot,{" "}
        <span className="font-mono text-foreground">{s.nuPot}</span> nu pot,{" "}
        <span className="font-mono text-foreground">{s.intrebati - s.pot - s.nuPot}</span> nu au răspuns
      </p>
      <ul className="flex flex-col gap-1 text-sm">
        {s.grupuri.map((g) => (
          <li key={g.de}>
            {g.nume}, <span className="font-mono">{g.alesi.length}</span> din <span className="font-mono">{g.cati}</span>
            {g.alesi.length > 0 && <span className="text-muted-foreground">: {nume(g.alesi)}</span>}
          </li>
        ))}
      </ul>
      <div className="mt-auto flex flex-wrap gap-2">
        <Button size="lg" className="h-11 px-4" disabled={n === 0} onClick={onConfirma}>
          {n === 0 ? "Aștept răspunsuri" : `Trimite ${angajati(n)}`}
        </Button>
        <Button size="lg" variant="ghost" className="h-11 px-4" onClick={onAnuleaza}>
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
}: {
  lista: Nevoie[];
  /** Serverul nu are prognoză pe zone, deci nevoia e cea de acum. */
  server: boolean;
  cereri: Cerere[];
  acum: number;
  onIntreaba: (n: Nevoie) => void;
  onConfirma: (c: Cerere) => void;
  onAnuleaza: (c: Cerere) => void;
}) {
  const deschise = cereri.filter((c) => !c.inchisa);
  // O zonă cu o cerere deschisă apare doar ca cerere, ca echipa să nu fie întrebată de două ori.
  const deRezolvat = lista.filter((n) => !deschise.some((c) => c.zona === n.zona.id));
  return (
    <Card>
      <CardHeader>
        <CardTitle>Unde e nevoie de oameni</CardTitle>
        <CardDescription>{server ? "Pentru câți oameni sunt acum" : "Pentru ora următoare"}, cea mai plină zonă întâi</CardDescription>
      </CardHeader>
      <CardContent>
        {deRezolvat.length + deschise.length === 0 ? (
          <p className="flex items-center gap-2 text-base">
            <CircleCheck aria-hidden className="size-5 text-muted-foreground" />
            Toate zonele au destui angajați{server ? "" : " pentru ora următoare"}.
          </p>
        ) : (
          <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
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
