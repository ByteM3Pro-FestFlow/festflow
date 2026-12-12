"use client";

import { memo, useId, useMemo, useState } from "react";
import { ArrowDown, ArrowUp, ArrowUpDown, Ban, Download, Minus, Search, TrendingDown, TrendingUp, TriangleAlert } from "lucide-react";
import { ContinuousTabs } from "@/components/continuous-tabs";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import {
  type Categorie,
  type Grupare,
  PRAG_PIERDERE,
  type RandStand,
  type RandZona,
  type Stand,
  csv,
  durata,
  minuteCsv,
  numar,
  procent,
  procentCsv,
  randuriStanduri,
  tipZona,
} from "@/lib/business";
import { nivel } from "@/lib/incarcare";
import { cn } from "@/lib/utils";

type Sortare<C extends string> = { coloana: C; sens: "asc" | "desc" };

/** Rândurile fără cifră (ascunse sau necunoscute) rămân la coadă, oricare ar fi sensul. */
function sorteaza<R, C extends string>(randuri: R[], s: Sortare<C>, valoare: (r: R, c: C) => number | null | undefined) {
  return [...randuri].sort((a, b) => {
    const [x, y] = [valoare(a, s.coloana), valoare(b, s.coloana)];
    if (x == null || y == null) return x == null ? (y == null ? 0 : 1) : -1;
    return s.sens === "asc" ? x - y : y - x;
  });
}

function Antet<C extends string>({
  coloana,
  sortare,
  onSortare,
  children,
  className,
}: {
  coloana: C;
  sortare: Sortare<C>;
  onSortare: (s: Sortare<C>) => void;
  children: React.ReactNode;
  className?: string;
}) {
  const activ = sortare.coloana === coloana;
  const Semn = !activ ? ArrowUpDown : sortare.sens === "asc" ? ArrowUp : ArrowDown;
  return (
    <TableHead aria-sort={activ ? (sortare.sens === "asc" ? "ascending" : "descending") : "none"} className={cn("text-right", className)}>
      <button
        type="button"
        onClick={() => onSortare({ coloana, sens: activ && sortare.sens === "desc" ? "asc" : "desc" })}
        className={cn(
          "-mr-1.5 inline-flex min-h-9 items-center gap-1 rounded-md px-1.5 text-right whitespace-normal outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring",
          activ && "text-foreground",
        )}
      >
        {children}
        <Semn aria-hidden className={cn("size-3 shrink-0", !activ && "opacity-50")} />
      </button>
    </TableHead>
  );
}

