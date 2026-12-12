// Cum se mișcă telefoanele simulate: stau într-o zonă sau merg pe alei, cu viteză de pieton.
// Ține doar de simulare; panoul real primește pozițiile gata făcute, din fluxul live.
import { PERIMETRU, PROMENADA, type Punct, ZONE, type ZonaId, elemente } from "./harta";

const METRI_PE_MINUT = 75;

// Coordonate locale în metri, față de primul punct al perimetrului.
const [LON0, LAT0] = PERIMETRU.geometry.coordinates[0][0];
const M_LAT = 111_132;
const M_LON = 111_320 * Math.cos((LAT0 * Math.PI) / 180);
const inMetri = ([lon, lat]: Punct): Punct => [(lon - LON0) * M_LON, (lat - LAT0) * M_LAT];
const inGrade = (x: number, y: number): Punct => [LON0 + x / M_LON, LAT0 + y / M_LAT];
const distanta = (a: Punct, b: Punct) => Math.hypot(a[0] - b[0], a[1] - b[1]);

const noduri = elemente("path_node").map((n) => ({
  id: n.properties.id,
  zona: n.properties.zone_id,
  pct: inMetri(n.geometry.coordinates),
}));
const nod = new Map(noduri.map((n, i) => [n.id, i]));
const alei = elemente("path").map(({ properties: p }) => ({
  a: nod.get(p.from)!,
  b: nod.get(p.to)!,
  promenada: p.path_type === "promenade",
  latime: p.width_m,
}));

// Floyd–Warshall: graful are câteva zeci de noduri.
const drum = noduri.map((_, i) => noduri.map((_, j) => (i === j ? 0 : Infinity)));
const urmatorul = noduri.map(() => noduri.map((_, j) => j));
for (const { a, b } of alei) drum[a][b] = drum[b][a] = distanta(noduri[a].pct, noduri[b].pct);
for (let k = 0; k < noduri.length; k++)
  for (let i = 0; i < noduri.length; i++)
    for (let j = 0; j < noduri.length; j++)
      if (drum[i][k] + drum[k][j] < drum[i][j]) {
        drum[i][j] = drum[i][k] + drum[k][j];
        urmatorul[i][j] = urmatorul[i][k];
      }

/** Un loc în care stă cineva și nodurile prin care se poate pleca din el. */
type Loc = { zona: ZonaId; pct: Punct; iesiri: number[]; poarta?: string };
export type Etapa = { zona: ZonaId; de: number; pana: number; dela: Loc; la: Loc };

const contururi = new Map(ZONE.map((z) => [z.id, z.contur.map(inMetri)]));
const intrari = new Map(ZONE.map((z) => [z.id, noduri.flatMap((n, i) => (n.zona === z.id ? [i] : []))]));
const aleiPromenada = alei.filter((a) => a.promenada);
const porti = intrari.get(PROMENADA)!;

