"use client";

import "maplibre-gl/dist/maplibre-gl.css";
import { useEffect, useRef, useState } from "react";
import type { Map as HartaGL } from "maplibre-gl";
import {
  Beer, BriefcaseMedical, DoorOpen, FerrisWheel, Handshake, Info, Maximize, Minus, Plus, ShoppingBag, Toilet, Utensils,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  CADRU, type CategoriePunct, PERIMETRU, PORTI, PUNCTE_INTERES, type Punct, ZONE, type ZonaId, elemente,
} from "@/lib/harta";
import { intensitate, nivel } from "@/lib/incarcare";
import { type PunctHarta, type StarePoarta, type StareZona, SCALARE, afiseaza } from "@/lib/simulare";
import { minutAcum } from "@/lib/stare-demo";
import { cn } from "@/lib/utils";

/** Harta oficială e rotită față de nord; așa zonele stau drepte pe ecran. */
const ROTIRE = 20;
const LIMITE: [Punct, Punct] = [
  [CADRU[0], CADRU[1]],
  [CADRU[2], CADRU[3]],
];
const ZONE_HARTA = ZONE.filter((z) => z.capacitate !== null);
const mijloc = (contur: Punct[]): Punct => {
  const xs = contur.map((p) => p[0]);
  const ys = contur.map((p) => p[1]);
  return [(Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2];
};
export const CENTRE = new Map(ZONE_HARTA.map((z) => [z.id, mijloc(z.contur)]));
/** Câți pixeli are un metru la zoom 0, la latitudinea complexului. */
const PX_PE_METRU = 512 / (40_075_017 * Math.cos((CADRU[1] * Math.PI) / 180));
export const culoare = (nume: string) => getComputedStyle(document.documentElement).getPropertyValue(`--${nume}`).trim();
export const procent = (x: number) => `${Math.round(x * 100)}%`;

/** În ordinea importanței: când nu încap toate pe hartă, primele rămân. */
const CATEGORII: { id: CategoriePunct; nume: string; Icon: typeof Toilet }[] = [
  { id: "medical", nume: "Medical", Icon: BriefcaseMedical },
  { id: "toilet", nume: "Toalete", Icon: Toilet },
  { id: "activation", nume: "Activări", Icon: Handshake },
  { id: "attraction", nume: "Experiențe", Icon: FerrisWheel },
  { id: "service", nume: "Servicii", Icon: Info },
  { id: "drink", nume: "Băuturi", Icon: Beer },
  { id: "food", nume: "Mâncare", Icon: Utensils },
  { id: "shop", nume: "Magazine", Icon: ShoppingBag },
];
const cate = (c: CategoriePunct) => PUNCTE_INTERES.filter((p) => p.categorie === c).length;

/** Pictograma din butonul categoriei, desenată pe un fond închis, ca imagine pentru hartă. */
async function pictograma(svg: SVGElement) {
  const copie = svg.cloneNode(true) as SVGElement;
  copie.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  copie.setAttribute("stroke", culoare("foreground"));
  copie.setAttribute("width", "26");
  copie.setAttribute("height", "26");
  const img = new Image();
  img.src = `data:image/svg+xml,${encodeURIComponent(copie.outerHTML)}`;
  await img.decode();
  const c = Object.assign(document.createElement("canvas"), { width: 40, height: 40 }).getContext("2d")!;
  c.beginPath();
  c.roundRect(1, 1, 38, 38, 10);
  c.fillStyle = culoare("background");
  c.fill();
  c.strokeStyle = culoare("input");
  c.lineWidth = 2;
  c.stroke();
  c.drawImage(img, 7, 7, 26, 26);
  return c.getImageData(0, 0, 40, 40);
}

const poligon = (id: string, contur: Punct[]) => ({
  type: "Feature" as const,
  properties: { id },
  geometry: { type: "Polygon" as const, coordinates: [contur] },
});

/** Complexul umple cadrul. `fitBounds` ar lăsa margini mari, pentru că harta e rotită. */
export function incadreaza(harta: HartaGL, duration = 0) {
  const { clientWidth: w, clientHeight: h } = harta.getContainer();
  const margine = w < 500 ? 8 : 20;
  const px = PERIMETRU.geometry.coordinates[0].map((p) => harta.project(p));
  const [x0, x1] = [Math.min(...px.map((p) => p.x)), Math.max(...px.map((p) => p.x))];
  const [y0, y1] = [Math.min(...px.map((p) => p.y)), Math.max(...px.map((p) => p.y))];
  if (w <= 2 * margine || x1 === x0) return;
  harta.easeTo({
    center: harta.unproject([(x0 + x1) / 2, (y0 + y1) / 2]),
    zoom: harta.getZoom() + Math.log2(Math.min((w - 2 * margine) / (x1 - x0), (h - 2 * margine) / (y1 - y0))),
    duration,
  });
}

export async function creeazaHarta(container: HTMLElement) {
  const { Map, setWorkerUrl } = await import("maplibre-gl");
  setWorkerUrl("/maplibre/maplibre-gl-worker.mjs");
  return new Map({
    container,
    bounds: LIMITE,
    fitBoundsOptions: { bearing: ROTIRE },
    bearing: ROTIRE,
    maxZoom: 20,
    attributionControl: false,
    dragRotate: false,
    pitchWithRotate: false,
    touchPitch: false,
    // Pagina se derulează normal; harta se mărește din butoane, cu Ctrl + rotița sau cu două degete.
    cooperativeGestures: true,
    locale: {
      "Map.Title": "Harta live",
      "CooperativeGesturesHandler.WindowsHelpText": "Ține Ctrl și derulează ca să mărești harta",
      "CooperativeGesturesHandler.MacHelpText": "Ține ⌘ și derulează ca să mărești harta",
      "CooperativeGesturesHandler.MobileHelpText": "Mută harta cu două degete",
    },
    // Fără hartă de fundal de pe internet: demo-ul trebuie să meargă și local.
    style: {
      version: 8,
      sources: {
        perimetru: { type: "geojson", data: poligon(PERIMETRU.properties.id, PERIMETRU.geometry.coordinates[0]) },
        alei: {
          type: "geojson",
          data: {
            type: "FeatureCollection",
            features: elemente("path").map((a) => ({
              type: "Feature",
              properties: { metri: a.properties.width_m, id: a.properties.id },
              geometry: { type: "LineString", coordinates: a.geometry.coordinates },
            })),
          },
        },
        porti: {
          type: "geojson",
          data: {
            type: "FeatureCollection",
            features: PORTI.map((g) => ({ type: "Feature", properties: {}, geometry: { type: "Point", coordinates: g.pct } })),
          },
        },
        puncte: {
          type: "geojson",
          data: {
            type: "FeatureCollection",
            features: PUNCTE_INTERES.map((p) => ({
              type: "Feature",
              properties: { id: p.id, categorie: p.categorie, ordine: CATEGORII.findIndex((c) => c.id === p.categorie) },
              geometry: { type: "Point", coordinates: p.pct },
            })),
          },
        },
        zone: {
          type: "geojson",
          promoteId: "id",
          data: { type: "FeatureCollection", features: ZONE_HARTA.map((z) => poligon(z.id, z.contur)) },
        },
      },
      layers: [
        { id: "perimetru", type: "fill", source: "perimetru", paint: { "fill-color": culoare("muted") } },
        {
          id: "perimetru-linie",
          type: "line",
          source: "perimetru",
          paint: { "line-color": culoare("muted-foreground"), "line-width": 1.5, "line-dasharray": [4, 3] },
        },
        {
          id: "alei",
          type: "line",
          source: "alei",
          layout: { "line-cap": "round" },
          paint: {
            "line-color": culoare("input"),
            // Lățimea reală, în metri, la orice zoom.
            "line-width": [
              "interpolate", ["exponential", 2], ["zoom"],
              10, ["*", ["get", "metri"], PX_PE_METRU * 2 ** 10],
              22, ["*", ["get", "metri"], PX_PE_METRU * 2 ** 22],
            ],
          },
        },
        {
          id: "zone",
          type: "fill",
          source: "zone",
          paint: {
            "fill-color": ["to-color", ["feature-state", "culoare"], culoare("prezis")],
            // Cu cât zona e mai plină, cu atât umplerea e mai intensă.
            "fill-opacity": ["interpolate", ["linear"], ["number", ["feature-state", "intensitate"], 0], 0, 0.06, 1, 0.6],
          },
        },
        {
          id: "zone-linie",
          type: "line",
          source: "zone",
          paint: {
            "line-color": [
              "case", ["boolean", ["feature-state", "ales"], false], culoare("foreground"),
              ["to-color", ["feature-state", "culoare"], culoare("prezis")],
            ],
            "line-width": ["case", ["boolean", ["feature-state", "ales"], false], 3, 1.5],
            "line-opacity": ["interpolate", ["linear"], ["number", ["feature-state", "intensitate"], 0], 0, 0.5, 1, 1],
          },
        },
        {
          id: "puncte",
          type: "symbol",
          source: "puncte",
          layout: {
            "icon-image": ["get", "categorie"],
            "icon-size": ["interpolate", ["linear"], ["zoom"], 14.5, 0.6, 16, 0.8, 18, 1.2],
            // Cele care nu încap se ascund și apar pe măsură ce mărești harta.
            "symbol-sort-key": ["get", "ordine"],
          },
        },
        {
          id: "porti",
          type: "circle",
          source: "porti",
          paint: {
            "circle-radius": 5,
            "circle-color": culoare("background"),
            "circle-stroke-color": culoare("muted-foreground"),
            "circle-stroke-width": 2,
          },
        },
      ],
    },
  });
}

/** Punctele se desenează pe un canvas peste hartă, ca să alunece la fiecare cadru. */
function deseneaza(canvas: HTMLCanvasElement, harta: HartaGL, lista: PunctHarta[]) {
  const { clientWidth: w, clientHeight: h } = canvas;
  const dpr = window.devicePixelRatio || 1;
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
  }
  const c = canvas.getContext("2d");
  if (!c) return;
  c.setTransform(dpr, 0, 0, dpr, 0, 0);
  c.clearRect(0, 0, w, h);
  const raza = Math.min(3.5, 1.2 + w / 1000 + Math.max(0, harta.getZoom() - 16.5));
  const puncte = lista.map((p) => ({ ...harta.project(p.pct), bilet: p.bilet }));
  const umple = (nume: string, r: number, lista: typeof puncte) => {
    c.fillStyle = culoare(nume);
    c.beginPath();
    for (const { x, y } of lista) {
      c.moveTo(x + r, y);
      c.arc(x, y, r, 0, 2 * Math.PI);
    }
    c.fill();
  };
  // Conturul închis ține punctele vizibile și peste zonele colorate intens.
  umple("background", raza + 1, puncte);
  umple("promenada", raza, puncte.filter((p) => !p.bilet));
  umple("bilet", raza, puncte.filter((p) => p.bilet));
}

