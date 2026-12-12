"use client";

import { useCallback, useMemo, useState } from "react";
import { MotionConfig } from "motion/react";
import { FlaskConical, Pause, Play, RotateCcw, Server, X } from "lucide-react";
import { ContinuousTabs } from "@/components/continuous-tabs";
import { HartaLive } from "@/components/live/harta-live";
import { SeIntampla } from "@/components/live/pagina-live";
import { Marca, Vederi } from "@/components/vederi";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Slider } from "@/components/ui/slider";
import { type Cerere, cerePromovare, confirma, creeazaCerere, mobiliLiberi, rezervati, termina } from "@/lib/cereri";
import { cuLoc, dePromovat, engagement } from "@/lib/engagement";
import { dePromovatServer, engagementServer } from "@/lib/engagement-server";
import { dinServer } from "@/lib/date-server";
import type { ZonaId } from "@/lib/harta";
import { type Estimare, type Ocupare, type PunctLive, useLive, useMarionete } from "@/lib/live";
import { nevoi } from "@/lib/personal";
import { ARTISTI, SEARA_MIN, ora } from "@/lib/program";
import { type Cifra, type StareZona, TELEFOANE, cifre, curbe, puncteHarta, stareArtist, stareZone, telefoaneleFanilor } from "@/lib/simulare";
import { reiaDemo, reiaEchipa, schimba, schimbaCeasul, useDemo } from "@/lib/stare-demo";
import { useIstoric } from "@/lib/use-istoric";
import { useServer } from "@/lib/use-server";
import { cn } from "@/lib/utils";
import { Artisti } from "./artisti";
import { Cifre } from "./cifre";
import { GraficSeara } from "./grafic-seara";
import { CENTRE } from "./harta";
import { Nevoi } from "./nevoi";
import { Silueta } from "./mici";
import { Senzori } from "./senzori";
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

const estimare = (n: Cifra): Estimare => (typeof n === "number" ? { hidden: false, people: n } : { hidden: true });
const parti = (total: Cifra, bilet: Cifra = null, promenada: Cifra = null) => ({
  total: estimare(total),
  ticket: estimare(bilet),
  promenade: estimare(promenada),
});

/** Simularea locală, în forma ocupării de pe server, ca să fie desenată de aceeași hartă. */
export const ocupareLocala = (zone: StareZona[], c: ReturnType<typeof cifre>): Ocupare => ({
  event_id: "local",
  as_of: new Date(0).toISOString(),
  simulated: true,
  inside: parti(c.total, c.bilet, c.promenada),
  departed_last_hour: estimare(c.plecatiOra),
  zones: zone
    .filter((z) => CENTRE.has(z.id))
    .map((z) => ({
      zone_id: z.id,
      name: z.nume,
      zone_type: "stand",
      requires_ticket: z.bilet,
      capacity: z.capacitate ?? undefined,
      people: parti(z.oameni),
      load: z.incarcare ?? undefined,
    })),
});

