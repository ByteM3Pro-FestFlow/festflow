"use client";

import { useCallback, useMemo, useState } from "react";
import { MotionConfig } from "motion/react";
import { FlaskConical, Pause, Play, RotateCcw, X } from "lucide-react";
import { ContinuousTabs } from "@/components/continuous-tabs";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Slider } from "@/components/ui/slider";
import { type Cerere, cerePromovare, confirma, creeazaCerere, mobiliLiberi, rezervati, termina } from "@/lib/cereri";
import { dePromovat, engagement } from "@/lib/engagement";
import type { ZonaId } from "@/lib/harta";
import { nevoi } from "@/lib/personal";
import { ARTISTI, SEARA_MIN, ora } from "@/lib/program";
import { TELEFOANE, cifre, curbe, starePorti, stareZone, telefoaneleFanilor } from "@/lib/simulare";
import { reiaDemo, schimba, schimbaCeasul, useDemo } from "@/lib/stare-demo";
import { cn } from "@/lib/utils";
import { Artisti } from "./artisti";
import { Cifre } from "./cifre";
import { GraficSeara } from "./grafic-seara";
import { Harta } from "./harta";
import { Nevoi } from "./nevoi";
import { ZoneDePromovat } from "./promovare";
import { Sondaj } from "./sondaj";
import { TabelZone } from "./tabel-zone";

export type Rol = "admin" | "user";

// Viteza: minute din seară pe secundă reală.
const VITEZE = [
  { id: "1", label: "1×" },
  { id: "3", label: "3×" },
  { id: "6", label: "6×" },
];

const inlocuieste = (cereri: Cerere[], noua: Cerere) => cereri.map((c) => (c.id === noua.id ? noua : c));

