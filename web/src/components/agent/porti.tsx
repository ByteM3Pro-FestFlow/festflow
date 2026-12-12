import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { textCifra } from "@/lib/agent/text";
import type { PoartaPersonal } from "@/lib/agent/tipuri";

export type PropsPorti = {
  porti: PoartaPersonal[];
  oraSerii: string;
};

const SURSE: Record<PoartaPersonal["sursa"], string> = {
  zone_apropiere: "din zonele de lângă poartă",
  impartire: "din împărțirea sosirilor pe porți",
};

const angajati = (n: number | null) => (n === null ? "–" : n.toLocaleString("ro-RO"));

/** Personalul fiecărei porți față de câți vizitatori sosesc acolo în următoarele 15 minute. */
export function CarduriPorti({ porti }: PropsPorti) {
  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle>Porți</CardTitle>
      </CardHeader>
      <CardContent>
        {porti.length === 0 ? (
          <p className="text-sm text-muted-foreground">Nicio poartă cu personal în seara asta.</p>
        ) : (
          <ul className="grid gap-3 sm:grid-cols-3">
            {porti.map((p) => (
              <li key={p.id} className="flex flex-col gap-1 rounded-md bg-foreground/5 p-3 text-sm">
                <span className="font-medium">{p.nume}</span>
                <span>
                  Sosesc în 15 minute: <span className="font-medium tabular-nums">{textCifra(p.sosescIn15)}</span>
                </span>
                <span>
                  Angajați: <span className="font-medium tabular-nums">{angajati(p.prezenti)}</span> din {angajati(p.necesari)} necesari
                </span>
                <span className="text-xs text-muted-foreground">
                  Estimare {SURSE[p.sursa]}, la {p.laOra}
                  {p.invechit && `; date vechi de ${Math.round(p.vechimeSec / 60)} min`}
                </span>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
