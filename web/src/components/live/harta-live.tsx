"use client";

import NumberFlow from "@number-flow/react";
import { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import type { Map as HartaGL } from "maplibre-gl";
import { Maximize, Minus, Plus, Smartphone } from "lucide-react";
import { CENTRE, creeazaHarta, culoare, incadreaza } from "@/components/panou/harta";
import { Button } from "@/components/ui/button";
import { type Punct, ZONE, type ZonaId } from "@/lib/harta";
import { intensitate, nivel } from "@/lib/incarcare";
import type { Marioneta, Ocupare, PunctLive, Sosire } from "@/lib/live";
import { cn } from "@/lib/utils";

const ALUNECARE_MS = 900;
const PULS_MS = 1400;
/** Cât se așteaptă ca telefonul să ajungă unde a fost lăsat, înainte să fie arătat unde este de fapt. */
const ASTEPTARE_MS = 15_000;
/** Eticheta telefonului stă sub punctul lui, ca să nu acopere cifra zonei. */
const SUB_PUNCT = 48;
const CONTUR = new Map(ZONE.map((z) => [z.id, z.contur]));

type Alunecare = { de: Punct; la: Punct; inceput: number; bilet: boolean; marioneta?: string };
type Puls = { zona: ZonaId; inceput: number; tare: boolean };

const unde = ({ de, la, inceput }: Alunecare, acum: number): Punct => {
  const t = Math.min(1, (acum - inceput) / ALUNECARE_MS);
  return [de[0] + (la[0] - de[0]) * t, de[1] + (la[1] - de[1]) * t];
};
const aproape = (a: Punct, b: Punct) => Math.hypot((a[0] - b[0]) * 80_000, (a[1] - b[1]) * 111_000) < 15;
const coordonate = (m: Marioneta): Punct | undefined => m.target && [m.target.lon, m.target.lat];

export function HartaLive({
  puncte,
  ocupare,
  sosiri,
  marionete,
  ales,
  onAlege,
  onMuta,
}: {
  puncte: PunctLive[];
  ocupare: Ocupare | null;
  sosiri: Sosire[];
  marionete: Marioneta[];
  ales: ZonaId | null;
  onAlege: (zona: ZonaId | null) => void;
  onMuta: (m: Marioneta, pct: Punct) => Promise<boolean>;
}) {
  const container = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const etichete = useRef(new Map<ZonaId, HTMLElement>());
  const butoane = useRef(new Map<string, HTMLElement>());
  const [harta, setHarta] = useState<HartaGL | null>(null);
  const [eroare, setEroare] = useState(false);
  // Ce se schimbă la fiecare cadru stă în afara stării React.
  const miscare = useRef(new Map<string, Alunecare>());
  const pulsuri = useRef<Puls[]>([]);
  const trasa = useRef<{ id: string; x: number; y: number; dx: number; dy: number } | null>(null);
  const asteptare = useRef(new Map<string, { pct: Punct; pana: number }>());
  const lista = useRef(marionete);
  const alege = useRef(onAlege);
  useEffect(() => {
    lista.current = marionete;
    alege.current = onAlege;
  }, [marionete, onAlege]);

  useEffect(() => {
    let inchis = false;
    let h: HartaGL | null = null;
    creeazaHarta(container.current!)
      .then((noua) => {
        h = noua;
        if (inchis) return noua.remove();
        noua.touchZoomRotate.disableRotation();
        noua.keyboard.disableRotation();
        noua.on("resize", () => incadreaza(noua));
        noua.on("click", "zone", (e) => {
          const id = e.features?.[0]?.id;
          if (id !== undefined) alege.current(String(id));
        });
        // Standurile și toaletele ar acoperi oamenii; ele rămân pe harta din panoul de admin.
        noua.once("style.load", () => noua.removeLayer("puncte"));
        noua.on("load", () => {
          incadreaza(noua);
          setHarta(noua);
        });
      })
      .catch(() => !inchis && setEroare(true));
    return () => {
      inchis = true;
      h?.remove();
      setHarta(null);
    };
  }, []);

  useEffect(() => {
    if (!harta || !ocupare) return;
    for (const z of ocupare.zones)
      harta.setFeatureState(
        { source: "zone", id: z.zone_id },
        {
          culoare: culoare(z.load === undefined ? "prezis" : nivel(z.load).culoare),
          intensitate: intensitate(z.load ?? 0),
          ales: z.zone_id === ales,
        },
      );
  }, [harta, ocupare, ales]);

  // Fiecare punct alunecă de unde se vede acum spre noua lui poziție.
  useEffect(() => {
    const acum = performance.now();
    const noi = new Map<string, Alunecare>();
    for (const p of puncte) {
      const la: Punct = [p.lon, p.lat];
      const vechi = miscare.current.get(p.dot_id);
      const neschimbat = vechi && vechi.la[0] === la[0] && vechi.la[1] === la[1];
      noi.set(p.dot_id, {
        de: vechi ? unde(vechi, acum) : la,
        la,
        inceput: neschimbat ? vechi.inceput : acum,
        ...(neschimbat && { de: vechi.de }),
        bilet: p.audience === "ticket",
        marioneta: p.puppet_device_id,
      });
    }
    miscare.current = noi;
  }, [puncte]);

  useEffect(() => {
    const inceput = performance.now();
    pulsuri.current.push(...sosiri.map((s) => ({ zona: s.zona, inceput, tare: !!s.cati || s.telefoane.length > 0 })));
  }, [sosiri]);

  useEffect(() => {
    if (!harta) return;
    const putinaMiscare = window.matchMedia("(prefers-reduced-motion: reduce)");
    let cadru = 0;
    const pas = () => {
      const acum = performance.now();
      const panza = canvas.current;
      const c = panza?.getContext("2d");
      if (panza && c) {
        const { clientWidth: w, clientHeight: h } = panza;
        const dpr = window.devicePixelRatio || 1;
        if (panza.width !== Math.round(w * dpr) || panza.height !== Math.round(h * dpr)) {
          panza.width = Math.round(w * dpr);
          panza.height = Math.round(h * dpr);
        }
        c.setTransform(dpr, 0, 0, dpr, 0, 0);
        c.clearRect(0, 0, w, h);

        pulsuri.current = pulsuri.current.filter((p) => acum - p.inceput < PULS_MS);
        for (const p of pulsuri.current) {
          const t = putinaMiscare.matches ? 0.4 : (acum - p.inceput) / PULS_MS;
          c.beginPath();
          for (const colt of CONTUR.get(p.zona) ?? []) {
            const { x, y } = harta.project(colt);
            c.lineTo(x, y);
          }
          c.closePath();
          c.globalAlpha = (1 - t) * (p.tare ? 1 : 0.45);
          c.strokeStyle = c.shadowColor = culoare("foreground");
          c.shadowBlur = 24 * (1 - t);
          c.lineWidth = p.tare ? 4 : 2.5;
          c.stroke();
        }
        c.globalAlpha = 1;
        c.shadowBlur = 0;

        const raza = Math.min(3.5, 1.2 + w / 1000 + Math.max(0, harta.getZoom() - 16.5));
        const vizibile = [...miscare.current.values()]
          .filter((p) => !p.marioneta)
          .map((p) => ({ ...harta.project(putinaMiscare.matches ? p.la : unde(p, acum)), bilet: p.bilet }));
        for (const [nume, r, ce] of [
          ["background", raza + 1, vizibile],
          ["promenada", raza, vizibile.filter((p) => !p.bilet)],
          ["bilet", raza, vizibile.filter((p) => p.bilet)],
        ] as const) {
          c.fillStyle = culoare(nume);
          c.beginPath();
          for (const { x, y } of ce) {
            c.moveTo(x + r, y);
            c.arc(x, y, r, 0, 2 * Math.PI);
          }
          c.fill();
        }
      }

      for (const [id, el] of etichete.current) {
        const { x, y } = harta.project(CENTRE.get(id)!);
        el.style.transform = `translate(${x}px, ${y}px) translate(-50%, -50%)`;
      }

      const inIncinta = new Map([...miscare.current.values()].flatMap((p) => (p.marioneta ? [[p.marioneta, p] as const] : [])));
      const inaltime = harta.getContainer().clientHeight;
      lista.current.forEach((m, i) => {
        const el = butoane.current.get(m.device_id);
        if (!el) return;
        const punct = inIncinta.get(m.device_id);
        const tinta = asteptare.current.get(m.device_id);
        if (tinta && (acum > tinta.pana || (punct && aproape(punct.la, tinta.pct)))) asteptare.current.delete(m.device_id);
        const pct = asteptare.current.get(m.device_id)?.pct ?? (punct ? unde(punct, acum) : coordonate(m));
        // Un telefon care nu a fost încă așezat nicăieri așteaptă în colțul hărții.
        const loc =
          trasa.current?.id === m.device_id ? trasa.current : pct ? harta.project(pct) : { x: 72, y: inaltime - 28 - SUB_PUNCT - i * 48 };
        el.style.transform = `translate(${loc.x}px, ${loc.y + SUB_PUNCT}px) translate(-50%, -50%)`;
        el.style.visibility = "";
        el.dataset.ajunge = String(asteptare.current.has(m.device_id));
      });
      cadru = requestAnimationFrame(pas);
    };
    cadru = requestAnimationFrame(pas);
    return () => cancelAnimationFrame(cadru);
  }, [harta]);

  const zonaDeSub = (x: number, y: number) => {
    const id = harta?.queryRenderedFeatures([x, y], { layers: ["zone"] })[0]?.id;
    return id === undefined ? null : String(id);
  };
  const locul = (e: React.PointerEvent) => {
    const cadru = container.current!.getBoundingClientRect();
    return { x: e.clientX - cadru.left, y: e.clientY - cadru.top };
  };

  return (
    <div className="@container relative aspect-[5/4] max-h-[calc(100svh-13rem)] min-h-96 w-full overflow-hidden rounded-xl bg-background ring-1 ring-border">
      {/* MapLibre pune pe container propria poziționare, deci dimensiunea vine din părinte. */}
      <div className="absolute inset-0">
        <div ref={container} className="size-full" />
      </div>
      <canvas ref={canvas} aria-hidden className="pointer-events-none absolute inset-0 size-full" />

      <div className={cn("pointer-events-none absolute inset-0", !harta && "invisible")}>
        {marionete.map((m) => (
          <button
            key={m.device_id}
            ref={(el) => {
              if (el) butoane.current.set(m.device_id, el);
              else butoane.current.delete(m.device_id);
            }}
            type="button"
            style={{ visibility: "hidden" }}
            title="Trage-mă pe hartă"
            aria-label={`${m.label ?? "Telefon demo"}: trage pe hartă sau folosește lista „Mută în”`}
            onPointerDown={(e) => {
              e.currentTarget.setPointerCapture(e.pointerId);
              // Punctul rămâne la aceeași distanță de deget, ca eticheta să nu sară când e apucată.
              const eticheta = e.currentTarget.getBoundingClientRect();
              const dx = eticheta.left + eticheta.width / 2 - e.clientX;
              const dy = eticheta.top + eticheta.height / 2 - SUB_PUNCT - e.clientY;
              const { x, y } = locul(e);
              trasa.current = { id: m.device_id, x: x + dx, y: y + dy, dx, dy };
            }}
            onPointerMove={(e) => {
              const t = trasa.current;
              if (t?.id !== m.device_id) return;
              const { x, y } = locul(e);
              trasa.current = { ...t, x: x + t.dx, y: y + t.dy };
              const zona = zonaDeSub(x + t.dx, y + t.dy);
              if (zona !== ales) onAlege(zona);
            }}
            onPointerUp={async () => {
              const loc = trasa.current;
              trasa.current = null;
              if (!loc || !harta) return;
              onAlege(null);
              const pct = harta.unproject([loc.x, loc.y]).toArray() as Punct;
              asteptare.current.set(m.device_id, { pct, pana: performance.now() + ASTEPTARE_MS });
              if (!(await onMuta(m, pct))) asteptare.current.delete(m.device_id);
            }}
            onPointerCancel={() => {
              trasa.current = null;
              onAlege(null);
            }}
            className="group pointer-events-auto absolute top-0 left-0 flex min-h-11 cursor-grab touch-none items-center gap-1.5 rounded-full bg-foreground px-3 text-sm font-semibold whitespace-nowrap text-background shadow-lg outline-none select-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background active:cursor-grabbing"
          >
            <span aria-hidden className="absolute bottom-full left-1/2 h-[26px] w-0.5 -translate-x-1/2 bg-foreground">
              <i className="absolute -top-1.5 left-1/2 size-3 -translate-x-1/2 rounded-full bg-foreground ring-2 ring-background" />
            </span>
            <span className="absolute inset-0 rounded-full ring-2 ring-foreground group-data-[ajunge=true]:motion-safe:animate-ping" aria-hidden />
            <Smartphone aria-hidden className="size-4" /> {m.label ?? "Telefon demo"}
          </button>
        ))}
      </div>

      {/* Cifrele stau deasupra telefoanelor: un telefon lăsat în mijlocul zonei nu le acoperă. */}
      <div className={cn("pointer-events-none absolute inset-0", !harta && "invisible")}>
        {ocupare?.zones.map((z) => {
          const { hidden, people = 0 } = z.people.total;
          const n = z.load === undefined ? null : nivel(z.load);
          const sosire = sosiri.find((s) => s.zona === z.zone_id);
          return (
            <button
              key={z.zone_id}
              ref={(el) => {
                if (el) etichete.current.set(z.zone_id, el);
                else etichete.current.delete(z.zone_id);
              }}
              type="button"
              aria-pressed={z.zone_id === ales}
              aria-label={`${z.name}, oameni acum: ${hidden ? "sub 10" : people}`}
              onClick={() => onAlege(z.zone_id === ales ? null : z.zone_id)}
              className={cn(
                "pointer-events-auto absolute top-0 left-0 rounded-md bg-background/80 px-1.5 py-1 text-center leading-tight whitespace-nowrap outline-none focus-visible:ring-2 focus-visible:ring-ring @lg:px-2.5",
                z.zone_id === ales && "ring-2 ring-foreground",
              )}
            >
              <span className="hidden text-xs text-muted-foreground @lg:block">{z.name}</span>
              <span className="flex items-center justify-center gap-1.5 font-mono text-sm font-medium tabular-nums @lg:text-xl">
                {n && n.culoare !== "lejer" && <n.Icon aria-hidden className={cn("size-4", n.text)} />}
                {hidden ? "sub 10" : <NumberFlow value={people} locales="ro-RO" transformTiming={{ duration: 450, easing: "ease-out" }} />}
              </span>
              <AnimatePresence>
                {sosire?.text && (
                  <motion.span
                    key={sosire.id}
                    aria-hidden
                    initial={{ y: 0, opacity: 0 }}
                    animate={{ y: -22, opacity: [0, 1, 1, 0] }}
                    exit={{ opacity: 0 }}
                    transition={{ duration: sosire.telefoane.length > 0 ? 4 : 1.8, times: [0, 0.12, 0.75, 1], ease: "easeOut" }}
                    className="pointer-events-none absolute bottom-full left-1/2 -translate-x-1/2 rounded-full bg-foreground px-2 py-0.5 text-xs font-semibold text-background @lg:text-sm"
                  >
                    {sosire.telefoane.length > 0 ? `${sosire.telefoane.join(", ")} a intrat` : sosire.cati ? `+${sosire.cati}` : "a venit cineva"}
                  </motion.span>
                )}
              </AnimatePresence>
            </button>
          );
        })}
      </div>

      {eroare && (
        <p className="absolute inset-0 flex items-center justify-center p-6 text-center text-sm text-muted-foreground">
          Harta nu a pornit în acest browser. Telefoanele se pot muta din lista alăturată.
        </p>
      )}
      <div className="absolute right-3 bottom-3 flex flex-col gap-1">
        {[
          { nume: "Mărește harta", Icon: Plus, laClick: () => harta?.zoomIn() },
          { nume: "Micșorează harta", Icon: Minus, laClick: () => harta?.zoomOut() },
          { nume: "Arată toată harta", Icon: Maximize, laClick: () => harta && incadreaza(harta, 400) },
        ].map((b) => (
          <Button key={b.nume} variant="secondary" size="icon-lg" className="size-11" aria-label={b.nume} disabled={!harta} onClick={b.laClick}>
            <b.Icon />
          </Button>
        ))}
      </div>
    </div>
  );
}
