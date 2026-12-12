import NumberFlow from "@number-flow/react";
import { FlaskConical, Radio } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { RandSenzor } from "@/lib/senzori";

const Cifra = ({ n }: { n: number | undefined }) =>
  n === undefined ? <>–</> : <NumberFlow value={n} locales="ro-RO" transformTiming={{ duration: 450, easing: "ease-out" }} />;

function Rand({ r }: { r: RandSenzor }) {
  const ok = r.stare === "ok";
  return (
    <TableRow className="h-13">
      <TableCell>
        <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="font-medium">{r.nume}</span>
          {r.real ? (
            <Badge className="gap-1">
              <Radio aria-hidden /> Real
            </Badge>
          ) : (
            <Badge variant="outline" className="gap-1">
              <FlaskConical aria-hidden /> Simulat
            </Badge>
          )}
        </span>
        {r.personal && <span className="block text-xs text-muted-foreground">intrarea personalului, nu numără vizitatori</span>}
        {ok && r.fara_sens !== undefined && (
          <span className="block text-xs text-muted-foreground">
            {r.fara_sens.toLocaleString("ro-RO")} treceri, fără sensul lor
          </span>
        )}
      </TableCell>
      {ok ? (
        <>
          <TableCell className="text-right font-mono text-base tabular-nums">
            <Cifra n={r.intrari} />
          </TableCell>
          <TableCell className="text-right font-mono text-base tabular-nums">
            <Cifra n={r.iesiri} />
          </TableCell>
          <TableCell className="text-right font-mono text-base tabular-nums">
            <Cifra n={r.ramasi} />
          </TableCell>
        </>
      ) : (
        <TableCell colSpan={3} className="text-right text-muted-foreground">
          {r.stare === "fara-semnal" ? "fără semnal" : "fără citiri în seara asta"}
        </TableCell>
      )}
      <TableCell className="text-right font-mono tabular-nums">{r.ultima ?? <span className="font-sans text-muted-foreground">–</span>}</TableCell>
    </TableRow>
  );
}

/** Senzorii de la intrări, cu cel real primul. `null` cât panoul rulează simularea din browser, fără server. */
export function Senzori({ lista }: { lista: RandSenzor[] | null }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Senzori la intrări</CardTitle>
        <CardDescription>
          Treceri numărate de senzori, exact: nu se ascund sub 10. Rămași = intrări − ieșiri. Ora ultimei citiri e pe ceasul serii.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {lista === null ? (
          <p className="text-sm text-muted-foreground">
            Serverul nu are o seară pornită, iar simularea din browser nu are senzori: nicio cifră nu e inventată. Senzorii apar când panoul se leagă de server.
          </p>
        ) : lista.length === 0 ? (
          <p className="text-sm text-muted-foreground">Serverul nu a dat încă niciun senzor.</p>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Senzor</TableHead>
                <TableHead className="text-right">Intrări</TableHead>
                <TableHead className="text-right">Ieșiri</TableHead>
                <TableHead className="text-right">Rămași</TableHead>
                <TableHead className="text-right whitespace-normal">Ultima citire</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {lista.map((r) => (
                <Rand key={r.id} r={r} />
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}
