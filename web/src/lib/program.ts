// Programul Main Stage din docs/02, ziua 3. Minutele se numără de la 18:00.
export const SEARA_MIN = 720;

export type Artist = { id: string; nume: string; start: number; final: number; popularitate: number };

const brut: [string, string, number, number][] = [
  ["badd-g", "Badd G", 0, 2],
  ["candyboii", "Candyboii", 30, 3],
  ["killa-fonic", "Killa Fonic", 65, 8],
  ["oscar", "Oscar", 130, 7],
  ["nav", "NAV", 190, 8],
  ["lil-tecca", "Lil Tecca", 265, 11],
  ["asap-rocky", "A$AP Rocky", 360, 24],
  ["lil-baby", "Lil Baby", 450, 14],
  ["albert-nbn", "Albert NBN", 525, 8],
  ["nle-choppa", "NLE Choppa", 560, 7],
  ["lil-pump", "Lil Pump", 605, 5],
  ["ian", "IAN", 660, 5],
];

export const ARTISTI: Artist[] = brut.map(([id, nume, start, popularitate], i) => ({
  id,
  nume,
  start,
  final: brut[i + 1]?.[2] ?? SEARA_MIN,
  popularitate,
}));

/** 250 -> "22:10" */
export function ora(min: number) {
  const m = (18 * 60 + Math.floor(min)) % 1440;
  return `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
}
