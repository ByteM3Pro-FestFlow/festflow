"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import NumberFlow from "@number-flow/react";
import { FlaskConical, Lightbulb } from "lucide-react";
import { Cifra } from "@/components/panou/cifre";
import { Marca, Vederi } from "@/components/vederi";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  type Business,
  type Categorie,
  type ParteStanduri,
  type ParteZone,
  deStiut,
  durata,
  factorScalare,
  numar,
  procent,
  randuriZone,
  rataPierdere,
  timpMediuInZone,
} from "@/lib/business";
import { PROMENADA, ZONE } from "@/lib/harta";
import { cn } from "@/lib/utils";
import { TabelStanduri, TabelZoneBusiness } from "./tabele";

const LA_CATE = 5000;

type Stare = {
  /** Ultima parte bună din fiecare sursă; `null` până la primul răspuns. */
  zone: ParteZone | null;
  standuri: ParteStanduri | null;
  /** Partea de pe ecran e mai veche decât ultima citire: sursa ei nu a mai răspuns. */
  zoneVechi: boolean;
  standuriVechi: boolean;
  /** Ultima citire a căzut cu totul. */
  cazut: boolean;
  /** Ora ultimei citiri reușite. */
  citit: number | null;
};

/** Citește `/api/server/business` la 5 secunde. La o citire căzută rămân ultimele cifre bune, marcate ca vechi. */
function useBusiness() {
  const [s, setS] = useState<Stare>({ zone: null, standuri: null, zoneVechi: false, standuriVechi: false, cazut: false, citit: null });
  const ultimul = useRef("");

  useEffect(() => {
    let inchis = false;
    let ceas: ReturnType<typeof setTimeout>;
    const citeste = async () => {
      let text: string | null = null;
      try {
        const r = await fetch("/api/server/business", { signal: AbortSignal.timeout(8000) });
        if (r.ok) text = await r.text();
      } catch {
        // Tratat mai jos, ca o cădere.
      }
      if (inchis) return;
      let nou: Business | null = null;
      try {
        nou = text === null ? null : (JSON.parse(text) as Business);
      } catch {
        nou = null;
      }
      if (!nou) {
        ultimul.current = "";
        setS((v) => (v.cazut ? v : { ...v, cazut: true }));
      } else if (text !== ultimul.current) {
        // Un răspuns identic cu cel dinainte nu redesenează nimic.
        ultimul.current = text ?? "";
        const { zone, standuri } = nou;
        setS((v) => {
          const pastreazaZone = zone.stare !== "ok" && v.zone?.stare === "ok";
          const pastreazaStanduri = standuri.stare === "fara-simulator" && v.standuri?.stare === "ok";
          return {
            zone: pastreazaZone ? v.zone : zone,
            standuri: pastreazaStanduri ? v.standuri : standuri,
            zoneVechi: pastreazaZone,
            standuriVechi: pastreazaStanduri,
            cazut: false,
            citit: Date.now(),
          };
        });
      } else setS((v) => (v.cazut ? { ...v, cazut: false } : v));
      ceas = setTimeout(citeste, LA_CATE);
    };
    citeste();
    return () => {
      inchis = true;
      clearTimeout(ceas);
    };
  }, []);

  return s;
}

const oraSerii = (moment: string) =>
  new Date(moment).toLocaleTimeString("ro-RO", { timeZone: "Europe/Bucharest", hour: "2-digit", minute: "2-digit" });

const LUMINI = {
  incinta: "[--lumina:var(--bilet)]",
  timp: "[--lumina:var(--promenada)]",
  opriri: "[--lumina:var(--primary)]",
  pierduti: "[--lumina:var(--plin)]",
  asteptare: "[--lumina:var(--aproape-plin)]",
};

const Numar = ({ n }: { n: number }) => <NumberFlow value={n} locales="ro-RO" transformTiming={{ duration: 450, easing: "ease-out" }} />;

function Gol({ children }: { children: React.ReactNode }) {
  return <p className="rounded-lg border border-dashed border-foreground/12 px-4 py-8 text-center text-sm text-muted-foreground">{children}</p>;
}

function Sectiune({ titlu, children }: { titlu: string; children: React.ReactNode }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <h2>{titlu}</h2>
        </CardTitle>
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  );
}

