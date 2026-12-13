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

/** Cu personalul de pe server, `liberi` lipsește: zona și publicul ei rămân, angajații îi trimite agentul. */
function DePromovat({ p, liberi, onIntreaba }: { p: Promovare; liberi?: number; onIntreaba: () => void }) {
  return (
    <li className="flex flex-col gap-2 rounded-lg border border-foreground/8 bg-foreground/3 p-3.5 @md:col-span-full">
      <h3 className="flex items-center gap-2 font-heading text-base font-semibold">
        <TrendingDown aria-hidden className="size-4 text-promenada" /> {p.nume}
      </h3>
      <p className="font-heading text-2xl">Engagement {schimbare(p.schimbare)}</p>
      <p className="text-xs text-muted-foreground">
        În ultimele 30 de minute, față de ora dinainte. Cam {cuOameni(p.pierduti)} mai puțin decât era de
        așteptat.
      </p>
      {liberi !== undefined && (
        <>
          <p className="text-sm">
            {angajati(p.angajati)} la {p.numeLoc} pot invita oamenii aici.
          </p>
          {liberi > 0 ? (
            <Button size="lg" className="mt-auto h-11 self-start px-4 lg:h-9" onClick={onIntreaba}>
              Întreabă angajații
            </Button>
          ) : (
            <p className="mt-auto text-sm text-muted-foreground">Toți angajații fără zonă fixă sunt ocupați.</p>
          )}
        </>
      )}
    </li>
  );
}

function Misiune({ cerere, acum, onTermina }: { cerere: Cerere; acum?: Engagement; onTermina: () => void }) {
  return (
    <li className="flex flex-col gap-2 rounded-lg border border-foreground/8 bg-foreground/3 p-3.5 @md:col-span-full">
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="flex items-center gap-2 font-heading text-base font-semibold">
          <Megaphone aria-hidden className="size-4 text-primary" /> {cerere.numeZona}
        </h3>
        <p className="text-xs text-muted-foreground">cerere de la {ora(cerere.trimisa)}</p>
      </div>
      <p className="font-heading text-2xl">{angajati(cerere.inchisa?.alesi.length ?? 0)} pe teren</p>
      <p className="text-sm">
        La {cerere.promovare?.numeLoc}, invită oamenii la {cerere.numeZona}.
      </p>
      {acum && (
        <p className="text-xs text-muted-foreground">
          Engagement acum: <span className="text-foreground">{schimbare(acum.schimbare)}</span> față de dinaintea scăderii
        </p>
      )}
      <Button size="lg" variant="secondary" className="mt-auto h-11 self-start px-4 lg:h-9" onClick={onTermina}>
        Încheie misiunea
      </Button>
    </li>
  );
}

export function ZoneDePromovat({
  lista,
  masoara,
  liberi,
  cereri,
  acum,
  onIntreaba,
  onConfirma,
  onAnuleaza,
  onTermina,
  faraPersonal = false,
}: {
  /** `null` cât timp panoul, legat la server, nu are destul istoric ca să măsoare. */
  lista: Promovare[] | null;
  /** Engagement-ul zonei acum, față de nivelul de dinaintea cererii. */
  masoara: (c: Cerere) => Engagement | undefined;
  liberi: number;
  cereri: Cerere[];
  acum: number;
  onIntreaba: (p: Promovare) => void;
  onConfirma: (c: Cerere) => void;
  onAnuleaza: (c: Cerere) => void;
  onTermina: (c: Cerere) => void;
  /**
   * Cu AGENT_UI=1, cât panoul nu știe sigur că e pe rezervă (personalul vine de pe server, se citește sau nu mai vine):
   * nicio cifră de angajați numărată în browser și niciun buton care îi mută. Rămân zonele și publicul lor.
   */
  faraPersonal?: boolean;
}) {
  const deschise = cereri.filter((c) => !c.inchisa);
  const misiuni = cereri.filter(inMisiune);
  const noi = (lista ?? []).filter((p) => ![...deschise, ...misiuni].some((c) => c.zona === p.zona));
  return (
    <Card>
      <CardHeader>
        <CardTitle>Zone de promovat</CardTitle>
        {faraPersonal ? (
          <CardDescription>Unde a scăzut engagement-ul.</CardDescription>
        ) : (
          <CardDescription>Unde a scăzut engagement-ul. Angajați fără zonă fixă, disponibili: {liberi}</CardDescription>
        )}
      </CardHeader>
      <CardContent className="@container flex flex-col gap-2.5">
        {lista === null && (
          <p className="text-base">
            Se măsoară. Engagement-ul compară ultimele 30 de minute cu ora dinainte, deci apare după 90 de minute din
            seară urmărite cu panoul deschis.
          </p>
        )}
        {noi.length + deschise.length + misiuni.length === 0 ? (
          lista !== null && <p className="text-base">Nicio zonă cu acces liber nu a scăzut mult față de ora dinainte.</p>
        ) : (
          <ul className="grid gap-2.5 @md:grid-cols-2">
            {deschise.map((c) => (
              <InAsteptare key={c.id} cerere={c} acum={acum} onConfirma={() => onConfirma(c)} onAnuleaza={() => onAnuleaza(c)} />
            ))}
            {misiuni.map((c) => (
              <Misiune key={c.id} cerere={c} acum={masoara(c)} onTermina={() => onTermina(c)} />
            ))}
            {noi.map((p) => (
              <DePromovat key={p.zona} p={p} liberi={faraPersonal ? undefined : liberi} onIntreaba={() => onIntreaba(p)} />
            ))}
          </ul>
        )}
        {faraPersonal && <p className="text-sm text-muted-foreground">Angajații îi trimite agentul.</p>}
      </CardContent>
    </Card>
  );
}
