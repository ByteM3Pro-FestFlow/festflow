// Testele calculului de engagement din cifrele serverului. Rulează cu `npm test` (node --test, fără dependențe).
import assert from "node:assert/strict";
import { describe, test } from "node:test";
import type { components } from "./api/schema";
import {
  type Esantion,
  type ZonaEsantion,
  adauga,
  dePromovatServer,
  engagementServer,
  esantion,
} from "./engagement-server.ts";

/** Câți oameni reprezintă un telefon în citirile de test. */
const SCALA = 5;

const zona = (id: string, telefoane: number | null, incarcare = 0.2): ZonaEsantion => ({
  id,
  nume: id,
  telefoane,
  oameni: telefoane === null ? null : telefoane * SCALA,
  incarcare: telefoane === null ? null : incarcare,
});

/** O seară citită la fiecare `pas` minute, de la `de` până la `pana` inclusiv. */
function seara(pana: number, cum: (min: number) => Omit<Esantion, "min">, de = 0, pas = 2): Esantion[] {
  let istoric: Esantion[] = [];
  for (let min = de; min <= pana; min += pas) istoric = adauga(istoric, { min, ...cum(min) });
  return istoric;
}

// Fereastra de acum la t = 120 este [90, 120), iar ora de referință este [30, 90).
const T = 120;
/** Muzeul are 100 de telefoane până la minutul 90 și `dupa` de atunci; restul locurilor libere rămân la fel. */
const scadere = (dupa: number | null, incarcare = 0.2) =>
  seara(T, (min) => ({ liber: 1000, zone: [zona("muzeu", min < 90 ? 100 : dupa, incarcare), zona("gradina", 300)] }));

const gasit = <T extends { zona: string }>(lista: T[] | null, id: string) => lista?.find((e) => e.zona === id);

describe("engagement din cifrele serverului", () => {
  test("o scădere reală, de 40%, face zona de promovat, cu oamenii pierduți rotunjiți la zeci", () => {
    const lista = dePromovatServer(scadere(60), T);
    assert.deepEqual(lista?.map((e) => e.zona), ["muzeu"]);
    assert.ok(Math.abs(lista![0].schimbare - -0.4) < 1e-9);
    // 40 de telefoane mai puțin decât era de așteptat, câte 5 oameni fiecare.
    assert.equal(lista![0].pierduti, 200);
  });

  test("35% exact ajunge la prag", () => {
    assert.deepEqual(dePromovatServer(scadere(65), T)?.map((e) => e.zona), ["muzeu"]);
  });

  test("o scădere de 34%, chiar sub prag, nu face zona de promovat", () => {
    assert.deepEqual(dePromovatServer(scadere(66), T), []);
    // Zona se măsoară, doar că nu trece pragul.
    assert.ok(Math.abs(gasit(engagementServer(scadere(66), T), "muzeu")!.schimbare - -0.34) < 1e-9);
  });

  test("când scade tot publicul la fel, nicio zonă nu are o scădere a ei", () => {
    const istoric = seara(T, (min) => {
      const k = min < 90 ? 1 : 0.5;
      return { liber: 1000 * k, zone: [zona("muzeu", 100 * k), zona("gradina", 300 * k)] };
    });
    assert.deepEqual(dePromovatServer(istoric, T), []);
    assert.ok(Math.abs(gasit(engagementServer(istoric, T), "muzeu")!.schimbare) < 1e-9);
  });

  test("o zonă la 50% din capacitate sau peste nu se promovează", () => {
    assert.deepEqual(dePromovatServer(scadere(60, 0.5), T), []);
    assert.deepEqual(dePromovatServer(scadere(60, 0.8), T), []);
    assert.deepEqual(dePromovatServer(scadere(60, 0.49), T)?.map((e) => e.zona), ["muzeu"]);
  });

  test("sub 15 telefoane în medie în ora dinainte, zona nu se măsoară", () => {
    const putine = (inainte: number) =>
      seara(T, (min) => ({ liber: 1000, zone: [zona("muzeu", min < 90 ? inainte : 0), zona("gradina", 300)] }));
    assert.equal(gasit(engagementServer(putine(14), T), "muzeu"), undefined);
    assert.deepEqual(dePromovatServer(putine(14), T), []);
    // La 15 se măsoară, iar o zonă golită scade cu 100%.
    assert.equal(gasit(dePromovatServer(putine(15), T), "muzeu")?.schimbare, -1);
  });

  test("o zonă ascunsă (sub 10 telefoane) nu intră în calcul", () => {
    // Ascunsă de la minutul 90: altfel ar fi o scădere de peste 90%.
    assert.equal(gasit(engagementServer(scadere(null), T), "muzeu"), undefined);
    assert.deepEqual(dePromovatServer(scadere(null), T), []);
    // Ascunsă într-o singură citire din ora de referință.
    const oCitire = seara(T, (min) => ({
      liber: 1000,
      zone: [zona("muzeu", min === 50 ? null : min < 90 ? 100 : 60), zona("gradina", 300)],
    }));
    assert.equal(gasit(engagementServer(oCitire, T), "muzeu"), undefined);
    // Ascunsă abia în citirea de acum.
    const acum = seara(T, (min) => ({
      liber: 1000,
      zone: [zona("muzeu", min === T ? null : min < 90 ? 100 : 60), zona("gradina", 300)],
    }));
    assert.equal(gasit(engagementServer(acum, T), "muzeu"), undefined);
    // Celelalte zone se măsoară mai departe.
    assert.ok(gasit(engagementServer(acum, T), "gradina"));
  });

  test("fără destul istoric, cardul spune „se măsoară” (null)", () => {
    // Înainte de 19:30 nu există o oră de referință întreagă.
    assert.equal(dePromovatServer(seara(80, () => ({ liber: 1000, zone: [zona("muzeu", 100)] })), 80), null);
    // Panoul deschis abia la minutul 40: ora de referință [30, 90) nu e acoperită.
    const tarziu = seara(T, (min) => ({ liber: 1000, zone: [zona("muzeu", min < 90 ? 100 : 60)] }), 40);
    assert.equal(dePromovatServer(tarziu, T), null);
    // Un gol de 20 de minute fără citiri în fereastra de acum.
    const gol = scadere(60).filter((e) => e.min <= 95 || e.min >= 115);
    assert.equal(engagementServer(gol, T), null);
    // Fără istoric deloc.
    assert.equal(dePromovatServer([], T), null);
  });

  test("misiunea se măsoară față de nivelul de dinaintea cererii, nu față de ultima oră", () => {
    const istoric = seara(200, (min) => ({ liber: 1000, zone: [zona("muzeu", min < 90 ? 100 : 60)] }));
    // Cererea a plecat la minutul 120. La 200, ultima oră a fost la fel de slabă, deci fără `fataDe` zona pare revenită.
    assert.ok(Math.abs(gasit(engagementServer(istoric, 200), "muzeu")!.schimbare) < 1e-9);
    assert.ok(Math.abs(gasit(engagementServer(istoric, 200, 120), "muzeu")!.schimbare - -0.4) < 1e-9);
  });
});