export function Panou({ rol }: { rol: Rol }) {
  const { timp, acum, live, ceas, personal, cereri } = useDemo();
  const [artist, setArtist] = useState<number | null>(null);
  const alege = useCallback((i: number) => setArtist((a) => (a === i ? null : i)), []);
  const [zonaAleasa, setZonaAleasa] = useState<ZonaId | null>(null);
  const admin = rol === "admin";

  const fani = useMemo(() => telefoaneleFanilor(artist), [artist]);
  const situatieAcum = useMemo(() => cifre(fani, timp), [fani, timp]);
  const puncte = useMemo(() => curbe(fani, timp), [fani, timp]);
  const zone = useMemo(() => stareZone(fani, timp), [fani, timp]);
  const porti = useMemo(() => starePorti(fani, timp), [fani, timp]);
  // Personalul se calculează mereu din tot publicul, nu doar din fanii artistului ales.
  const toateZonele = useMemo(() => (fani === TELEFOANE ? zone : stareZone(TELEFOANE, timp)), [fani, zone, timp]);

  const masurate = useMemo(() => engagement(TELEFOANE, timp), [timp]);

  const laConfirmare = ({ id }: Cerere) =>
    schimba((s) => {
      const c = s.cereri.find((x) => x.id === id);
      if (!c || c.inchisa) return {};
      const gata = confirma(c, s.personal, Date.now());
      return { personal: gata.personal, cereri: inlocuieste(s.cereri, gata.cerere) };
    });
  const laAnulare = ({ id }: Cerere) =>
    schimba((s) => ({
      cereri: s.cereri.map((c) => (c.id === id && !c.inchisa ? { ...c, inchisa: { anulata: true, alesi: [] } } : c)),
    }));

  return (
    <MotionConfig reducedMotion="user">
      <main className="mx-auto flex max-w-[1600px] flex-col gap-4 p-4 lg:p-6">
        <header className="flex flex-wrap items-center gap-x-2 gap-y-3 sm:gap-x-6">
          <h1 className="mr-auto text-xl font-semibold tracking-tight">
            FestFlow <span className="font-normal text-muted-foreground">{admin ? "Admin" : "Angajat"}</span>
          </h1>
          <Badge variant="outline" className="h-7 gap-1.5 px-2.5 text-xs sm:px-3 sm:text-sm">
            <FlaskConical aria-hidden /> Date simulate
            <span className="flex items-center gap-1.5 border-l pl-2 text-muted-foreground" title="Simulare locală, fără API">
              <i className={cn("size-2 rounded-full", live ? "bg-foreground motion-safe:animate-pulse" : "bg-muted-foreground")} />
              {live ? "Live" : "Pauză"}
            </span>
          </Badge>
          <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto sm:gap-3">
            {admin && (
              <Button
                variant="secondary"
                size="icon-lg"
                className="size-11 rounded-full"
                aria-label={live ? "Pauză" : "Pornește seara"}
                onClick={() =>
                  schimbaCeasul((minut) => (minut >= SEARA_MIN ? { baza: 0, ruleaza: true } : { ruleaza: !live }))
                }
              >
                {live ? <Pause /> : <Play />}
              </Button>
            )}
            {admin && (
              <ContinuousTabs
                label="Viteza de derulare"
                tabs={VITEZE}
                active={String(ceas.viteza)}
                onChange={(v) => schimbaCeasul(() => ({ viteza: Number(v) }))}
              />
            )}
            <time className="ml-auto font-mono text-2xl font-medium tracking-tight tabular-nums sm:ml-3 sm:text-4xl">{ora(timp)}</time>
            {admin && (
              <Button variant="ghost" size="icon-lg" className="size-11 rounded-full" aria-label="Reia demo-ul de la început" title="Reia demo-ul de la început" onClick={reiaDemo}>
                <RotateCcw />
              </Button>
            )}
          </div>
          {admin && (
            <div className="flex w-full items-center gap-3 font-mono text-xs text-muted-foreground">
              <span>{ora(0)}</span>
              <Slider
                aria-label="Ora din seară"
                value={timp}
                min={0}
                max={SEARA_MIN}
                step={5}
                onValueChange={(v) => schimbaCeasul(() => ({ baza: Array.isArray(v) ? v[0] : v }))}
                className="flex-1 py-2"
              />
              <span>{ora(SEARA_MIN)}</span>
            </div>
          )}
        </header>

        {!admin && <Sondaj cereri={cereri} />}

        {artist !== null && (
          <div className="flex flex-wrap items-center gap-3 rounded-lg bg-bilet/15 px-4 py-2 text-sm">
            <span>
              Vezi doar fanii <strong>{ARTISTI[artist].nume}</strong>: cifrele, graficul și zonele îi numără numai pe ei.
            </span>
            <Button variant="ghost" size="lg" className="ml-auto" onClick={() => setArtist(null)}>
              <X /> Arată pe toți
            </Button>
          </div>
        )}

        <Cifre {...situatieAcum} zone={zone} filtrat={artist !== null} />

        {admin && (
          <Nevoi
            lista={nevoi(toateZonele, personal, rezervati(cereri))}
            cereri={cereri.filter((c) => !c.promovare)}
            acum={acum}
            onIntreaba={(n) =>
              schimba((s) => ({ cereri: [...s.cereri, creeazaCerere(n, s.personal, timp, Date.now())] }))
            }
            onConfirma={laConfirmare}
            onAnuleaza={laAnulare}
          />
        )}

        {admin && (
          <ZoneDePromovat
            lista={dePromovat(masurate, toateZonele)}
            masoara={(c) => engagement(TELEFOANE, timp, c.trimisa).find((e) => e.zona === c.zona)}
            liberi={mobiliLiberi(personal, cereri)}
            cereri={cereri.filter((c) => c.promovare)}
            acum={acum}
            onIntreaba={(p) =>
              schimba((s) => {
                const liberi = mobiliLiberi(s.personal, s.cereri);
                return liberi === 0 ? {} : { cereri: [...s.cereri, cerePromovare(p, liberi, timp, Date.now())] };
              })
            }
            onConfirma={laConfirmare}
            onAnuleaza={laAnulare}
            onTermina={({ id }) =>
              schimba((s) => {
                const c = s.cereri.find((x) => x.id === id);
                if (!c) return {};
                const gata = termina(c, s.personal);
                return { personal: gata.personal, cereri: inlocuieste(s.cereri, gata.cerere) };
              })
            }
          />
        )}

        <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
          <div className="flex min-w-0 flex-col gap-4">
            <Harta
              zone={zone}
              porti={porti}
              telefoane={fani}
              filtrat={artist !== null}
              ales={zonaAleasa}
              onAlege={(z) => setZonaAleasa((a) => (a === z ? null : z))}
            />
            <TabelZone
              zone={zone}
              ales={zonaAleasa}
              filtrat={artist !== null}
              editabil={admin}
              personal={personal}
              onPersonal={(zona, cati) => schimba((s) => ({ personal: { ...s.personal, [zona]: cati } }))}
            />
          </div>
          <div className="flex min-w-0 flex-col gap-4">
            <GraficSeara puncte={puncte} acum={timp} artist={artist} />
            <Artisti timp={timp} ales={artist} onAlege={alege} />
          </div>
        </div>
      </main>
    </MotionConfig>
  );
}
