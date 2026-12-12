"use client";

import { memo } from "react";
import { Area, CartesianGrid, ComposedChart, Line, ReferenceDot, ReferenceLine, XAxis, YAxis } from "recharts";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { type ChartConfig, ChartContainer, ChartTooltip, ChartTooltipContent } from "@/components/ui/chart";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { SEARA_MIN, ora } from "@/lib/program";
import { type PunctCurba, afiseaza } from "@/lib/simulare";

const serii = {
  masurat: { label: "Măsurat", color: "var(--bilet)" },
  corectat: { label: "Corectat cu ETA", color: "var(--corectat)" },
  prezis: { label: "Prezis din preferințe", color: "var(--prezis)" },
} satisfies ChartConfig;

function Semn({ culoare, intrerupt }: { culoare: string; intrerupt?: boolean }) {
  return (
    <svg width="20" height="4" aria-hidden>
      <line x1="0" y1="2" x2="20" y2="2" stroke={culoare} strokeWidth="2" strokeDasharray={intrerupt ? "4 3" : undefined} />
    </svg>
  );
}

/** Eticheta liniei de acum, cu cifra din acel moment. Recharts îi dă poziția liniei. */
function Acum({ viewBox, valoare }: { viewBox?: { x?: number; y?: number }; valoare: number | null }) {
  const text = valoare === null ? "acum" : `acum • ${afiseaza(valoare)}`;
  const lat = text.length * 6.1 + 18;
  return (
    <g transform={`translate(${(viewBox?.x ?? 0) - lat / 2}, ${(viewBox?.y ?? 0) - 23})`}>
      <rect width={lat} height="19" rx="9.5" fill="var(--card)" stroke="var(--primary)" strokeOpacity={0.55} />
      <text x={lat / 2} y="13" textAnchor="middle" fontSize="10" className="font-mono" fill="var(--primary)">{text}</text>
    </g>
  );
}

export const GraficSeara = memo(function GraficSeara({ puncte, acum, artist }: { puncte: PunctCurba[]; acum: number; artist: { nume: string; start: number } | null }) {
  const varf = puncte
    .filter((p) => p.corectat !== null)
    .reduce<PunctCurba | null>((a, b) => ((b.corectat ?? 0) > (a?.corectat ?? 0) ? b : a), null);
  const masuratAcum = puncte.find((p) => p.min === acum)?.masurat ?? null;
  const peOra = puncte.filter((p) => p.min % 60 === 0);

  return (
    <Card>
      <CardHeader>
        <CardTitle>Publicul cu bilet de-a lungul serii</CardTitle>
        <CardDescription>
          {puncte.length === 0
            ? "Serverul nu dă încă prognoza serii"
            : varf && varf.min > acum
            ? `Vârful care urmează: ${afiseaza(varf.corectat ?? 0)} de oameni, la ${ora(varf.min)}`
            : "Vârful serii a trecut; incinta se golește"}
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
          <li className="flex items-center gap-2"><Semn culoare="var(--bilet)" /> {serii.masurat.label}</li>
          <li className="flex items-center gap-2"><Semn culoare="var(--corectat)" intrerupt /> {serii.corectat.label}</li>
          <li className="flex items-center gap-2"><Semn culoare="var(--prezis)" /> {serii.prezis.label}</li>
        </ul>
        <ChartContainer config={serii} className="aspect-auto h-60 w-full">
          <ComposedChart data={puncte} margin={{ top: 26, right: 12, left: 0, bottom: 0 }}>
            <defs>
              <linearGradient id="umplere-public" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0" stopColor="var(--bilet)" stopOpacity={0.3} />
                <stop offset="0.55" stopColor="var(--ff-glow)" stopOpacity={0.1} />
                <stop offset="1" stopColor="var(--ff-glow)" stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid vertical={false} strokeDasharray="2 5" />
            <XAxis
              dataKey="min"
              type="number"
              domain={[0, SEARA_MIN]}
              ticks={[0, 120, 240, 360, 480, 600, 720]}
              tickFormatter={ora}
              tickLine={false}
              axisLine={false}
            />
            <YAxis width={52} tickCount={5} tickLine={false} axisLine={false} tickFormatter={(v: number) => v.toLocaleString("ro-RO")} />
            <ChartTooltip
              isAnimationActive={false}
              content={<ChartTooltipContent indicator="line" labelFormatter={(_, p) => ora(p?.[0]?.payload?.min ?? 0)} />}
            />
            {artist !== null && (
              <ReferenceLine
                x={artist.start}
                stroke="var(--muted-foreground)"
                strokeDasharray="6 4"
                label={{ value: artist.nume, position: "top", fill: "var(--muted-foreground)", fontSize: 12 }}
              />
            )}
            <ReferenceLine
              x={acum}
              stroke="var(--primary)"
              strokeOpacity={0.65}
              strokeDasharray="3 3"
              label={artist === null ? <Acum valoare={masuratAcum} /> : undefined}
            />
            <Line type="monotone" dataKey="prezis" connectNulls stroke="var(--prezis)" strokeWidth={1.3} dot={false} isAnimationActive={false} />
            <Area type="monotone" dataKey="masurat" stroke="var(--bilet)" strokeWidth={2} fill="url(#umplere-public)" fillOpacity={1} isAnimationActive={false} />
            <Line type="monotone" dataKey="corectat" stroke="var(--corectat)" strokeWidth={1.75} strokeDasharray="4 4" dot={false} isAnimationActive={false} />
            {masuratAcum !== null && (
              <>
                <ReferenceDot x={acum} y={masuratAcum} r={8} fill="var(--bilet)" fillOpacity={0.22} stroke="none" />
                <ReferenceDot x={acum} y={masuratAcum} r={3.6} fill="var(--foreground)" stroke="var(--bilet)" strokeWidth={2} />
              </>
            )}
          </ComposedChart>
        </ChartContainer>
        <details className="text-sm">
          <summary className="cursor-pointer py-1 text-muted-foreground">Vezi ca tabel</summary>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Ora</TableHead>
                <TableHead className="text-right">Prezis</TableHead>
                <TableHead className="text-right">Corectat</TableHead>
                <TableHead className="text-right">Măsurat</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {peOra.map((p) => (
                <TableRow key={p.min}>
                  <TableCell>{ora(p.min)}</TableCell>
                  {[p.prezis, p.corectat, p.masurat].map((v, i) => (
                    <TableCell key={i} className="text-right">{v === null ? "–" : afiseaza(v)}</TableCell>
                  ))}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </details>
      </CardContent>
    </Card>
  );
});
