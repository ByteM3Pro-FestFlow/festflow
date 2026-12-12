// Drumul pe alei dintre două zone, pentru angajatul chemat în altă parte.
import { CENTRE } from "@/components/panou/harta";
import { PERIMETRU, type Punct, type ZonaId, elemente } from "./harta";

/** Aceeași viteză de pieton ca telefoanele din simulare (`trasee.ts`). */
const METRI_PE_MINUT = 75;

// Coordonate locale în metri, față de primul punct al perimetrului.
const [LON0, LAT0] = PERIMETRU.geometry.coordinates[0][0];
const M_LAT = 111_132;
const M_LON = 111_320 * Math.cos((LAT0 * Math.PI) / 180);
export const inMetri = ([lon, lat]: Punct): Punct => [(lon - LON0) * M_LON, (lat - LAT0) * M_LAT];
const lungime = (linie: Punct[]) =>
  linie.slice(1).reduce((s, p, i) => {
    const [a, b] = [inMetri(linie[i]), inMetri(p)];
    return s + Math.hypot(a[0] - b[0], a[1] - b[1]);
  }, 0);

const noduri = elemente("path_node").map((n) => ({ zona: n.properties.zone_id, pct: n.geometry.coordinates }));
const index = new Map(elemente("path_node").map((n, i) => [n.properties.id, i]));
const alei = elemente("path").flatMap(({ properties: p, geometry }) => {
  const [a, b] = [index.get(p.from), index.get(p.to)];
  return a === undefined || b === undefined ? [] : [{ a, b, linie: geometry.coordinates, metri: lungime(geometry.coordinates) }];
});

// Floyd–Warshall: graful are câteva zeci de noduri.
const cost = noduri.map((_, i) => noduri.map((_, j) => (i === j ? 0 : Infinity)));
const urmatorul = noduri.map(() => noduri.map((_, j) => j));
for (const { a, b, metri } of alei) cost[a][b] = cost[b][a] = Math.min(cost[a][b], metri);
for (let k = 0; k < noduri.length; k++)
  for (let i = 0; i < noduri.length; i++)
    for (let j = 0; j < noduri.length; j++)
      if (cost[i][k] + cost[k][j] < cost[i][j]) {
        cost[i][j] = cost[i][k] + cost[k][j];
        urmatorul[i][j] = urmatorul[i][k];
      }

const intrari = (zona: ZonaId) => noduri.flatMap((n, i) => (n.zona === zona ? [i] : []));

export type Drum = { metri: number; minute: number; linie: Punct[] };

/**
 * Cel mai scurt drum pe alei, din mijlocul unei zone în mijlocul celeilalte.
 * `null` când un capăt nu e o zonă cu intrare pe alei: promenada sau un angajat fără zonă fixă.
 */
export function drumIntre(de: ZonaId, la: ZonaId): Drum | null {
  const [start, final] = [CENTRE.get(de), CENTRE.get(la)];
  if (!start || !final || de === la) return null;
  let ales: { a: number; b: number; metri: number } | null = null;
  for (const a of intrari(de))
    for (const b of intrari(la)) {
      const metri = lungime([start, noduri[a].pct]) + cost[a][b] + lungime([noduri[b].pct, final]);
      if (metri < (ales?.metri ?? Infinity)) ales = { a, b, metri };
    }
  if (!ales) return null;
  const linie: Punct[] = [start, noduri[ales.a].pct];
  for (let i = ales.a; i !== ales.b; ) {
    const j = urmatorul[i][ales.b];
    const alee = alei.find((x) => (x.a === i && x.b === j) || (x.a === j && x.b === i));
    if (!alee) return null;
    // Aleea își păstrează curbele; se parcurge invers când e desenată din celălalt capăt.
    linie.push(...(alee.a === i ? alee.linie : alee.linie.toReversed()).slice(1));
    i = j;
  }
  linie.push(final);
  return { metri: ales.metri, minute: Math.max(1, Math.round(ales.metri / METRI_PE_MINUT)), linie };
}