function CardCategorie({ k, total }: { k: Categorie; total: number }) {
  const rata = k.mod === "queue" ? rataPierdere(k.pierduti, k.opriri) : null;
  return (
    <li className="flex flex-col gap-2 rounded-lg border border-foreground/8 bg-foreground/3 p-3">
      <h3 className="flex items-baseline justify-between gap-2 text-sm font-medium">
        {k.nume}
        <span className="text-xs font-normal text-muted-foreground">
          {k.senzori === 1 ? "o locație" : `${numar(k.senzori)} ${k.senzori >= 20 ? "de " : ""}locații`}
        </span>
      </h3>
      <p className="font-heading text-2xl tabular-nums">
        {numar(k.opriri)} <span className="font-sans text-xs text-muted-foreground">opriri</span>
      </p>
      <dl className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-1 text-xs text-muted-foreground [&_dd]:text-right [&_dd]:text-foreground [&_dd]:tabular-nums">
        <dt>Din toate opririle</dt>
        <dd>{total > 0 ? procent(k.opriri / total) : "–"}</dd>
        <dt>Pierduți la coadă</dt>
        <dd>{k.mod === "queue" ? `${numar(k.pierduti)}${rata === null ? "" : ` (${procent(rata)})`}` : "–"}</dd>
        <dt>Cea mai lungă așteptare din seară</dt>
        <dd>{k.mod === "queue" ? (k.asteptareMaxima > 0 ? durata(k.asteptareMaxima) : "fără") : "–"}</dd>
      </dl>
      {k.mod === "interest" && <p className="text-xs text-muted-foreground">Aici lumea doar se oprește, fără coadă.</p>}
    </li>
  );
}