export function Harta({
  zone,
  porti,
  puncte,
  server,
  filtrat,
  ales,
  onAlege,
}: {
  zone: StareZona[];
  porti: StarePoarta[];
  /** Pozițiile telefoanelor la minutul dat din seară. */
  puncte: (minut: number) => PunctHarta[];
  /** Cifrele vin de pe server: punctele alunecă singure, iar intrările sunt numărate de senzori. */
  server: boolean;
  /** Doar fanii unui artist: încărcarea zonelor nu are sens, deci zonele rămân neutre. */
  filtrat: boolean;
  ales: ZonaId | null;
  onAlege: (zona: ZonaId) => void;
}) {
  const container = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const etichete = useRef(new Map<ZonaId, HTMLElement>());
  const etichetePorti = useRef(new Map<string, HTMLElement>());
  const aseazaEtichete = useRef(() => {});
  const [harta, setHarta] = useState<HartaGL | null>(null);
  const [eroare, setEroare] = useState(false);
  const [categorie, setCategorie] = useState<CategoriePunct | null>(null);
  const [punct, setPunct] = useState<(typeof PUNCTE_INTERES)[number] | null>(null);
  const butoane = useRef(new Map<CategoriePunct, HTMLElement>());
  const alegeZona = useRef(onAlege);
  useEffect(() => {
    alegeZona.current = onAlege;
  }, [onAlege]);

  useEffect(() => {
    let inchis = false;
    let h: HartaGL | null = null;
    creeazaHarta(container.current!)
      .then((noua) => {
        h = noua;
        if (inchis) return noua.remove();
        const aseaza = () => {
          for (const [id, el] of etichete.current) {
            const { x, y } = noua.project(CENTRE.get(id)!);
            el.style.transform = `translate(${x}px, ${y}px) translate(-50%, -50%)`;
          }
          // Porțile sunt pe margine: eticheta stă deasupra lor, dar nu iese din cadru cât timp poarta se vede.
          const { clientWidth: w, clientHeight: inaltime } = noua.getContainer();
          for (const g of PORTI) {
            const el = etichetePorti.current.get(g.id);
            if (!el) continue;
            const { x, y } = noua.project(g.pct);
            const inCadru = x >= 0 && x <= w && y >= 0 && y <= inaltime;
            const stanga = Math.min(Math.max(x - el.offsetWidth / 2, 4), w - el.offsetWidth - 4);
            const sus = y - el.offsetHeight - 10;
            el.style.visibility = inCadru ? "" : "hidden";
            el.style.transform = `translate(${stanga}px, ${sus < 4 ? y + 10 : sus}px)`;
          }
        };
        aseazaEtichete.current = aseaza;
        noua.touchZoomRotate.disableRotation();
        noua.keyboard.disableRotation();
        noua.on("move", aseaza);
        noua.on("resize", () => {
          incadreaza(noua);
          aseaza();
        });
        noua.on("click", "zone", (e) => {
          if (noua.queryRenderedFeatures(e.point, { layers: ["puncte"] }).length > 0) return;
          const id = e.features?.[0]?.id;
          if (id !== undefined) alegeZona.current(String(id));
        });
        noua.on("click", (e) => {
          const id = noua.queryRenderedFeatures(e.point, { layers: ["puncte"] })[0]?.properties.id;
          setPunct(PUNCTE_INTERES.find((p) => p.id === id) ?? null);
        });
        noua.on("load", async () => {
          for (const [id, buton] of butoane.current) {
            const imagine = await pictograma(buton.querySelector("svg")!);
            if (inchis) return;
            noua.addImage(id, imagine, { pixelRatio: 2 });
          }
          incadreaza(noua);
          aseaza();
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

  // Cifrele schimbă lățimea etichetelor, deci cele de pe margine se așază din nou.
  useEffect(() => {
    if (harta) aseazaEtichete.current();
  }, [harta, porti]);

  useEffect(() => {
    if (!harta) return;
    for (const z of zone) {
      if (z.capacitate === null) continue;
      harta.setFeatureState(
        { source: "zone", id: z.id },
        {
          culoare: culoare(filtrat || z.incarcare === null ? "prezis" : nivel(z.incarcare).culoare),
          intensitate: filtrat ? 0.25 : intensitate(z.incarcare ?? 0),
          ales: z.id === ales,
        },
      );
    }
  }, [harta, zone, filtrat, ales]);

  useEffect(() => {
    if (!harta) return;
    const putinaMiscare = window.matchMedia("(prefers-reduced-motion: reduce)");
    let cadru = 0;
    let ultim = -1;
    let redeseneaza = true;
    const laMiscare = () => (redeseneaza = true);
    const pas = () => {
      const m = minutAcum();
      const minut = putinaMiscare.matches ? Math.floor(m) : m;
      if (canvas.current && (redeseneaza || server || minut !== ultim)) {
        deseneaza(canvas.current, harta, puncte(minut));
        ultim = minut;
        redeseneaza = false;
      }
      cadru = requestAnimationFrame(pas);
    };
    harta.on("move", laMiscare);
    harta.on("resize", laMiscare);
    cadru = requestAnimationFrame(pas);
    return () => {
      cancelAnimationFrame(cadru);
      harta.off("move", laMiscare);
      harta.off("resize", laMiscare);
    };
  }, [harta, puncte, server]);

  // O categorie aleasă se vede toată, chiar dacă pictogramele se suprapun.
  useEffect(() => {
    if (!harta) return;
    harta.setFilter("puncte", categorie ? ["==", ["get", "categorie"], categorie] : null);
    harta.setLayoutProperty("puncte", "icon-allow-overlap", categorie !== null);
  }, [harta, categorie]);

  const detalii = zone.find((z) => z.id === ales);

  return (
    <Card>
      <CardHeader>
        <CardTitle>Harta live</CardTitle>
        <CardDescription className="flex flex-wrap gap-x-4 gap-y-1">
          <span className="flex items-center gap-1.5">
            <i className="size-2 rounded-full bg-bilet" /> cu bilet
          </span>
          {!filtrat && (
            <span className="flex items-center gap-1.5">
              <i className="size-2 rounded-full bg-promenada" /> fără bilet
            </span>
          )}
          <span>{server ? "1 punct = 1 telefon" : `1 punct = ${SCALARE} de oameni`}</span>
          <span className="flex items-center gap-1.5">
            <DoorOpen aria-hidden className="size-3.5" /> {server ? "treceri numărate în ultimele 5 min" : "intrări în ultimele 30 min"}
          </span>
          {!filtrat && (
            <span className="flex flex-wrap items-center gap-x-3">
              <span className="flex items-center gap-1.5">
                zonă goală
                <i className="h-2.5 w-14 rounded-sm bg-linear-to-r from-lejer/10 to-lejer ring-1 ring-border" />
                mai plină
              </span>
              <span className="flex items-center gap-1.5">
                <i className="size-2.5 rounded-sm bg-aproape-plin" /> peste 80%
              </span>
              <span className="flex items-center gap-1.5">
                <i className="size-2.5 rounded-sm bg-plin" /> peste capacitate
              </span>
            </span>
          )}
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <div className="@container relative aspect-[5/4] w-full overflow-hidden rounded-lg bg-background">
          {/* MapLibre pune pe container propria poziționare, deci dimensiunea vine din părinte. */}
          <div className="absolute inset-0">
            <div ref={container} className="size-full" />
          </div>
          <canvas ref={canvas} aria-hidden className="pointer-events-none absolute inset-0 size-full" />
          <div className={cn("pointer-events-none absolute inset-0", !harta && "invisible")}>
            {zone.map((z) => {
              if (z.capacitate === null) return null;
              const n = z.incarcare === null ? null : nivel(z.incarcare);
              return (
                <button
                  key={z.id}
                  ref={(el) => {
                    if (el) etichete.current.set(z.id, el);
                    else etichete.current.delete(z.id);
                  }}
                  type="button"
                  aria-pressed={z.id === ales}
                  aria-label={`${z.nume}, oameni acum: ${afiseaza(z.oameni)}${filtrat || z.incarcare === null ? "" : `, ${procent(z.incarcare)} plină`}`}
                  onClick={() => onAlege(z.id)}
                  className={cn(
                    "pointer-events-auto absolute top-0 left-0 rounded-md bg-background/80 px-1 py-0.5 text-center text-xs leading-tight whitespace-nowrap outline-none focus-visible:ring-2 focus-visible:ring-ring @lg:px-2 @lg:py-1",
                    z.id === ales && "ring-2 ring-foreground",
                  )}
                >
                  <span className="hidden font-medium @lg:block">{z.nume}</span>
                  <span className="flex items-center justify-center gap-1 font-mono tabular-nums">
                    {filtrat || !n || z.incarcare === null ? (
                      afiseaza(z.oameni)
                    ) : (
                      <>
                        <n.Icon aria-hidden className={cn("hidden size-3 @lg:block", n.text)} />
                        {procent(z.incarcare)}
                      </>
                    )}
                  </span>
                </button>
              );
            })}
          </div>
          <ul aria-label="Intrări" className={cn("pointer-events-none absolute inset-0", !harta && "invisible")}>
            {porti.map((g) => (
              <li
                key={g.id}
                ref={(el) => {
                  if (el) etichetePorti.current.set(g.id, el);
                  else etichetePorti.current.delete(g.id);
                }}
                className="absolute top-0 left-0 flex items-center gap-1 rounded-md bg-background/80 px-1 py-0.5 text-xs leading-tight whitespace-nowrap text-muted-foreground @lg:px-1.5"
              >
                <DoorOpen aria-hidden className="size-3.5 shrink-0" />
                <span className="sr-only @lg:not-sr-only">{g.nume}</span>
                <span className="font-mono tabular-nums">{afiseaza(g.intrari)}</span>
              </li>
            ))}
          </ul>
          {eroare && (
            <p className="absolute inset-0 flex items-center justify-center p-6 text-center text-sm text-muted-foreground">
              Harta nu a pornit în acest browser. Cifrele pe zone sunt în tabelul de mai jos.
            </p>
          )}
        </div>
        <div role="group" aria-label="Puncte de interes" className="-mx-4 flex gap-1.5 overflow-x-auto px-4 py-1 sm:mx-0 sm:flex-wrap sm:overflow-visible sm:px-0">
          {CATEGORII.map((c) => (
            <Button
              key={c.id}
              ref={(el) => {
                if (el) butoane.current.set(c.id, el);
                else butoane.current.delete(c.id);
              }}
              variant={categorie === c.id ? "default" : "secondary"}
              className="h-11 shrink-0 gap-1.5 px-2.5 sm:h-9"
              aria-pressed={categorie === c.id}
              onClick={() => {
                setCategorie(categorie === c.id ? null : c.id);
                setPunct(null);
              }}
            >
              <c.Icon aria-hidden /> {c.nume} <span className="font-mono tabular-nums opacity-70">{cate(c.id)}</span>
            </Button>
          ))}
        </div>
        <div className="flex items-start gap-3">
          <p role="status" className="min-h-10 flex-1 text-sm text-muted-foreground">
            {punct ? (
              <>
                <strong className="font-medium text-foreground">{punct.nume}</strong>,{" "}
                {CATEGORII.find((c) => c.id === punct.categorie)?.nume.toLowerCase()},{" "}
                {ZONE.find((z) => z.id === punct.zona)?.nume}.
              </>
            ) : detalii ? (
              <>
                <strong className="font-medium text-foreground">{detalii.nume}</strong>,{" "}
                {detalii.bilet ? "cu bilet" : "acces liber"}. Oameni acum: {afiseaza(detalii.oameni)}
                {!filtrat && detalii.capacitate !== null && ` din ${detalii.capacitate.toLocaleString("ro-RO")}`}.
                {!filtrat && detalii.incarcareOra !== null && ` Peste o oră: ${procent(detalii.incarcareOra)} plină.`}
                {detalii.timpMediu !== null && ` Timp mediu petrecut: ${detalii.timpMediu} min.`}
              </>
            ) : (
              "Apasă pe o zonă sau pe o pictogramă pentru detalii."
            )}{" "}
            Hartă demo, nu planul oficial.
          </p>
          <div className="flex shrink-0 gap-1">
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
      </CardContent>
    </Card>
  );
}
