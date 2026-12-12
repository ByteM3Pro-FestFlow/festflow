"use client";

import { useEffect, useState, useSyncExternalStore } from "react";
import { MotionConfig, motion } from "motion/react";
import { ChartSpline, FlaskConical, LayoutGrid, Map as HartaIcon, Zap } from "lucide-react";
import { HartaLive } from "@/components/live/harta-live";
import { SeIntampla } from "@/components/live/pagina-live";
import { Artisti } from "@/components/panou/artisti";
import { GraficSeara } from "@/components/panou/grafic-seara";
import { Marca, Vederi } from "@/components/vederi";
import { useAngajat } from "@/lib/angajat";
import type { ZonaId } from "@/lib/harta";
import { ora } from "@/lib/program";
import { tura as situatiaTurei } from "@/lib/tura";
import { cn } from "@/lib/utils";
import { Acum } from "./acum";
import { Intrare } from "./intrare";
import { type Seara, useSeara } from "./use-seara";
import { Zone } from "./zone";

const TABURI = [
  { id: "acum", nume: "Acum", Icon: Zap },
  { id: "harta", nume: "Hartă", Icon: HartaIcon },
  { id: "seara", nume: "Seara", Icon: ChartSpline },
  { id: "zone", nume: "Zone", Icon: LayoutGrid },
] as const;
type Tab = (typeof TABURI)[number]["id"];

// De la această lățime harta stă mereu lângă aplicație, deci nu mai are fila ei.
const LAT = "(min-width: 64rem)";
const useLat = () =>
  useSyncExternalStore(
    (f) => {
      const m = matchMedia(LAT);
      m.addEventListener("change", f);
      return () => m.removeEventListener("change", f);
    },
    () => matchMedia(LAT).matches,
    () => false,
  );

function Stare({ seara }: { seara: Seara }) {
  return (
    <span className="flex h-8 items-center gap-1.5 rounded-full border border-foreground/8 bg-card/80 px-3 text-xs font-medium whitespace-nowrap text-muted-foreground">
      {seara.simulate ? (
        <>
          <FlaskConical aria-hidden className="size-3" /> {seara.local ? "Simulare locală" : "Date simulate"}
        </>
      ) : (
        "Date reale"
      )}
      <span role="status" className="flex items-center gap-1.5 sm:border-l sm:pl-2">
        <i className={cn("size-1.5 rounded-full", seara.live ? "bg-lejer motion-safe:animate-pulse" : "bg-aproape-plin")} />
        {/* Pe un telefon îngust, starea se vede doar ca punct; pierderea legăturii se scrie mereu. */}
        <span className={cn(!seara.cazut && "sr-only sm:not-sr-only")}>{seara.cazut ? "Fără legătură" : seara.live ? "Live" : "Pauză"}</span>
      </span>
    </span>
  );
}