export function PaginaBusiness() {
  const { zone, standuri, zoneVechi, standuriVechi, cazut, citit } = useBusiness();
  const incarca = zone === null || standuri === null;
  const z = zone?.stare === "ok" ? zone : null;
  const st = standuri?.stare === "ok" ? standuri : null;

  const numeZona = useCallback((id: string) => (id === PROMENADA ? "Promenadă" : (ZONE.find((x) => x.id === id)?.nume ?? id)), []);
  const randuri = useMemo(() => (z ? randuriZone(z.dwell, z.occupancy) : []), [z]);
  const factor = useMemo(() => factorScalare(z?.occupancy ?? null), [z]);
  const timpMediu = useMemo(() => timpMediuInZone(randuri), [randuri]);
  const fraze = useMemo(() => deStiut(randuri, st, numeZona), [randuri, st, numeZona]);

  // Clienții de la cozi: doar categoriile cu o coadă servită; la activări și atracții lumea doar se oprește.
  const cozi = useMemo(() => {
    const k = (st?.categorii ?? []).filter((x) => x.mod === "queue");
    const pierduti = k.reduce((n, x) => n + x.pierduti, 0);
    return { pierduti, rata: rataPierdere(pierduti, k.reduce((n, x) => n + x.opriri, 0)) };
  }, [st]);
  const opriri30 = st?.categorii.reduce((n, k) => n + k.opriri30, 0) ?? 0;
  const lunga = st?.ceaMaiLunga && st.ceaMaiLunga.secunde > 0 ? st.ceaMaiLunga : null;
  const standLung = lunga && st?.lista.find((s) => s.id === lunga.id);

  const inauntru = z?.occupancy?.inside.total;
  const acum = z?.clock?.now ?? z?.occupancy?.as_of;
  const ora = acum ? oraSerii(acum) : (st?.ora ?? null);
  const merge = !cazut && (z?.clock ? z.clock.running : (st?.ruleaza ?? false));
  // Standurile vin mereu din simulator; zonele spun singure dacă sunt simulate.
  const simulate = st !== null || standuri?.stare === "fara-senzori" || z?.occupancy?.simulated !== false;
  const faraVizite = z !== null && z.dwell !== null && randuri.every((r) => !r.ascuns && !r.vizite);
  const faraOpriri = st !== null && st.opriri === 0 && st.pierduti === 0;

  return (
    <>
      <header className="relative z-20 border-b border-foreground/8 bg-background/78 backdrop-blur-[22px] backdrop-saturate-150 lg:sticky lg:top-0">
        <div className="mx-auto flex max-w-[1460px] flex-wrap items-center gap-x-2 gap-y-2.5 px-4 pt-3 pb-2.5 sm:gap-x-3 lg:px-5.5">
          <Marca />
          <Vederi aici="/business" />
          <Badge variant="outline" className="mr-auto h-8 gap-1.5 px-3">
            {simulate ? (
              <>
                <FlaskConical aria-hidden /> Date simulate
              </>
            ) : (
              "Date reale"
            )}
            <span role="status" className="flex items-center gap-1.5 border-l pl-2 text-muted-foreground">
              <i className={cn("size-1.5 rounded-full", merge ? "bg-lejer motion-safe:animate-pulse" : "bg-aproape-plin")} />
              {incarca ? "Se încarcă" : cazut ? "Fără legătură" : merge ? "Live" : "Pauză"}
            </span>
          </Badge>
          {ora && (
            <time className="ml-auto px-1 font-mono text-xl font-medium tracking-tight" title="Ora din seară">
              {ora}
            </time>
          )}
          <p className="w-full text-sm text-muted-foreground">De la deschidere până acum</p>
        </div>
      </header>
      <main className="mx-auto flex max-w-[1460px] flex-col gap-4 p-4 pb-9 lg:px-5.5 lg:pt-4.5">
        {(cazut || zoneVechi || standuriVechi) && citit !== null && (
          <p role="status" className="rounded-lg border border-aproape-plin/30 bg-aproape-plin/10 px-4 py-2 text-sm">
            {cazut ? "Panoul nu mai primește date" : zoneVechi && standuriVechi ? "Serverul și simulatorul nu mai răspund" : zoneVechi ? "Serverul nu mai răspunde" : "Simulatorul nu mai răspunde"}:{" "}
            {cazut || (zoneVechi && standuriVechi) ? "cifrele" : zoneVechi ? "cifrele zonelor" : "cifrele standurilor"} sunt vechi, de la{" "}
            {new Date(citit).toLocaleTimeString("ro-RO")}.
          </p>
        )}
        {incarca ? (
          <p className="py-16 text-center text-sm text-muted-foreground" role="status">
            {cazut ? "Panoul nu răspunde. Se încearcă din nou la 5 secunde." : "Se încarcă cifrele…"}
          </p>
        ) : (
          <>
            <section aria-label="Seara în cifre" className="grid grid-cols-2 gap-3 lg:grid-cols-5">
              <div className="col-span-2 grid lg:col-span-1">
                <Cifra
                  lumina={LUMINI.incinta}
                  titlu="În incintă acum"
                  nota={
                    !z
                      ? "serverul nu răspunde"
                      : !inauntru
                        ? "serverul nu dă cifra"
                        : inauntru.hidden
                          ? "sub 10 telefoane, deci cifra rămâne ascunsă"
                          : `estimat, din ${numar(inauntru.devices ?? 0)} telefoane cu aplicația`
                  }
                >
                  {!inauntru ? "–" : inauntru.hidden ? "prea puțini" : inauntru.people === undefined ? "–" : <Numar n={inauntru.people} />}
                </Cifra>
              </div>
              <Cifra
                lumina={LUMINI.timp}
                titlu="Timp mediu într-o zonă"
                nota={!z ? "serverul nu răspunde" : timpMediu ? `la o vizită; ${numar(timpMediu.vizite)} vizite în ${timpMediu.zone} zone` : "încă nu există vizite măsurate"}
              >
                {timpMediu ? durata(timpMediu.secunde) : "–"}
              </Cifra>
              <Cifra lumina={LUMINI.opriri} titlu="Opriri la standuri în seara asta" nota={st ? `în ultimele 30 min: ${numar(opriri30)}` : "simulatorul nu dă standuri"}>
                {st ? <Numar n={st.opriri} /> : "–"}
              </Cifra>
              <Cifra
                lumina={LUMINI.pierduti}
                titlu="Clienți pierduți la cozi"
                nota={!st ? "simulatorul nu dă standuri" : cozi.rata === null ? "încă nu a stat nimeni la coadă" : `${procent(cozi.rata)} din cei care s-au așezat la o coadă`}
              >
                {st ? <Numar n={cozi.pierduti} /> : "–"}
              </Cifra>
              <Cifra
                lumina={LUMINI.asteptare}
                titlu="Cea mai lungă așteptare acum"
                nota={
                  !st ? (
                    "simulatorul nu dă standuri"
                  ) : lunga ? (
                    <span className="text-foreground">{standLung ? `${standLung.nume}, ${numeZona(standLung.zona)}` : lunga.id}</span>
                  ) : (
                    "nicio coadă acum"
                  )
                }
              >
                {lunga ? durata(lunga.secunde) : "–"}
              </Cifra>
            </section>

            <Card>
              <CardHeader>
                <CardTitle>
                  <h2 className="flex items-center gap-2">
                    <Lightbulb aria-hidden className="size-4 text-primary" /> Ce merită știut
                  </h2>
                </CardTitle>
                <CardDescription>Scoase din cifrele de mai jos, după reguli fixe; fiecare vine cu cifra ei.</CardDescription>
              </CardHeader>
              <CardContent>
                {fraze.length === 0 ? (
                  <Gol>Încă sunt prea puține date pentru o concluzie. Primele apar după ce se adună vizite în zone și opriri la standuri.</Gol>
                ) : (
                  <ol className="grid gap-2 lg:grid-cols-2">
                    {fraze.map((f, i) => (
                      <li key={i} className="flex gap-3 rounded-lg border border-foreground/8 bg-foreground/3 px-3.5 py-3 text-sm">
                        <span aria-hidden className="font-mono text-xs text-muted-foreground">
                          {i + 1}
                        </span>
                        {f}
                      </li>
                    ))}
                  </ol>
                )}
              </CardContent>
            </Card>

            {!z ? (
              <Sectiune titlu="Zonele">
                <Gol>Serverul nu răspunde, deci nu există cifre pe zone. Pagina încearcă din nou la 5 secunde.</Gol>
              </Sectiune>
            ) : randuri.length === 0 ? (
              <Sectiune titlu="Zonele">
                <Gol>Serverul nu are nicio zonă pentru această seară.</Gol>
              </Sectiune>
            ) : (
              <>
                {(faraVizite || z.dwell === null) && (
                  <p className="-mb-1 text-sm text-muted-foreground" role="note">
                    {z.dwell === null
                      ? "Serverul nu dă acum timpul petrecut în zone: tabelul arată doar câți oameni sunt în fiecare."
                      : z.clock?.running
                        ? "Seara abia a început: serverul nu are încă nicio vizită în zone."
                        : "Nicio seară în desfășurare: încă nu există vizite în zone."}
                  </p>
                )}
                <TabelZoneBusiness zone={randuri} factor={factor} vechi={zoneVechi} />
              </>
            )}

            {st ? (
              <>
                {faraOpriri && (
                  <p className="-mb-1 text-sm text-muted-foreground" role="note">
                    Nicio seară în desfășurare în simulator: standurile nu au încă opriri.
                  </p>
                )}
                <TabelStanduri lista={st.lista} categorii={st.categorii} numeZona={numeZona} vechi={standuriVechi} />
                <Card>
                  <CardHeader>
                    <CardTitle>
                      <h2>Pe categorii</h2>
                    </CardTitle>
                    <CardDescription>Toată seara, pe fiecare fel de loc.</CardDescription>
                  </CardHeader>
                  <CardContent>
                    <ul className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
                      {st.categorii.map((k) => (
                        <CardCategorie key={k.id} k={k} total={st.opriri} />
                      ))}
                    </ul>
                  </CardContent>
                </Card>
              </>
            ) : (
              <Sectiune titlu="Standuri, magazine și activări">
                <Gol>
                  {standuri.stare === "fara-senzori"
                    ? "Simulatorul rulează fără senzori de coadă, deci nu există cifre pe standuri."
                    : "Simulatorul nu răspunde, deci nu există cifre pe standuri. Pagina încearcă din nou la 5 secunde."}
                </Gol>
              </Sectiune>
            )}

            <p className="text-xs text-muted-foreground">
              Zonele sunt măsurate pe telefoanele care au aplicația și au acceptat localizarea, apoi extrapolate la tot publicul; orice cifră care se sprijină pe mai puțin de
              10 telefoane apare ca „prea puțini” și nu intră în totaluri. Standurile, magazinele și activările sunt numărate de senzorii virtuali de coadă ai simulatorului:
              sunt adevărul din simulare, nu o măsurătoare pe telefoane, iar pagina arată doar totaluri, niciodată o persoană.
            </p>
          </>
        )}
      </main>
    </>
  );
}
