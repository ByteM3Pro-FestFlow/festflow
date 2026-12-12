"use client";

// Aceleași cifre ca în panou (`panou.tsx`): de pe server când răspunde, altfel din simularea din browser.
import { useMemo } from "react";
import { ocupareLocala } from "@/components/panou/panou";
import { dinServer } from "@/lib/date-server";
import { type PunctLive, useLive, useMarionete } from "@/lib/live";
import { ARTISTI } from "@/lib/program";
import { TELEFOANE, cifre, curbe, puncteHarta, stareArtist, stareZone } from "@/lib/simulare";
import { useDemo } from "@/lib/stare-demo";
import { useServer } from "@/lib/use-server";

export function useSeara() {
  const demo = useDemo();
  const { brut, sursa, cazut } = useServer();
  const legat = sursa === "server";
  const local = sursa === "local";
  const flux = useLive(legat);
  const { lista: marionete } = useMarionete(legat);
  const inFlux = flux.legatura === "live";
  // Cifrele se calculează din aceeași ocupare pe care o desenează harta.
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
  const situatie = useMemo(() => server?.cifre ?? cifre(TELEFOANE, timp), [server, timp]);
  const zone = useMemo(() => server?.zone ?? stareZone(TELEFOANE, timp), [server, timp]);
  const ocupare = useMemo(
    () => ocupareServer ?? (local ? ocupareLocala(zone, cifre(TELEFOANE, timp)) : null),
    [ocupareServer, local, zone, timp],
  );
  const puncteLocale = useMemo(
    () =>
      local
        ? puncteHarta(TELEFOANE, timp).map(
            (p): PunctLive => ({ dot_id: String(p.id), lon: p.pct[0], lat: p.pct[1], audience: p.bilet ? "ticket" : "promenade", virtual: true }),
          )
        : [],
    [local, timp],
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
    situatie,
    zone,
    artisti: useMemo(() => server?.artisti ?? ARTISTI.map((_, i) => stareArtist(i, timp)), [server, timp]),
    curbe: useMemo(() => server?.puncte ?? curbe(TELEFOANE, timp), [server, timp]),
    ocupare,
    puncte: legat ? flux.puncte : puncteLocale,
    flux,
    marionete,
    senzori,
    personal: demo.personal,
    cereri: demo.cereri,
  };
}

export type Seara = ReturnType<typeof useSeara>;