export function AplicatieAngajat() {
  const seara = useSeara();
  const cont = useAngajat();
  const lat = useLat();
  const [tab, setTab] = useState<Tab>("acum");
  const [zonaAleasa, setZonaAleasa] = useState<ZonaId | null>(null);
  const tura = cont && situatiaTurei(cont, seara.cereri);

  // O întrebare nouă aduce angajatul pe „Acum”, orice ar privi.
  const intrebari = tura?.deschise.map((c) => c.id).join(",") ?? "";
  const [vazute, setVazute] = useState(intrebari);
  if (intrebari !== vazute) {
    setVazute(intrebari);
    if (intrebari.split(",").some((id) => id && !vazute.split(",").includes(id))) setTab("acum");
  }
  const faraRaspuns = tura?.deschise.filter((c) => !c.raspunsuri.some((r) => r.id === tura.eu.id)).length ?? 0;
  useEffect(() => {
    if (faraRaspuns === 0) return;
    window.scrollTo({ top: 0, behavior: "smooth" });
    // Telefoanele care pot vibrează; pe iPhone rămâne doar cardul luminat.
    navigator.vibrate?.([140, 70, 140]);
  }, [faraRaspuns]);

  if (seara.sursa === "cauta") {
    return (
      <main className="grid min-h-svh place-items-center p-4">
        <div className="flex flex-col items-center gap-4">
          <Marca />
          <p role="status" className="text-sm text-muted-foreground motion-safe:animate-pulse">Se caută serverul…</p>
        </div>
      </main>
    );
  }
  if (!tura) return <Intrare zone={seara.zone} />;

  const peEcran = lat && tab === "harta" ? "acum" : tab;
  // Pe telefon, harta se desenează doar cât e privită, ca să nu consume bateria în spatele altei file.
  const cuHarta = lat || tab === "harta";
  const laZona = (z: ZonaId) => {
    setZonaAleasa(z);
    if (!lat) setTab("harta");
  };

  return (
    <MotionConfig reducedMotion="user">
      <header className="sticky top-0 z-30 border-b border-foreground/8 bg-background/78 pt-[env(safe-area-inset-top)] backdrop-blur-[22px] backdrop-saturate-150">
        <div className="mx-auto flex min-h-14 max-w-[1460px] items-center gap-x-3 px-4 lg:px-5.5">
          <Marca />
          <div className="hidden items-center gap-3 lg:flex">
            <Vederi aici="/user" />
          </div>
          <div className="ml-auto">
            <Stare seara={seara} />
          </div>
          <time className="font-mono text-xl font-medium tracking-tight">{ora(seara.timp)}</time>
        </div>
      </header>

      <div className="mx-auto w-full max-w-[1460px] lg:grid lg:grid-cols-[27rem_minmax(0,1fr)] lg:items-start lg:gap-4 lg:px-5.5">
        <div className="mx-auto flex w-full max-w-xl flex-col lg:max-w-none">
          <nav
            aria-label="Secțiuni"
            className="fixed inset-x-0 bottom-0 z-30 border-t border-foreground/8 bg-background/85 pb-[env(safe-area-inset-bottom)] backdrop-blur-[22px] backdrop-saturate-150 lg:static lg:mt-4 lg:rounded-full lg:border lg:bg-card lg:p-1 lg:backdrop-blur-none"
          >
            <ul className="mx-auto flex max-w-xl">
              {TABURI.map(({ id, nume, Icon }) => {
                const activ = peEcran === id;
                return (
                  <li key={id} className={cn("flex-1", id === "harta" && "lg:hidden")}>
                    <button
                      type="button"
                      aria-current={activ ? "page" : undefined}
                      onClick={() => {
                        setTab(id);
                        window.scrollTo({ top: 0 });
                      }}
                      className={cn(
                        "relative flex h-16 w-full flex-col items-center justify-center gap-1 text-xs font-medium outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset lg:h-9 lg:flex-row lg:gap-2 lg:rounded-full lg:text-sm",
                        activ ? "text-foreground" : "text-muted-foreground hover:text-foreground",
                      )}
                    >
                      {activ && (
                        <motion.span
                          layoutId="fila-activa"
                          aria-hidden
                          className="absolute inset-x-5 top-2 h-8 rounded-full bg-angajat/22 lg:inset-0 lg:h-auto"
                          transition={{ type: "spring", stiffness: 480, damping: 36 }}
                        />
                      )}
                      <span className="relative grid h-8 place-items-center lg:h-auto">
                        <Icon aria-hidden className={cn("size-5 lg:size-4", activ && "text-angajat")} />
                        {id === "acum" && faraRaspuns > 0 && (
                          <i className="absolute -top-0.5 -right-2.5 size-2.5 rounded-full bg-primary ring-2 ring-background">
                            <span className="sr-only">O cerere așteaptă răspunsul tău</span>
                          </i>
                        )}
                      </span>
                      <span className="relative">{nume}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </nav>

          <main className={cn("flex-col gap-3 p-4 pb-[calc(5.5rem+env(safe-area-inset-bottom))] lg:flex lg:px-0 lg:pb-9", tab === "harta" ? "hidden" : "flex")}>
            {peEcran === "acum" && <Acum seara={seara} tura={tura} onZona={laZona} />}
            {peEcran === "seara" && (
              <>
                <GraficSeara puncte={seara.curbe} acum={seara.timp} artist={null} />
                <Artisti artisti={seara.artisti} timp={seara.timp} ales={null} />
              </>
            )}
            {peEcran === "zone" && (
              <Zone zone={seara.zone} personal={seara.personal} aMea={tura.zona} aleasa={zonaAleasa} server={seara.legat} onZona={laZona} />
            )}
          </main>
        </div>

        <section
          aria-label="Harta live"
          className={cn(
            "mx-auto w-full max-w-xl min-w-0 flex-col gap-3 p-4 pb-[calc(5.5rem+env(safe-area-inset-bottom))] lg:sticky lg:top-18 lg:flex lg:max-w-none lg:px-0 lg:pb-9",
            tab === "harta" ? "flex" : "hidden",
          )}
        >
          {cuHarta && (
            <HartaLive
              puncte={seara.puncte}
              ocupare={seara.ocupare}
              sosiri={seara.flux.sosiri}
              plecari={seara.flux.plecari}
              marionete={seara.marionete}
              ales={zonaAleasa}
              senzori={seara.senzori}
              sim={null}
              selectie={zonaAleasa ? { fel: "zona", id: zonaAleasa } : null}
              onSelectie={(s) => setZonaAleasa(s?.fel === "zona" ? s.id : null)}
              alegere={null}
            />
          )}
          <p className="text-sm text-muted-foreground">
            {seara.local
              ? "Simulare locală, fără server: oamenii de pe hartă există doar în acest browser."
              : "Fiecare punct este un telefon, fără nume; doar iPhone-urile echipei au nume."}{" "}
            Hartă demo, nu planul oficial.
          </p>
          {seara.legat && <SeIntampla momente={seara.flux.momente} onAlege={setZonaAleasa} />}
        </section>
      </div>
    </MotionConfig>
  );
}
