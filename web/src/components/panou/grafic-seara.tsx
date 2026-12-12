"use client";

import { memo } from "react";
import { Area, CartesianGrid, ComposedChart, Line, ReferenceLine, XAxis, YAxis } from "recharts";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { type ChartConfig, ChartContainer, ChartTooltip, ChartTooltipContent } from "@/components/ui/chart";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { SEARA_MIN, ora } from "@/lib/program";
import { type PunctCurba, afiseaza } from "@/lib/simulare";

const serii = {
  masurat: { label: "Măsurat", color: "var(--bilet)" },
  corectat: { label: "Corectat cu ETA", color: "var(--bilet)" },
  prezis: { label: "Prezis din preferințe", color: "var(--prezis)" },
} satisfies ChartConfig;

function Semn({ culoare, intrerupt }: { culoare: string; intrerupt?: boolean }) {
  return (
    <svg width="20" height="4" aria-hidden>
      <line x1="0" y1="2" x2="20" y2="2" stroke={culoare} strokeWidth="2" strokeDasharray={intrerupt ? "4 3" : undefined} />
    </svg>
  );
}

export const GraficSeara = memo(function GraficSeara({ puncte, acum, artist }: { puncte: PunctCurba[]; acum: number; artist: { nume: string; start: number } | null }) {
  const varf = puncte
    .filter((p) => p.corectat !== null)
    .reduce<PunctCurba | null>((a, b) => ((b.corectat ?? 0) > (a?.corectat ?? 0) ? b : a), null);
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
          <li className="flex items-center gap-2"><Semn culoare="var(--bilet)" intrerupt /> {serii.corectat.label}</li>
          <li className="flex items-center gap-2"><Semn culoare="var(--prezis)" /> {serii.prezis.label}</li>
        </ul>
        <ChartContainer config={serii} className="aspect-auto h-60 w-full">
          <ComposedChart data={puncte} margin={{ top: 20, right: 12, left: 0, bottom: 0 }}>
            <CartesianGrid vertical={false} />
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
              stroke="var(--foreground)"
              label={artist === null ? { value: "acum", position: "top", fill: "var(--foreground)", fontSize: 12 } : undefined}
            />
            <Line dataKey="prezis" connectNulls stroke="var(--prezis)" strokeWidth={2} dot={false} isAnimationActive={false} />
            <Area dataKey="masurat" stroke="var(--bilet)" strokeWidth={2} fill="var(--bilet)" fillOpacity={0.1} isAnimationActive={false} />
            <Line dataKey="corectat" stroke="var(--bilet)" strokeWidth={2} strokeDasharray="5 4" dot={false} isAnimationActive={false} />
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
            <TableBody className="font-mono tabular-nums">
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
