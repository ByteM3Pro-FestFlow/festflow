import assert from "node:assert/strict";
import { test } from "node:test";
import type { components } from "./api/schema.d.ts";
import { type Stand, csv, deStiut, durata, factorScalare, procent, randuriStanduri, randuriZone, standuriDin, timpMediuInZone } from "./business.ts";

type Scheme = components["schemas"];
const cifra = (people: number, devices: number) => ({ hidden: false, people, devices });
const parti = (t: Scheme["Estimate"]) => ({ total: t, ticket: t, promenade: t });

const occupancy = {
  event_id: "e",
  as_of: "2025-07-12T19:40:00Z",
  simulated: true,
  inside: parti(cifra(5200, 1300)),
  departed_last_hour: cifra(0, 0),
  zones: [
    { zone_id: "arena", name: "Arena", zone_type: "stage", requires_ticket: true, capacity: 30000, people: parti(cifra(2400, 600)), load: 0.08, trend: "up" },
    { zone_id: "bar", name: "Bar", zone_type: "bar", requires_ticket: false, people: parti({ hidden: true }) },
  ],
} as Scheme["Occupancy"];
const dwell = {
  event_id: "e",
  evening: "2025-07-12",
  as_of: "2025-07-12T19:40:00Z",
  simulated: true,
  zones: [
    { zone_id: "arena", name: "Arena", zone_type: "stage", hidden: false, visits: 900, devices: 700, avg_seconds: 3900, median_seconds: 3300 },
    { zone_id: "food", name: "Food", zone_type: "stand", hidden: false, visits: 300, devices: 250, avg_seconds: 1300, median_seconds: 900 },
    { zone_id: "bar", name: "Bar", zone_type: "bar", hidden: true },
    { zone_id: "gol", name: "Gol", zone_type: "attraction", hidden: false, visits: 0, devices: 0 },
  ],
} as Scheme["Dwell"];

test("partea unei zone este timpul ei din timpul zonelor vizibile; zona ascunsă rămâne pe dinafară", () => {
  const r = Object.fromEntries(randuriZone(dwell, occupancy).map((z) => [z.id, z]));
  // 900 × 3900 = 3.510.000; 300 × 1300 = 390.000; total 3.900.000
  assert.equal(r.arena.parte, 0.9);
  assert.equal(r.food.parte, 0.1);
  assert.equal(r.gol.parte, 0);
  assert.equal(r.bar.ascuns, true);
  assert.deepEqual([r.bar.vizite, r.bar.vizitatori, r.bar.medie, r.bar.parte, r.bar.acum], [null, null, null, null, null]);
  // 5200 de oameni pe 1300 de telefoane: fiecare telefon ține locul a 4 oameni.
  assert.equal(factorScalare(occupancy), 4);
  assert.equal(r.arena.vizitatori, 2800);
  assert.equal(r.arena.bilet, true);
  assert.deepEqual(timpMediuInZone(Object.values(r)), { secunde: 3_900_000 / 1200, vizite: 1200, zone: 2 });
});

test("fără factor de scalare, vizitatorii rămân necunoscuți, nu ghiciți", () => {
  const ascuns = { ...occupancy, inside: parti({ hidden: true }) } as Scheme["Occupancy"];
  assert.equal(factorScalare(ascuns), null);
  assert.equal(factorScalare({ ...occupancy, inside: parti(cifra(27, 9)) } as Scheme["Occupancy"]), null);
  const arena = randuriZone(dwell, ascuns).find((z) => z.id === "arena");
  assert.deepEqual([arena?.vizitatori, arena?.telefoane], [null, 700]);
});

