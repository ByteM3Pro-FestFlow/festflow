"use client";

import "maplibre-gl/dist/maplibre-gl.css";
import type { Map as HartaGL } from "maplibre-gl";
import { Beer, BriefcaseMedical, FerrisWheel, Handshake, Info, ShoppingBag, Toilet, Utensils } from "lucide-react";
import { CADRU, type CategoriePunct, PERIMETRU, PORTI, PUNCTE_INTERES, type Punct, ZONE, elemente } from "@/lib/harta";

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

/** În ordinea importanței: când nu încap toate pe hartă, primele rămân. */
export const CATEGORII: { id: CategoriePunct; nume: string; Icon: typeof Toilet }[] = [
  { id: "medical", nume: "Medical", Icon: BriefcaseMedical },
  { id: "toilet", nume: "Toalete", Icon: Toilet },
  { id: "activation", nume: "Activări", Icon: Handshake },
  { id: "attraction", nume: "Experiențe", Icon: FerrisWheel },
  { id: "service", nume: "Servicii", Icon: Info },
  { id: "drink", nume: "Băuturi", Icon: Beer },
  { id: "food", nume: "Mâncare", Icon: Utensils },
  { id: "shop", nume: "Magazine", Icon: ShoppingBag },
];
export const cate = (c: CategoriePunct) => PUNCTE_INTERES.filter((p) => p.categorie === c).length;

/** Pictograma din butonul categoriei, desenată pe un fond închis, ca imagine pentru hartă. */
export async function pictograma(svg: SVGElement) {
  const copie = svg.cloneNode(true) as SVGElement;
  copie.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  copie.setAttribute("stroke", culoare("muted-foreground"));
  copie.setAttribute("width", "26");
  copie.setAttribute("height", "26");
  const img = new Image();
  img.src = `data:image/svg+xml,${encodeURIComponent(copie.outerHTML)}`;
  await img.decode();
  const c = Object.assign(document.createElement("canvas"), { width: 40, height: 40 }).getContext("2d")!;
  c.beginPath();
  c.roundRect(1, 1, 38, 38, 19);
  c.fillStyle = culoare("card");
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
        { id: "perimetru", type: "fill", source: "perimetru", paint: { "fill-color": culoare("foreground"), "fill-opacity": 0.02 } },
        {
          id: "perimetru-linie",
          type: "line",
          source: "perimetru",
          paint: { "line-color": culoare("foreground"), "line-opacity": 0.2, "line-width": 1.2, "line-dasharray": [3, 5] },
        },
        {
          id: "alei",
          type: "line",
          source: "alei",
          layout: { "line-cap": "round" },
          paint: {
            "line-color": culoare("accent"),
            // Lățimea reală, în metri, la orice zoom.
            "line-width": [
              "interpolate", ["exponential", 2], ["zoom"],
              10, ["*", ["get", "metri"], PX_PE_METRU * 2 ** 10],
              22, ["*", ["get", "metri"], PX_PE_METRU * 2 ** 22],
            ],
          },
        },
        {
          // Haloul din jurul zonelor pline.
          id: "zone-halou",
          type: "line",
          source: "zone",
          paint: {
            "line-color": ["to-color", ["feature-state", "culoare"], culoare("prezis")],
            "line-width": 26,
            "line-blur": 24,
            "line-opacity": ["interpolate", ["linear"], ["number", ["feature-state", "intensitate"], 0], 0.4, 0, 1, 0.5],
          },
        },
        {
          id: "zone",
          type: "fill",
          source: "zone",
          paint: {
            "fill-color": ["to-color", ["feature-state", "culoare"], culoare("prezis")],
            // Cu cât zona e mai plină, cu atât umplerea e mai intensă.
            "fill-opacity": ["interpolate", ["linear"], ["number", ["feature-state", "intensitate"], 0], 0, 0.04, 1, 0.34],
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
            "line-width": ["case", ["boolean", ["feature-state", "ales"], false], 2, 1],
            "line-opacity": ["interpolate", ["linear"], ["number", ["feature-state", "intensitate"], 0], 0, 0.35, 1, 0.9],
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
