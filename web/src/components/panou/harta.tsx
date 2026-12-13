"use client";

import "maplibre-gl/dist/maplibre-gl.css";
import type { Map as HartaGL } from "maplibre-gl";
import { Beer, BriefcaseMedical, FerrisWheel, Handshake, Info, ShoppingBag, Toilet, Utensils } from "lucide-react";
import { INTRARE, type Inele, LATIME_INEL, PRAGURI, cerc } from "@/lib/inele";
import { CADRU, type CategoriePunct, PERIMETRU, PORTI, PUNCTE_INTERES, type Punct, ZONE, ZONE_APROPIERE, elemente } from "@/lib/harta";

/** Harta oficială e rotită față de nord; așa zonele stau drepte pe ecran. */
export const ROTIRE = 20;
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

/** Drumul: inelul de 5 km încape în cadru, cu puțin loc în jur. */
export function incadreazaDrum(harta: HartaGL, duration = 0) {
  const { clientWidth: w, clientHeight: h } = harta.getContainer();
  if (!w || !h) return;
  // Pe un ecran îngust, inelul de 5 km ar ajunge sub comutatorul din colț, deci coboară puțin.
  const sus = w < 640 ? 56 : 0;
  harta.easeTo({
    center: INTRARE,
    zoom: Math.log2(Math.min(w, h - sus) / (2.12 * PRAGURI[0] * PX_PE_METRU)),
    offset: [0, sus / 2],
    duration,
  });
}

/** Straturile drumului; se văd doar cât harta arată drumul. */
export const STRATURI_DRUM = ["inele", "inele-linie", "apropiere", "apropiere-linie", "intrare"];
/** Straturile incintei care, micșorate la 5 km, ar fi doar o pată. */
export const STRATURI_DOAR_INCINTA = ["zone-halou", "porti"];

/** Benzile dintre cercuri. Cu cât sunt mai mulți oameni pe un inel, cu atât banda lui e mai intensă. */
export function benziInele(inele: Inele["rings"]) {
  const oameni = (prag: number) => {
    const e = inele.find((r) => r.distance_m === prag)?.on_the_way;
    // Un grup ascuns are între 1 și 9 telefoane: se vede slab, dar nu ca un inel gol.
    return !e ? 0 : e.hidden ? -1 : (e.people ?? 0);
  };
  const maxim = Math.max(1, ...PRAGURI.map(oameni));
  return {
    type: "FeatureCollection" as const,
    features: PRAGURI.map((prag) => ({
      type: "Feature" as const,
      properties: { prag, tarie: oameni(prag) < 0 ? 0.12 : oameni(prag) / maxim },
      geometry: {
        type: "Polygon" as const,
        coordinates: [cerc(prag), ...(prag > LATIME_INEL ? [cerc(prag - LATIME_INEL).reverse()] : [])],
      },
    })),
  };
}

/** Cercurile sunt geometrie pe hartă, deci au metri reali la orice zoom. */
export function adaugaInele(harta: HartaGL) {
  harta.addSource("inele", { type: "geojson", data: benziInele([]) });
  harta.addSource("inele-cercuri", {
    type: "geojson",
    data: {
      type: "FeatureCollection",
      features: PRAGURI.map((prag) => ({ type: "Feature", properties: { prag }, geometry: { type: "LineString", coordinates: cerc(prag) } })),
    },
  });
  harta.addSource("intrare", { type: "geojson", data: { type: "Feature", properties: {}, geometry: { type: "Point", coordinates: INTRARE } } });
  const ascuns = { visibility: "none" } as const;
  harta.addLayer(
    {
      id: "inele",
      type: "fill",
      source: "inele",
      layout: ascuns,
      paint: { "fill-color": culoare("bilet"), "fill-opacity": ["interpolate", ["linear"], ["get", "tarie"], 0, 0.02, 1, 0.42] },
    },
    "perimetru",
  );
  harta.addLayer(
    {
      id: "inele-linie",
      type: "line",
      source: "inele-cercuri",
      layout: ascuns,
      paint: { "line-color": culoare("foreground"), "line-opacity": 0.32, "line-width": 1.2, "line-dasharray": [3, 4] },
    },
    "perimetru",
  );
  // Zonele de apropiere din hartă, plate, cu contur: de unde vin oamenii spre fiecare intrare. Fără ele, sursa e goală.
  harta.addSource("apropiere", {
    type: "geojson",
    data: { type: "FeatureCollection", features: ZONE_APROPIERE.map((z) => poligon(z.id, z.contur)) },
  });
  harta.addLayer({ id: "apropiere", type: "fill", source: "apropiere", layout: ascuns, paint: { "fill-color": culoare("bilet"), "fill-opacity": 0.08 } });
  harta.addLayer({
    id: "apropiere-linie",
    type: "line",
    source: "apropiere",
    layout: ascuns,
    paint: { "line-color": culoare("bilet"), "line-opacity": 0.85, "line-width": 1.5 },
  });
  harta.addLayer({
    id: "intrare",
    type: "circle",
    source: "intrare",
    layout: ascuns,
    paint: { "circle-radius": 4, "circle-color": culoare("foreground"), "circle-stroke-color": culoare("background"), "circle-stroke-width": 2 },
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
