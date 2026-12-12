"use client";

// Tot ce arată aplicația de staff într-o seară: de pe server când răspunde, altfel din simularea din browser.
import { useMemo } from "react";
import { CENTRE } from "@/components/panou/harta";
import { dinServer } from "@/lib/date-server";
import { cuLoc, dePromovat, engagement } from "@/lib/engagement";
import { dePromovatServer, engagementServer } from "@/lib/engagement-server";
import { type Estimare, type Ocupare, type PunctLive, useLive, useMarionete } from "@/lib/live";
import { ARTISTI } from "@/lib/program";
import { type Cifra, type StareZona, TELEFOANE, cifre, curbe, puncteHarta, stareArtist, stareZone, telefoaneleFanilor } from "@/lib/simulare";
import { useDemo } from "@/lib/stare-demo";
import { useIstoric } from "@/lib/use-istoric";
import { useServer } from "@/lib/use-server";

const estimare = (n: Cifra): Estimare => (typeof n === "number" ? { hidden: false, people: n } : { hidden: true });
const parti = (total: Cifra, bilet: Cifra = null, promenada: Cifra = null) => ({
  total: estimare(total),
  ticket: estimare(bilet),
  promenade: estimare(promenada),
});

/** Simularea locală, în forma ocupării de pe server, ca să fie desenată de aceeași hartă. */
const ocupareLocala = (zone: StareZona[], c: ReturnType<typeof cifre>): Ocupare => ({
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

/** `artistAles` arată doar fanii unui artist; merge numai pe simularea din browser, API-ul nu are acest filtru. */
export function useSeara(artistAles: number | null) {
  const demo = useDemo();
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
  const artist = server ? null : artistAles;

  const fani = useMemo(() => telefoaneleFanilor(artist), [artist]);
  const situatie = useMemo(() => server?.cifre ?? cifre(fani, timp), [server, fani, timp]);
  const istoric = useMemo(
    () => (server ? undefined : [120, 105, 90, 75, 60, 45, 30, 15, 0].filter((m) => timp >= m).map((m) => cifre(fani, timp - m))),
    [server, fani, timp],
  );
  const zone = useMemo(() => server?.zone ?? stareZone(fani, timp), [server, fani, timp]);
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

  return {
    sursa,
    cazut,
    legat,
    local,
    /** `false` doar când serverul spune că cifrele vin de la vizitatori reali. */
    simulate: !server || server.simulate,
    timp,
    live: server ? server.merge && !cazut : demo.live,
    artist,
    situatie,
    istoric,
    zone,
    toateZonele,
    artisti: useMemo(() => server?.artisti ?? ARTISTI.map((_, i) => stareArtist(i, timp)), [server, timp]),
    curbe: useMemo(() => server?.puncte ?? curbe(fani, timp), [server, fani, timp]),
    ocupare,
    puncte: legat ? flux.puncte : puncteLocale,
    flux,
    marionete,
    senzori,
    randuriSenzori: server?.senzori ?? null,
    promovare,
    /** Engagement-ul unei zone față de nivelul de la minutul `fataDe`, pentru misiunile de promovare în curs. */
    masoara: (zona: string, fataDe: number) =>
      (server ? engagementServer(istoricZone, timp, fataDe) : engagement(TELEFOANE, timp, fataDe))?.find((e) => e.zona === zona),
    ceas: demo.ceas,
    acum: demo.acum,
    personal: demo.personal,
    cereri: demo.cereri,
  };
}

export type Seara = ReturnType<typeof useSeara>;
