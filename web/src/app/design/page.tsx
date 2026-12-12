import type { Metadata } from "next";
import { FlaskConical } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { nivel } from "@/lib/incarcare";
import { cn } from "@/lib/utils";
import tokens from "../../../../design/tokens.json";

export const metadata: Metadata = { title: "Sistem de design | FestFlow" };

const PUBLIC = ["ticket", "promenade", "staff", "forecast"];
const INCARCARE = ["loadLow", "loadHigh", "loadFull"];
const EXEMPLE: Record<string, string> = {
  figure: "23.820",
  title: "Mai trebuie 3 angajați",
  heading: "Unde e nevoie de oameni",
  lead: "Muzeul Planetelor",
  body: "Pentru ora următoare, cea mai plină zonă întâi",
  label: "treceri numărate în ultimele 5 min",
};

function Mostra({ nume }: { nume: string }) {
  const c = tokens.color[nume as keyof typeof tokens.color];
  return (
    <li className="flex items-center gap-3">
      <span className="flex shrink-0 overflow-hidden rounded-md ring-1 ring-input" aria-hidden>
        <i className="size-10" style={{ background: c.dark }} />
        <i className="size-10" style={{ background: c.light }} />
      </span>
      <span className="min-w-0">
        <span className="block font-medium">{c.use}</span>
        <span className="block text-xs text-muted-foreground">
          {nume}, {c.dark} pe întunecat, {c.light} pe deschis
        </span>
      </span>
    </li>
  );
}

function Culori({ titlu, nota, lista }: { titlu: string; nota: string; lista: string[] }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>{titlu}</CardTitle>
        <CardDescription>{nota}</CardDescription>
      </CardHeader>
      <CardContent>
        <ul className="flex flex-col gap-3">
          {lista.map((n) => (
            <Mostra key={n} nume={n} />
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}

export default function Page() {
  return (
    <main className="mx-auto flex max-w-6xl flex-col gap-4 p-4 lg:p-6">
      <header className="border-b pt-4 pb-6">
        <h1 className="font-heading text-4xl font-semibold">Sistem de design</h1>
        <p className="mt-2 max-w-prose text-base text-muted-foreground">
          Culorile, literele și cuvintele comune panoului, aplicației de iPhone și simulatorului. Sursa este design/tokens.json.
        </p>
      </header>

      <div className="grid items-start gap-4 md:grid-cols-2 lg:grid-cols-3">
        <Culori titlu="Public" nota="Cine e omul din cifră. Aceeași culoare pe hartă, în grafice și în aplicație." lista={PUBLIC} />
        <Culori titlu="Încărcare" nota="Doar pentru cât de plină e o zonă, mereu cu pictogramă sau procent." lista={INCARCARE} />
        <Culori
          titlu="Interfață"
          nota="Fundaluri, text și acțiuni."
          lista={Object.keys(tokens.color).filter((n) => !PUBLIC.includes(n) && !INCARCARE.includes(n))}
        />
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Tipografie</CardTitle>
          <CardDescription>
            {tokens.type.families.display} la titluri și cifre mari, {tokens.type.families.text} la restul textului și {tokens.type.families.label} la ore și la etichetele de pe hartă.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <ul className="divide-y">
            {Object.entries(tokens.type.roles).map(([n, r]) => (
              <li key={n} className="grid items-baseline gap-x-6 gap-y-1 py-4 md:grid-cols-[minmax(0,1fr)_16rem_8rem]">
                <span
                  style={{
                    fontFamily: `var(--font-${r.family})`,
                    fontSize: r.size,
                    lineHeight: `${r.line}px`,
                    fontWeight: r.weight,
                    letterSpacing: `${r.tracking}em`,
                  }}
                >
                  {EXEMPLE[n]}
                </span>
                <span className="text-muted-foreground">{r.use}</span>
                <span className="text-xs text-muted-foreground">
                  {n}, {r.size}/{r.line}, {r.weight}
                  <br />
                  iOS: {r.ios}
                </span>
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>

      <div className="grid items-start gap-4 lg:grid-cols-[2fr_3fr]">
        <Card>
          <CardHeader>
            <CardTitle>Piese comune</CardTitle>
            <CardDescription>O singură acțiune principală pe card; pe telefon zona de apăsare are cel puțin 44 px.</CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-5">
            <div className="flex flex-wrap gap-2">
              <Button size="lg" className="h-11 px-4 lg:h-9">Întreabă echipa</Button>
              <Button size="lg" variant="secondary" className="h-11 px-4 lg:h-9">Încheie misiunea</Button>
              <Button size="lg" variant="ghost" className="h-11 px-4 lg:h-9">Anulează</Button>
            </div>
            <Badge variant="outline" className="h-8 gap-1.5 px-3">
              <FlaskConical aria-hidden /> Date simulate
            </Badge>
            <div>
              <p className="text-xs text-muted-foreground">Cea mai plină zonă</p>
              <p className="font-heading text-4xl">88%</p>
              <p className="text-muted-foreground">Berăria Nibiru</p>
            </div>
            <div className="h-1 max-w-60 overflow-hidden rounded-full bg-foreground/8" aria-hidden>
              <i className="block h-full w-3/5 rounded-full bg-bilet" />
            </div>
            <ul className="flex flex-wrap gap-x-5 gap-y-2">
              {[0.45, 0.88, 1.08].map((x) => {
                const n = nivel(x);
                return (
                  <li key={x} className="flex items-center gap-1.5">
                    <n.Icon aria-hidden className={cn("size-4", n.text)} /> {n.nume} {Math.round(x * 100)}%
                  </li>
                );
              })}
            </ul>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Cuvinte</CardTitle>
            <CardDescription>Același lucru are același nume peste tot.</CardDescription>
          </CardHeader>
          <CardContent>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Spunem</TableHead>
                  <TableHead>Când</TableHead>
                  <TableHead>Nu spunem</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {tokens.words.map((w) => (
                  <TableRow key={w.term}>
                    <TableCell className="font-medium">{w.term}</TableCell>
                    <TableCell className="min-w-48 whitespace-normal">{w.use}</TableCell>
                    <TableCell className="whitespace-normal text-muted-foreground">{w.avoid}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      </div>
    </main>
  );
}
