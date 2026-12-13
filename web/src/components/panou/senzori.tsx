import NumberFlow from "@number-flow/react";
import { FlaskConical, Radio } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { EXPLICATIE_DEDUSE, EXPLICATIE_MINIM } from "@/lib/senzor-real";
import type { RandSenzor } from "@/lib/senzori";

const Cifra = ({ n }: { n: number | undefined }) =>
  n === undefined ? <>–</> : <NumberFlow value={n} locales="ro-RO" transformTiming={{ duration: 450, easing: "ease-out" }} />;

/** Cât de sigură e numărătoarea senzorului real; rândurile se rup sub cifre pe ecranul îngust. */
function Precizie({ p }: { p: NonNullable<RandSenzor["precizie"]> }) {
  return (
    <span className="mt-1 block space-y-0.5 text-xs whitespace-normal text-muted-foreground">
      {p.acum && <span className="block font-medium text-foreground tabular-nums">{p.acum}</span>}
      <span className="block">{p.calibrare}</span>
      {p.deduse && (
        <span className="block" title={EXPLICATIE_DEDUSE}>
          {p.deduse}
          <span className="sr-only">. {EXPLICATIE_DEDUSE}</span>
        </span>
      )}
    </span>
  );
}

function Rand({ r }: { r: RandSenzor }) {
  const ok = r.stare === "ok";
  return (
    <TableRow className="h-11">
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
          {r.precizie?.minim && (
            <Badge variant="secondary" title={EXPLICATIE_MINIM}>
              Numărătoare minimă<span className="sr-only">: {EXPLICATIE_MINIM}</span>
            </Badge>
          )}
        </span>
        {r.personal && <span className="block text-xs text-muted-foreground">intrarea personalului, nu numără vizitatori</span>}
        {ok && r.fara_sens !== undefined && (
          <span className="block text-xs text-muted-foreground">
            {r.fara_sens.toLocaleString("ro-RO")} treceri, fără sensul lor
          </span>
        )}
        {r.precizie && <Precizie p={r.precizie} />}
      </TableCell>
      {ok ? (
        <>
          <TableCell className="text-right text-sm font-medium tabular-nums">
            <Cifra n={r.intrari} />
          </TableCell>
          <TableCell className="text-right text-sm font-medium tabular-nums">
            <Cifra n={r.iesiri} />
          </TableCell>
          <TableCell className="text-right text-sm font-medium tabular-nums">
            <Cifra n={r.ramasi} />
          </TableCell>
        </>
      ) : (
        <TableCell colSpan={3} className="text-center text-muted-foreground">
          {r.stare === "fara-semnal" ? "fără semnal" : "fără citiri în seara asta"}
        </TableCell>
      )}
      <TableCell className="text-right tabular-nums">{r.ultima ?? <span className="text-muted-foreground">–</span>}</TableCell>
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