/** Fișierul pleacă din browser, cu BOM, ca Excel să citească diacriticele. */
function descarca(nume: string, continut: string) {
  const url = URL.createObjectURL(new Blob(["﻿", continut], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = nume;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function ButonCsv({ onClick, ce }: { onClick: () => void; ce: string }) {
  return (
    <Button variant="secondary" size="lg" onClick={onClick} aria-label={`Descarcă CSV: ${ce}`} title="Rândurile din vederea de acum, în ordinea de pe ecran">
      <Download aria-hidden /> Descarcă CSV
    </Button>
  );
}

const Glisare = () => <p className="mt-2 text-xs text-muted-foreground lg:hidden">Tabelul are mai multe coloane: glisează-l în lateral.</p>;

const PreaPutini = () => <span className="font-sans text-xs text-muted-foreground">prea puțini</span>;

/** O bară subțire cu procentul ei; lățimea e față de `maxim`. */
function Bara({ parte, maxim, culoare }: { parte: number; maxim: number; culoare: string }) {
  return (
    <span className="mt-1 block h-1 overflow-hidden rounded-full bg-foreground/8" aria-hidden>
      <span className={cn("block h-full rounded-full transition-[width] duration-700", culoare)} style={{ width: `${maxim > 0 ? Math.min(100, (parte / maxim) * 100) : 0}%` }} />
    </span>
  );
}

// ——— Zonele ———

type ColoanaZona = "vizitatori" | "vizite" | "medie" | "parte" | "acum";

const TENDINTE = {
  up: { Icon: TrendingUp, nume: "crește" },
  down: { Icon: TrendingDown, nume: "scade" },
  flat: { Icon: Minus, nume: "stabil" },
};

export const TabelZoneBusiness = memo(function TabelZoneBusiness({
  zone,
  factor,
  vechi,
}: {
  zone: RandZona[];
  /** Oameni pe telefon; `null` când nu se poate ști, iar coloana arată telefoane. */
  factor: number | null;
  vechi: boolean;
}) {
  const [sortare, setSortare] = useState<Sortare<ColoanaZona>>({ coloana: "parte", sens: "desc" });
  const randuri = useMemo(
    () =>
      sorteaza(zone, sortare, (z, c) => {
        if (z.ascuns && c !== "acum") return null;
        if (c === "vizitatori") return factor === null ? z.telefoane : z.vizitatori;
        return z[c];
      }),
    [zone, sortare, factor],
  );
  const maxim = Math.max(0, ...zone.map((z) => z.parte ?? 0));
  const ascunse = zone.filter((z) => z.ascuns).length;

  const laCsv = () =>
    descarca(
      "festflow-zone.csv",
      csv(
        ["Zonă", "Tip", "Cu bilet", factor === null ? "Telefoane cu vizită" : "Vizitatori (estimat)", "Vizite", "Timp mediu (min)", "Timp median (min)", "Parte din timpul publicului (%)", "Oameni acum (estimat)", "Încărcare (%)", "Tendință"],
        randuri.map((z) => {
          const p = z.ascuns ? "prea puțini" : null;
          return [
            z.nume,
            tipZona(z.tip),
            z.bilet ? "da" : "nu",
            p ?? (factor === null ? z.telefoane : z.vizitatori),
            p ?? z.vizite,
            p ?? minuteCsv(z.medie),
            p ?? minuteCsv(z.mediana),
            p ?? procentCsv(z.parte),
            z.acum === null ? "prea puțini" : (z.acum ?? null),
            procentCsv(z.incarcare),
            z.tendinta ? TENDINTE[z.tendinta].nume : null,
          ];
        }),
      ),
    );

  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <h2>Zonele</h2>
        </CardTitle>
        <CardDescription>
          Ce parte din timpul petrecut de public în zone a avut fiecare, de la deschidere până acum. {vechi && <strong className="text-aproape-plin">Cifre vechi: serverul nu mai răspunde.</strong>}
        </CardDescription>
        <CardAction>
          <ButonCsv onClick={laCsv} ce="zonele" />
        </CardAction>
      </CardHeader>
      <CardContent>
        <Table aria-label="Zonele, după partea din timpul publicului">
          <TableHeader>
            <TableRow>
              <TableHead scope="col">Zonă</TableHead>
              <Antet coloana="vizitatori" sortare={sortare} onSortare={setSortare}>
                {factor === null ? "Telefoane cu vizită" : "Vizitatori (estimat)"}
              </Antet>
              <Antet coloana="vizite" sortare={sortare} onSortare={setSortare}>
                Vizite
              </Antet>
              <Antet coloana="medie" sortare={sortare} onSortare={setSortare}>
                Timp mediu
              </Antet>
              <Antet coloana="parte" sortare={sortare} onSortare={setSortare} className="min-w-40">
                Parte din timpul publicului
              </Antet>
              <Antet coloana="acum" sortare={sortare} onSortare={setSortare}>
                Acum în zonă
              </Antet>
              <TableHead scope="col">Față de acum 15 min</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {randuri.map((z) => {
              const t = z.tendinta && TENDINTE[z.tendinta];
              const n = z.incarcare === null ? null : nivel(z.incarcare);
              return (
                <TableRow key={z.id} className="h-13">
                  <TableHead scope="row" className="h-auto min-w-36 py-2 text-sm font-medium whitespace-normal text-foreground">
                    {z.nume}
                    <span className="flex items-center gap-1.5 text-xs font-normal text-muted-foreground">
                      {tipZona(z.tip)}
                      {z.bilet && (
                        <span className="flex items-center gap-1 text-foreground">
                          <i aria-hidden className="size-1.5 rounded-full bg-bilet" /> cu bilet
                        </span>
                      )}
                    </span>
                  </TableHead>
                  <TableCell className="text-right font-medium tabular-nums">
                    {z.ascuns ? <PreaPutini /> : factor === null ? (z.telefoane === null ? "–" : numar(z.telefoane)) : z.vizitatori === null ? "–" : numar(z.vizitatori)}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{z.ascuns ? <PreaPutini /> : z.vizite === null ? "–" : numar(z.vizite)}</TableCell>
                  <TableCell className="text-right tabular-nums">
                    {z.ascuns ? (
                      <PreaPutini />
                    ) : z.medie === null ? (
                      "–"
                    ) : (
                      <>
                        {durata(z.medie)}
                        {z.mediana !== null && <span className="block text-xs text-muted-foreground">mediană {durata(z.mediana)}</span>}
                      </>
                    )}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {z.ascuns ? (
                      <PreaPutini />
                    ) : z.parte === null ? (
                      "–"
                    ) : (
                      <>
                        <span className="font-medium">{(z.parte * 100).toLocaleString("ro-RO", { minimumFractionDigits: 1, maximumFractionDigits: 1 })}%</span>
                        <Bara parte={z.parte} maxim={maxim} culoare={z.bilet ? "bg-bilet" : "bg-promenada"} />
                      </>
                    )}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {z.acum === null ? <PreaPutini /> : z.acum === undefined ? "–" : numar(z.acum)}
                    {n && z.incarcare !== null && (
                      <span className="flex items-center justify-end gap-1 text-xs text-muted-foreground">
                        <n.Icon aria-hidden className={cn("size-3", n.text)} /> {n.nume.toLowerCase()}, {procent(z.incarcare)}
                      </span>
                    )}
                  </TableCell>
                  <TableCell>
                    {t ? (
                      <span className="flex items-center gap-1.5">
                        <t.Icon aria-hidden className="size-3.5 text-muted-foreground" /> {t.nume}
                      </span>
                    ) : (
                      "–"
                    )}
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
        <Glisare />
        <p className="mt-3 text-xs text-muted-foreground">
          Timpul unei zone este numărul de vizite înmulțit cu durata medie a unei vizite; partea ei este acest timp împărțit la suma zonelor cu cifre vizibile.{" "}
          {ascunse > 0
            ? `${ascunse === 1 ? "O zonă are" : `${ascunse} zone au`} vizite de la prea puține telefoane (sub 10) și ${ascunse === 1 ? "rămâne" : "rămân"} în afara totalului.`
            : "Zonele cu vizite de la prea puține telefoane (sub 10) rămân în afara totalului."}{" "}
          {factor === null
            ? "Factorul de scalare nu se poate ști acum, deci coloana arată telefoane, nu oameni."
            : `Vizitatorii sunt estimați: telefoanele cu cel puțin o vizită, înmulțite cu ${factor.toLocaleString("ro-RO", { maximumFractionDigits: 2 })} oameni pe telefon.`}
        </p>
      </CardContent>
    </Card>
  );
});

// ——— Standuri, magazine și activări ———

type ColoanaStand = "opriri" | "opriri30" | "pierduti" | "coada" | "asteptare";

const GRUPARI: { id: Grupare; label: string }[] = [
  { id: "locatie", label: "Pe locație" },
  { id: "brand", label: "Pe brand" },
  { id: "zona", label: "Pe zonă" },
];
const PRIMELE = 15;
const DOAR_OPRIRI = "Aici lumea doar se oprește: nu există o coadă servită, deci nici așteptare sau clienți pierduți.";

const FaraCoada = () => (
  <span title={DOAR_OPRIRI} className="cursor-help text-muted-foreground">
    <span aria-hidden>–</span>
    <span className="sr-only">fără coadă: lumea doar se oprește</span>
  </span>
);

export const TabelStanduri = memo(function TabelStanduri({
  lista,
  categorii,
  numeZona,
  vechi,
}: {
  lista: Stand[];
  categorii: Categorie[];
  numeZona: (id: string) => string;
  vechi: boolean;
}) {
  const [categorie, setCategorie] = useState<string | null>(null);
  const [grupare, setGrupare] = useState<Grupare>("locatie");
  const [cautare, setCautare] = useState("");
  const [sortare, setSortare] = useState<Sortare<ColoanaStand>>({ coloana: "opriri", sens: "desc" });
  const [toate, setToate] = useState(false);
  const idCautare = useId();

  // O categorie care dispare din simulator nu lasă tabelul gol.
  const aleasa = categorie !== null && categorii.some((k) => k.id === categorie) ? categorie : null;
  const randuri = useMemo(() => {
    const numeCategorie = (id: string) => categorii.find((k) => k.id === id)?.nume ?? id;
    return sorteaza(randuriStanduri(lista, grupare, aleasa, cautare, numeZona, numeCategorie), sortare, (r, c) => r[c]);
  }, [lista, categorii, grupare, aleasa, cautare, sortare, numeZona]);
  const maxim = Math.max(0, ...randuri.map((r) => r.opriri));
  const vizibile = toate ? randuri : randuri.slice(0, PRIMELE);
  const ce = grupare === "locatie" ? ["locație", "locații"] : grupare === "brand" ? ["brand", "branduri"] : ["zonă", "zone"];

  const laCsv = () =>
    descarca(
      `festflow-standuri-${grupare}.csv`,
      csv(
        [grupare === "locatie" ? "Locație" : grupare === "brand" ? "Brand" : "Zonă", "Detalii", "Locații", "Deschise", "Opriri în seara asta", "Opriri în ultimele 30 min", "Pierduți la coadă", "Rata de pierdere (%)", "Coadă acum", "Așteptare acum (min)"],
        randuri.map((r) => [r.nume, r.detaliu, r.locatii, r.deschise, r.opriri, r.opriri30, r.pierduti, procentCsv(r.rata), r.coada, minuteCsv(r.asteptare)]),
      ),
    );

  const pastila = (activ: boolean) =>
    cn(
      "min-h-10 rounded-full border px-3 text-xs font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring sm:min-h-8",
      activ ? "border-transparent bg-foreground text-background" : "border-foreground/8 bg-card/80 text-muted-foreground hover:text-foreground",
    );

  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <h2>Standuri, magazine și activări</h2>
        </CardTitle>
        <CardDescription>
          Câți oameni s-au oprit la fiecare și câți au plecat de la coadă din cauza așteptării. {vechi && <strong className="text-aproape-plin">Cifre vechi: simulatorul nu mai răspunde.</strong>}
        </CardDescription>
        <CardAction>
          <ButonCsv onClick={laCsv} ce="standurile" />
        </CardAction>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <div role="group" aria-label="Categorie" className="flex flex-wrap gap-1.5">
          <button type="button" aria-pressed={aleasa === null} onClick={() => setCategorie(null)} className={pastila(aleasa === null)}>
            Toate <span className="tabular-nums opacity-70">{lista.length}</span>
          </button>
          {categorii.map((k) => (
            <button key={k.id} type="button" aria-pressed={aleasa === k.id} onClick={() => setCategorie(k.id)} className={pastila(aleasa === k.id)}>
              {k.nume} <span className="tabular-nums opacity-70">{k.senzori}</span>
            </button>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <ContinuousTabs label="Grupare" tabs={GRUPARI} active={grupare} onChange={(g) => setGrupare(g as Grupare)} />
          <label htmlFor={idCautare} className="relative min-w-44 flex-1 sm:max-w-72">
            <span className="sr-only">Caută după nume, brand sau zonă</span>
            <Search aria-hidden className="pointer-events-none absolute top-1/2 left-3 size-3.5 -translate-y-1/2 text-muted-foreground" />
            <input
              id={idCautare}
              type="search"
              value={cautare}
              onChange={(e) => setCautare(e.target.value)}
              placeholder="Caută după nume, brand sau zonă"
              className="h-11 w-full rounded-full border border-foreground/8 bg-foreground/3 pr-3 pl-8.5 text-[16px] outline-none placeholder:text-muted-foreground focus-visible:border-primary focus-visible:ring-3 focus-visible:ring-ring/25 sm:h-9 sm:text-sm"
            />
          </label>
          <p role="status" className="text-xs text-muted-foreground tabular-nums sm:ml-auto">
            {randuri.length === 1 ? `1 ${ce[0]}` : `${numar(randuri.length)} ${randuri.length >= 20 ? "de " : ""}${ce[1]}`}
          </p>
        </div>
        {randuri.length === 0 ? (
          <p className="py-8 text-center text-sm text-muted-foreground">Nimic nu se potrivește cu filtrul ales. Șterge căutarea sau alege „Toate”.</p>
        ) : (
          <div>
            <Table aria-label="Standuri, magazine și activări">
              <TableHeader>
                <TableRow>
                  <TableHead scope="col">{grupare === "locatie" ? "Locație" : grupare === "brand" ? "Brand" : "Zonă"}</TableHead>
                  <Antet coloana="opriri" sortare={sortare} onSortare={setSortare} className="min-w-32">
                    Opriri în seara asta
                  </Antet>
                  <Antet coloana="opriri30" sortare={sortare} onSortare={setSortare}>
                    Ultimele 30 min
                  </Antet>
                  <Antet coloana="pierduti" sortare={sortare} onSortare={setSortare}>
                    Pierduți la coadă
                  </Antet>
                  <Antet coloana="coada" sortare={sortare} onSortare={setSortare}>
                    Coadă acum
                  </Antet>
                  <Antet coloana="asteptare" sortare={sortare} onSortare={setSortare}>
                    Așteptare acum
                  </Antet>
                  <TableHead scope="col">Stare</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {vizibile.map((r) => (
                  <RandulStandului key={r.cheie} r={r} maxim={maxim} grupat={grupare !== "locatie"} />
                ))}
              </TableBody>
            </Table>
            <Glisare />
            {randuri.length > PRIMELE && (
              <Button variant="ghost" size="lg" className="mt-3" aria-expanded={toate} onClick={() => setToate((t) => !t)}>
                {toate ? `Arată doar primele ${PRIMELE}` : `Arată toate (${numar(randuri.length)})`}
              </Button>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
});

const RandulStandului = memo(function RandulStandului({ r, maxim, grupat }: { r: RandStand; maxim: number; grupat: boolean }) {
  const pierde = r.rata !== null && r.rata >= PRAG_PIERDERE;
  const inchis = r.deschise === 0;
  return (
    <TableRow className="h-13">
      <TableHead scope="row" className="h-auto max-w-56 min-w-36 py-2 text-sm font-medium whitespace-normal text-foreground">
        {r.nume}
        <span className="block text-xs font-normal text-muted-foreground">
          {grupat && `${r.locatii === 1 ? "o locație" : `${r.locatii} locații`}${r.detaliu ? " · " : ""}`}
          {r.detaliu}
        </span>
        {pierde && (
          <span className="mt-0.5 flex items-center gap-1 text-xs font-medium text-plin">
            <TriangleAlert aria-hidden className="size-3 shrink-0" /> pierde clienți la coadă
          </span>
        )}
      </TableHead>
      <TableCell className="text-right tabular-nums">
        <span className="font-medium">{numar(r.opriri)}</span>
        <Bara parte={r.opriri} maxim={maxim} culoare="bg-primary" />
      </TableCell>
      <TableCell className="text-right tabular-nums">{numar(r.opriri30)}</TableCell>
      <TableCell className="text-right tabular-nums">
        {r.pierduti === null ? (
          <FaraCoada />
        ) : (
          <>
            {numar(r.pierduti)}
            {r.pierduti > 0 && r.rata !== null && (
              <span className={cn("block text-xs", pierde ? "font-medium text-plin" : "text-muted-foreground")}>{procent(r.rata)} din sosiri</span>
            )}
          </>
        )}
      </TableCell>
      <TableCell className="text-right tabular-nums">{numar(r.coada)}</TableCell>
      <TableCell className="text-right tabular-nums">{r.asteptare === null ? <FaraCoada /> : r.asteptare === 0 ? "fără" : durata(r.asteptare)}</TableCell>
      <TableCell>
        {inchis ? (
          <span className="flex items-center gap-1.5 font-medium text-aproape-plin">
            <Ban aria-hidden className="size-3.5" /> {grupat && r.locatii > 1 ? "toate închise" : "închis"}
          </span>
        ) : r.deschise < r.locatii ? (
          <span className="text-aproape-plin">
            {r.deschise} din {r.locatii} deschise
          </span>
        ) : (
          <span className="text-muted-foreground">{grupat && r.locatii > 1 ? "toate deschise" : "deschis"}</span>
        )}
      </TableCell>
    </TableRow>
  );
});
