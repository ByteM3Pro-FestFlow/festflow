import { Megaphone, TrendingDown } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { type Cerere, inMisiune } from "@/lib/cereri";
import type { Engagement, Promovare } from "@/lib/engagement";
import { ora } from "@/lib/program";
import { InAsteptare, angajati } from "./nevoi";

/** În română, „de” lipsește după numerele terminate în 01–19: 210 oameni, dar 540 de oameni. */
const cuOameni = (n: number) =>
  `${n.toLocaleString("ro-RO")} ${n % 100 > 0 && n % 100 < 20 ? "oameni" : "de oameni"}`;

const schimbare = (x: number) => `${x > 0 ? "+" : "−"}${Math.abs(Math.round(x * 100))}%`;

function DePromovat({ p, liberi, onIntreaba }: { p: Promovare; liberi: number; onIntreaba: () => void }) {
  return (
    <li className="flex flex-col gap-3 rounded-lg bg-muted/60 p-4">
      <h3 className="flex items-center gap-2 text-base font-medium">
        <TrendingDown aria-hidden className="size-4" /> {p.nume}
      </h3>
      <p className="text-2xl font-semibold tracking-tight">Engagement {schimbare(p.schimbare)}</p>
      <p className="text-sm text-muted-foreground">
        În ultimele 30 de minute, față de ora dinainte. Cam {cuOameni(p.pierduti)} mai puțin decât era de
        așteptat.
      </p>
      <p className="text-sm">
        {angajati(p.angajati)} la {p.numeLoc} pot invita oamenii aici.
      </p>
      {liberi > 0 ? (
        <Button size="lg" className="mt-auto h-11 self-start px-4" onClick={onIntreaba}>
          Întreabă angajații
        </Button>
      ) : (
        <p className="mt-auto text-sm text-muted-foreground">Toți angajații fără zonă fixă sunt ocupați.</p>
      )}
    </li>
  );
}

function Misiune({ cerere, acum, onTermina }: { cerere: Cerere; acum?: Engagement; onTermina: () => void }) {
  return (
    <li className="flex flex-col gap-3 rounded-lg bg-muted/60 p-4">
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="flex items-center gap-2 text-base font-medium">
          <Megaphone aria-hidden className="size-4 text-primary" /> {cerere.numeZona}
        </h3>
        <p className="text-sm text-muted-foreground">cerere de la {ora(cerere.trimisa)}</p>
      </div>
      <p className="text-2xl font-semibold tracking-tight">{angajati(cerere.inchisa?.alesi.length ?? 0)} pe teren</p>
      <p className="text-sm">
        La {cerere.promovare?.numeLoc}, invită oamenii la {cerere.numeZona}.
      </p>
      {acum && (
        <p className="text-sm text-muted-foreground">
          Engagement acum: <span className="font-mono text-foreground">{schimbare(acum.schimbare)}</span> față de dinaintea scăderii
        </p>
      )}
      <Button size="lg" variant="secondary" className="mt-auto h-11 self-start px-4" onClick={onTermina}>
        Încheie misiunea
      </Button>
    </li>
  );
}

export function ZoneDePromovat({
  lista,
  masoara,
  liberi,
  server,
  cereri,
  acum,
  onIntreaba,
  onConfirma,
  onAnuleaza,
  onTermina,
}: {
  lista: Promovare[];
  /** Engagement-ul zonei acum, față de nivelul de dinaintea cererii. */
  masoara: (c: Cerere) => Engagement | undefined;
  liberi: number;
  /** Restul panoului e legat la server, dar engagement-ul nu există încă acolo. */
  server: boolean;
  cereri: Cerere[];
  acum: number;
  onIntreaba: (p: Promovare) => void;
  onConfirma: (c: Cerere) => void;
  onAnuleaza: (c: Cerere) => void;
  onTermina: (c: Cerere) => void;
}) {
  const deschise = cereri.filter((c) => !c.inchisa);
  const misiuni = cereri.filter(inMisiune);
  const noi = lista.filter((p) => ![...deschise, ...misiuni].some((c) => c.zona === p.zona));
  return (
    <Card>
      <CardHeader>
        <CardTitle>Zone de promovat</CardTitle>
        <CardDescription>Unde a scăzut engagement-ul. Angajați fără zonă fixă, disponibili: {liberi}{server && ". Cardul acesta e încă simulat în browser."}</CardDescription>
      </CardHeader>
      <CardContent>
        {noi.length + deschise.length + misiuni.length === 0 ? (
          <p className="text-base">Nicio zonă cu acces liber nu a scăzut mult față de ora dinainte.</p>
        ) : (
          <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {deschise.map((c) => (
              <InAsteptare key={c.id} cerere={c} acum={acum} onConfirma={() => onConfirma(c)} onAnuleaza={() => onAnuleaza(c)} />
            ))}
            {misiuni.map((c) => (
              <Misiune key={c.id} cerere={c} acum={masoara(c)} onTermina={() => onTermina(c)} />
            ))}
            {noi.map((p) => (
              <DePromovat key={p.zona} p={p} liberi={liberi} onIntreaba={() => onIntreaba(p)} />
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