const senzori = [
  { id: "s1", poi_id: "bar-01", name: "Bar", category: "drink", mode: "queue", zone_id: "arena" },
  { id: "s2", poi_id: "bar-02", name: "Bar", category: "drink", mode: "queue", zone_id: "arena", brand: "Ursus" },
  { id: "s3", poi_id: "partener-ursus", name: "Ursus Cooler", category: "activation", mode: "interest", zone_id: "perimetru", brand: "Ursus" },
];
const stare = {
  clock: { running: true, local: "22:40" },
  sensors: {
    queue: 15,
    served: 1000,
    abandoned: 215,
    longest: { id: "s1", wait_s: 540 },
    kinds: [{ id: "drink", label: "Băuturi", mode: "queue", sensors: 2, queue: 15, served: 700, served_30m: 90, abandoned: 210, wait_s: 540, max_wait_s: 700 }],
    // [queue, wait_s, served, served_30m, abandoned, nearby, servers, open]
    rows: [
      [12, 540, 410, 50, 210, 300, 3, 1],
      [3, 60, 290, 40, 0, 80, 3, 0],
      [0, 30, 300, 25, 5, 40, 1, 1],
    ],
  },
};

test("senzorii se unesc cu rândurile lor, în ordine", () => {
  const s = standuriDin(senzori, stare);
  assert.equal(s.stare, "ok");
  if (s.stare !== "ok") return;
  assert.deepEqual(s.lista.map((x) => [x.nume, x.opriri, x.pierduti, x.deschis]), [["Bar 1", 410, 210, true], ["Bar 2", 290, 0, false], ["Ursus Cooler", 300, 5, true]]);
  assert.equal(s.ora, "22:40");
  assert.deepEqual(s.ceaMaiLunga, { id: "s1", secunde: 540 });
  assert.equal(standuriDin([], stare).stare, "fara-senzori");
  assert.equal(standuriDin(senzori, { clock: {} }).stare, "fara-senzori");
});

test("gruparea adună locațiile și reface rata din sume, doar pe cozile servite", () => {
  const s = standuriDin(senzori, stare);
  if (s.stare !== "ok") return assert.fail();
  const nume = (id: string) => id;
  const pe = (g: "locatie" | "brand" | "zona", lista: Stand[] = s.lista) => Object.fromEntries(randuriStanduri(lista, g, null, "", nume, nume).map((r) => [r.nume, r]));
  const brand = pe("brand");
  assert.deepEqual(Object.keys(brand).sort(), ["Fără brand", "Ursus"]);
  // Ursus: barul 2 (290 serviți, 0 pierduți) și activarea (300 de opriri, fără coadă servită).
  assert.deepEqual([brand.Ursus.locatii, brand.Ursus.deschise, brand.Ursus.opriri, brand.Ursus.pierduti, brand.Ursus.rata, brand.Ursus.asteptare], [2, 1, 590, 0, 0, 60]);
  const zona = pe("zona");
  assert.deepEqual([zona.arena.opriri, zona.arena.pierduti, zona.arena.rata], [700, 210, 210 / 910]);
  assert.deepEqual([zona.perimetru.pierduti, zona.perimetru.rata, zona.perimetru.asteptare], [null, null, null]);
  assert.equal(randuriStanduri(s.lista, "locatie", "activation", "", nume, nume).length, 1);
  assert.deepEqual(randuriStanduri(s.lista, "locatie", null, "ursus", nume, nume).map((r) => r.nume), ["Bar 2", "Ursus Cooler"]);
});

test("propozițiile vin doar cu date în spate", () => {
  assert.deepEqual(deStiut([], null, (id) => id), []);
  const s = standuriDin(senzori, stare);
  const fraze = deStiut(randuriZone(dwell, occupancy), s, (id) => id);
  assert.equal(fraze[0], "Bar 1 (arena) pierde 34% din clienți la coadă: 210 din 620. Așteptarea de acum: 9 min.");
  assert.equal(fraze[1], "Bar 2 (arena) este închis, deși 80 vizitatori îl au acum cel mai aproape.");
  assert.match(fraze[2], /^Arena adună 90% din timpul petrecut de public în zone: 900 vizite a câte 1 h 05 min în medie\.$/);
  assert.equal(fraze.length, 4);
});

test("formate", () => {
  assert.deepEqual([durata(45), durata(725), durata(3900), durata(3600)], ["45 s", "12 min", "1 h 05 min", "1 h 00 min"]);
  assert.deepEqual([procent(0.342), procent(0.086), procent(0)], ["34%", "8,6%", "0%"]);
  assert.equal(csv(["Zonă", "Vizite"], [["A;B", 3], ['zis "da"', null]]), 'Zonă;Vizite\r\n"A;B";3\r\n"zis ""da""";\r\n');
});