describe("istoricul citirilor", () => {
  const e = (min: number, telefoane = 100): Esantion => ({ min, liber: 1000, zone: [zona("muzeu", telefoane)] });

  test("păstrează cel mult o citire pe minut, iar ultima e mereu cea mai nouă", () => {
    let istoric = [e(10), e(12)];
    istoric = adauga(istoric, e(12.5, 90));
    assert.deepEqual(istoric.map((x) => x.min), [10, 12, 12.5]);
    istoric = adauga(istoric, e(12.8, 80));
    assert.deepEqual(istoric.map((x) => x.min), [10, 12, 12.8]);
    assert.equal(istoric.at(-1)!.zone[0].telefoane, 80);
    istoric = adauga(adauga(istoric, e(13.5)), e(14));
    assert.deepEqual(istoric.map((x) => x.min), [10, 12, 13.5, 14]);
  });

  test("o seară nouă (ceasul dă înapoi) o ia de la capăt", () => {
    assert.deepEqual(adauga([e(100), e(102)], e(0)).map((x) => x.min), [0]);
  });
});

describe("citirea din ocuparea serverului", () => {
  type Occupancy = components["schemas"]["Occupancy"];
  const cifra = (devices: number | null) =>
    devices === null ? { hidden: true } : { hidden: false, devices, people: devices * SCALA };
  const z = (zone_id: string, requires_ticket: boolean, devices: number | null, capacity = 1000) => ({
    zone_id,
    name: zone_id,
    zone_type: "attraction",
    requires_ticket,
    capacity,
    people: { total: cifra(devices), ticket: cifra(devices), promenade: cifra(devices) },
  });
  const ocupare = (total: number | null, zones: ReturnType<typeof z>[]) =>
    ({
      event_id: "demo",
      as_of: "2025-07-12T18:00:00Z",
      simulated: true,
      inside: { total: cifra(total), ticket: cifra(total), promenade: cifra(total) },
      departed_last_hour: cifra(0),
      zones,
    }) as Occupancy;

  test("locurile libere sunt incinta fără zonele cu bilet; zonele cu bilet nu se promovează", () => {
    const r = esantion(ocupare(1000, [z("arena", true, 400), z("muzeu", false, 100), z("mica", false, null)]), 90);
    assert.equal(r.liber, 600);
    assert.deepEqual(r.zone.map((x) => x.id), ["muzeu", "mica"]);
    assert.deepEqual(r.zone[0], { id: "muzeu", nume: "muzeu", telefoane: 100, oameni: 500, incarcare: 0.5 });
    // Zona ascunsă nu are nicio cifră.
    assert.deepEqual(r.zone[1], { id: "mica", nume: "mica", telefoane: null, oameni: null, incarcare: null });
  });

  test("când tot publicul din incintă e ascuns, totalul nu se știe", () => {
    assert.equal(esantion(ocupare(null, [z("muzeu", false, null)]), 5).liber, null);
  });
});