function inPoligon([x, y]: Punct, p: Punct[]) {
  let inauntru = false;
  for (let i = 0, j = p.length - 1; i < p.length; j = i++) {
    const [xi, yi] = p[i];
    const [xj, yj] = p[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inauntru = !inauntru;
  }
  return inauntru;
}

function locIn(zona: ZonaId, r: () => number): Loc {
  if (zona === PROMENADA) {
    const { a, b, latime } = aleiPromenada[Math.floor(r() * aleiPromenada.length)];
    const [p, q] = [noduri[a].pct, noduri[b].pct];
    const f = r();
    const lateral = ((r() - 0.5) * latime) / distanta(p, q);
    const pct: Punct = [
      p[0] + (q[0] - p[0]) * f - (q[1] - p[1]) * lateral,
      p[1] + (q[1] - p[1]) * f + (q[0] - p[0]) * lateral,
    ];
    return { zona, pct, iesiri: [a, b] };
  }
  const contur = contururi.get(zona)!;
  const xs = contur.map((c) => c[0]);
  const ys = contur.map((c) => c[1]);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  let pct: Punct;
  do pct = [x0 + r() * (x1 - x0), y0 + r() * (y1 - y0)];
  while (!inPoligon(pct, contur));
  return { zona, pct, iesiri: intrari.get(zona)! };
}

const poarta = (r: () => number): Loc => {
  const i = porti[Math.floor(r() * porti.length)];
  return { zona: PROMENADA, pct: noduri[i].pct, iesiri: [i], poarta: noduri[i].id };
};

/** Cel mai scurt drum între două locuri, ca pereche de noduri și lungime. */
function ruta(dela: Loc, la: Loc) {
  let best = { a: dela.iesiri[0], b: la.iesiri[0], lungime: Infinity };
  for (const a of dela.iesiri)
    for (const b of la.iesiri) {
      const lungime = distanta(dela.pct, noduri[a].pct) + drum[a][b] + distanta(noduri[b].pct, la.pct);
      if (lungime < best.lungime) best = { a, b, lungime };
    }
  return best;
}
const durata = (dela: Loc, la: Loc) => ruta(dela, la).lungime / METRI_PE_MINUT;

/** Seara unui telefon: intră pe o poartă, merge unde vrea la fiecare moment, iese pe o poartă. */
export function itinerar(soseste: number, pleaca: number, destinatie: (t: number) => ZonaId, r: () => number): Etapa[] {
  if (!Number.isFinite(soseste)) return [];
  const etape: Etapa[] = [];
  const iesire = poarta(r);
  let loc = poarta(r);
  let t = soseste;
  let laPoarta = true;
  for (;;) {
    const zona = destinatie(t);
    if (laPoarta || zona !== loc.zona) {
      const tinta = locIn(zona, r);
      const sosire = t + durata(loc, tinta);
      if (sosire + durata(tinta, iesire) > pleaca) break;
      etape.push({ zona: PROMENADA, de: t, pana: sosire, dela: loc, la: tinta });
      loc = tinta;
      t = sosire;
      laPoarta = false;
    }
    const plecare = pleaca - durata(loc, iesire);
    let pana = t;
    while (pana < plecare && destinatie(pana) === loc.zona) pana += 2;
    pana = Math.min(pana, plecare);
    if (pana > t) etape.push({ zona: loc.zona, de: t, pana, dela: loc, la: loc });
    t = pana;
    if (t >= plecare) break;
  }
  etape.push({ zona: PROMENADA, de: t, pana: pleaca, dela: loc, la: iesire });
  return etape;
}

const linii = new WeakMap<Etapa, { puncte: Punct[]; lungime: number }>();
function linie(e: Etapa) {
  let l = linii.get(e);
  if (!l) {
    const { a, b, lungime } = ruta(e.dela, e.la);
    const puncte = [e.dela.pct, noduri[a].pct];
    for (let n = a; n !== b; ) puncte.push(noduri[(n = urmatorul[n][b])].pct);
    puncte.push(e.la.pct);
    linii.set(e, (l = { puncte, lungime }));
  }
  return l;
}

/** Poziția la momentul t. `abatere`, între -1 și 1, răsfiră oamenii pe lățimea aleii. */
export function pozitie(e: Etapa, t: number, abatere: number): Punct {
  if (e.dela === e.la) return inGrade(...e.la.pct);
  const { puncte, lungime } = linie(e);
  const parcurs = Math.min(1, Math.max(0, (t - e.de) / (e.pana - e.de)));
  let ramas = parcurs * lungime;
  // Abaterea crește treptat la plecare și scade la sosire, ca punctul să nu sară.
  const d = abatere * 5 * Math.min(1, (parcurs * lungime) / 10, ((1 - parcurs) * lungime) / 10);
  for (let i = 1; i < puncte.length; i++) {
    const [p, q] = [puncte[i - 1], puncte[i]];
    const l = distanta(p, q);
    if (ramas <= l && l > 0) return inGrade(p[0] + ((q[0] - p[0]) * ramas) / l + d, p[1] + ((q[1] - p[1]) * ramas) / l + d);
    ramas -= l;
  }
  return inGrade(...e.la.pct);
}