export function Panou({ rol }: { rol: Rol }) {
  const demo = useDemo();
  const { acum, ceas, personal, cereri } = demo;
  const { brut, sursa, cazut } = useServer();
  const legat = sursa === "server";
  const local = sursa === "local";
  // Același flux și aceleași telefoane ca în Urmărire: harta este una singură.
  const flux = useLive(legat);
  const { lista: marionete } = useMarionete(legat);
  const inFlux = flux.legatura === "live";
  // Cifrele de lângă hartă se calculează din aceeași ocupare pe care o desenează harta.
  const ocupareServer = brut && (inFlux && flux.ocupare ? flux.ocupare : brut.occupancy);
  const senzori = useMemo(
    () => (inFlux && flux.senzori.length > 0 ? flux.senzori : (brut?.sensors?.sensors ?? [])),
    [inFlux, flux.senzori, brut],
  );
  const server = useMemo(
    () =>
      brut && ocupareServer
        ? dinServer({ ...brut, occupancy: ocupareServer, sensors: brut.sensors && { ...brut.sensors, sensors: senzori } })
        : null,
    [brut, ocupareServer, senzori],
  );
  const timp = server ? server.timp : demo.timp;
  const live = server ? server.merge && !cazut : demo.live;
  const [artistAles, setArtist] = useState<number | null>(null);
  // API-ul nu poate arăta doar fanii unui artist.
  const artist = server ? null : artistAles;
  const alege = useCallback((i: number) => setArtist((a) => (a === i ? null : i)), []);
  const [zonaAleasa, setZonaAleasa] = useState<ZonaId | null>(null);
  const admin = rol === "admin";
  // Pe server, seara o conduce simulatorul, deci panoul nu are ce porni sau derula.
  const comenzi = admin && local;

  const fani = useMemo(() => telefoaneleFanilor(artist), [artist]);
  const situatieAcum = useMemo(() => server?.cifre ?? cifre(fani, timp), [server, fani, timp]);
  const istoric = useMemo(
    () => (server ? undefined : [120, 105, 90, 75, 60, 45, 30, 15, 0].filter((m) => timp >= m).map((m) => cifre(fani, timp - m))),
    [server, fani, timp],
  );
  const puncte = useMemo(() => server?.puncte ?? curbe(fani, timp), [server, fani, timp]);
  const zone = useMemo(() => server?.zone ?? stareZone(fani, timp), [server, fani, timp]);
  const artisti = useMemo(() => server?.artisti ?? ARTISTI.map((_, i) => stareArtist(i, timp)), [server, timp]);
  const ocupare = useMemo(
    () => ocupareServer ?? (local ? ocupareLocala(zone, cifre(fani, timp)) : null),
    [ocupareServer, local, zone, fani, timp],
  );
  const puncteLocale = useMemo(
    () =>
      local
        ? puncteHarta(fani, timp).map(
            (p): PunctLive => ({ dot_id: String(p.id), lon: p.pct[0], lat: p.pct[1], audience: p.bilet ? "ticket" : "promenade", virtual: true }),
          )
        : [],
    [local, fani, timp],
  );
  // Personalul se calculează mereu din tot publicul, nu doar din fanii artistului ales.
  const toateZonele = useMemo(() => (artist === null ? zone : stareZone(TELEFOANE, timp)), [artist, zone, timp]);

  // Legat, engagement-ul vine din ocuparea primită de la server, nu din telefoanele simulate în browser.
  // `null` cât timp istoricul nu ajunge: cardul spune atunci „se măsoară”.
  const istoricZone = useIstoric(server?.esantion ?? null);
  const promovare = useMemo(
    () =>
      server
        ? (dePromovatServer(istoricZone, timp)?.map((e) => cuLoc(e, toateZonele)) ?? null)
        : dePromovat(engagement(TELEFOANE, timp), toateZonele),
    [server, istoricZone, timp, toateZonele],
  );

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
        <header className="relative z-20 border-b border-foreground/8 bg-background/78 backdrop-blur-[22px] backdrop-saturate-150 lg:sticky lg:top-0">
          <div className="mx-auto flex max-w-[1460px] flex-wrap items-center gap-x-2 gap-y-2.5 px-4 pt-3 pb-2.5 sm:gap-x-3 lg:px-5.5">
            <Marca />
            <Vederi aici={admin ? "/admin" : "/user"} />
            <Badge variant="outline" className="mr-auto h-8 gap-1.5 px-3">
              {local ? (
                <><FlaskConical aria-hidden /> Simulare locală, fără server</>
              ) : !server || server.simulate ? (
                <><FlaskConical aria-hidden /> Date simulate</>
              ) : (
                "Date reale"
              )}
              <span
                role="status"
                className="flex items-center gap-1.5 border-l pl-2 text-muted-foreground"
                title={server ? "Cifrele vin de pe server" : "Niciun server nu răspunde: cifrele se calculează în acest browser"}
              >
                <i className={cn("size-1.5 rounded-full", live ? "bg-lejer motion-safe:animate-pulse" : "bg-aproape-plin")} />
                {sursa === "cauta" ? "Se caută serverul" : cazut ? "Fără legătură" : live ? "Live" : "Pauză"}
              </span>
              {server && (
                <span className="flex items-center gap-1.5 border-l pl-2 text-muted-foreground">
                  <Server aria-hidden className="size-3.5" /> Server
                </span>
              )}
            </Badge>
            <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto">
              {comenzi && (
                <Button
                  variant="secondary"
                  size="icon-lg"
                  className="size-11 sm:size-8.5"
                  aria-label={live ? "Pauză" : "Pornește seara"}
                  onClick={() =>
                    schimbaCeasul((minut) => (minut >= SEARA_MIN ? { baza: 0, ruleaza: true } : { ruleaza: !live }))
                  }
                >
                  {live ? <Pause /> : <Play />}
                </Button>
              )}
              {comenzi && (
                <ContinuousTabs
                  label="Viteza de derulare"
                  tabs={VITEZE}
                  active={String(ceas.viteza)}
                  onChange={(v) => schimbaCeasul(() => ({ viteza: Number(v) }))}
                />
              )}
              <time className="ml-auto px-1 font-mono text-xl font-medium tracking-tight sm:ml-0">{ora(timp)}</time>
              {comenzi && (
                <Button variant="ghost" size="icon-lg" className="size-11 bg-card sm:size-8.5" aria-label="Reia demo-ul de la început" title="Reia demo-ul de la început" onClick={reiaDemo}>
                  <RotateCcw />
                </Button>
              )}
              {/* Seara o conduce simulatorul, dar echipa e a panoului: se readuce la început de aici, pe toate dispozitivele. */}
              {admin && legat && (
                <Button variant="ghost" size="icon-lg" className="size-11 bg-card sm:size-8.5" aria-label="Golește cererile și readu echipa la început" title="Golește cererile și readu echipa la început" onClick={reiaEchipa}>
                  <RotateCcw />
                </Button>
              )}
            </div>
            {comenzi && (
              <div className="flex w-full items-center gap-3 font-mono text-xs text-muted-foreground">
                <span>{ora(0)}</span>
                <div className="relative flex h-5.5 flex-1 items-center">
                  <Silueta puncte={puncte} />
                  <Slider
                    aria-label="Ora din seară"
                    value={timp}
                    min={0}
                    max={SEARA_MIN}
                    step={5}
                    onValueChange={(v) => schimbaCeasul(() => ({ baza: Array.isArray(v) ? v[0] : v }))}
                    className="flex-1 py-2"
                  />
                </div>
                <span>{ora(SEARA_MIN)}</span>
              </div>
            )}
          </div>
        </header>
      <main className="mx-auto flex max-w-[1460px] flex-col gap-4 p-4 pb-9 lg:px-5.5 lg:pt-4.5">
        {sursa === "cauta" ? (
          <p className="py-16 text-center text-sm text-muted-foreground">Se caută serverul…</p>
        ) : (
          <>
        {!admin && <Sondaj cereri={cereri} />}

        {artist !== null && (
          <div className="flex flex-wrap items-center gap-3 rounded-lg border border-primary/28 bg-bilet/13 px-4 py-2 text-sm">
            <span>
              Vezi doar fanii <strong>{ARTISTI[artist].nume}</strong>: cifrele, graficul și zonele îi numără numai pe ei.
            </span>
            <Button variant="ghost" size="lg" className="ml-auto" onClick={() => setArtist(null)}>
              <X /> Arată pe toți
            </Button>
          </div>
        )}

        <Cifre {...situatieAcum} istoric={istoric} zone={zone} filtrat={artist !== null} />

        <Senzori lista={server?.senzori ?? null} />

        {/* Pe telefon coloanele dispar, iar acțiunile trec înaintea hărții. */}
        <div className="flex flex-col gap-4 lg:grid lg:grid-cols-[minmax(0,1.52fr)_minmax(0,0.98fr)] lg:items-start">
          <div className="contents min-w-0 flex-col gap-4 lg:flex">
            <div className="flex min-w-0 flex-col gap-2">
              <HartaLive
                puncte={legat ? flux.puncte : puncteLocale}
                ocupare={ocupare}
                sosiri={flux.sosiri}
                plecari={flux.plecari}
                marionete={marionete}
                ales={zonaAleasa}
                senzori={senzori}
                sim={null}
                selectie={zonaAleasa ? { fel: "zona", id: zonaAleasa } : null}
                onSelectie={(s) => setZonaAleasa(s?.fel === "zona" ? s.id : null)}
                alegere={null}
              />
              <p className="text-sm text-muted-foreground">
                {local
                  ? "Simulare locală, fără server: oamenii de pe hartă există doar în acest browser."
                  : "Aceeași hartă ca în Urmărire; doar iPhone-urile echipei au nume."}{" "}
                Hartă demo, nu planul oficial.
              </p>
            </div>
            <GraficSeara puncte={puncte} acum={timp} artist={artist === null ? null : ARTISTI[artist]} />
            <TabelZone
              zone={zone}
              ales={zonaAleasa}
              filtrat={artist !== null}
              server={legat}
              editabil={admin}
              personal={personal}
              onPersonal={(zona, cati) => schimba((s) => ({ personal: { ...s.personal, [zona]: cati } }))}
            />
          </div>
          <div className="contents min-w-0 flex-col gap-4 lg:flex">
            {/* Lângă hartă, ca sosirile să se vadă pe aceeași pagină cu graficul. */}
            {legat && <SeIntampla momente={flux.momente} onAlege={setZonaAleasa} />}
            {admin && (
              <div className="order-first flex min-w-0 flex-col gap-4 lg:order-none">
                <Nevoi
                  lista={nevoi(toateZonele, personal, rezervati(cereri))}
                  server={legat}
                  cereri={cereri.filter((c) => !c.promovare)}
                  acum={acum}
                  onIntreaba={(n) =>
                    schimba((s) => ({ cereri: [...s.cereri, creeazaCerere(n, s.personal, timp, Date.now())] }))
                  }
                  onConfirma={laConfirmare}
                  onAnuleaza={laAnulare}
                />
                <ZoneDePromovat
                  lista={promovare}
                  masoara={(c) =>
                    (server ? engagementServer(istoricZone, timp, c.trimisa) : engagement(TELEFOANE, timp, c.trimisa))?.find(
                      (e) => e.zona === c.zona,
                    )
                  }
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
              </div>
            )}
            <Artisti artisti={artisti} timp={timp} ales={artist} onAlege={legat ? undefined : alege} />
          </div>
        </div>
          </>
        )}
      </main>
    </MotionConfig>
  );
}
