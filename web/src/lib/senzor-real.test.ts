import assert from "node:assert/strict";
import { test } from "node:test";
import type { components } from "./api/schema";
import { precizieSenzor, textCalibrare, textDeduse } from "./senzor-real.ts";
import { randuriSenzori } from "./senzori.ts";

type Senzor = components["schemas"]["SensorCount"];

const real = (x: Partial<Senzor> = {}): Senzor => ({
  sensor_id: "poarta-principala-real",
  name: "Poarta principală",
  gate_id: "poarta-principala",
  location: { lat: 46.5, lon: 23.4 },
  virtual: false,
  status: "ok",
  total: 200,
  total_in: 150,
  total_out: 50,
  ...x,
});

const calibrare = { measured_on: "2026-12-13", sample_passes: 50, error_percent: 4 };

test("senzor real fără câmpurile noi: doar „Necalibrat”", () => {
  assert.deepEqual(precizieSenzor(real()), { acum: undefined, calibrare: "Necalibrat", deduse: undefined, minim: false });
});

test("senzor real cu toate câmpurile", () => {
  assert.deepEqual(precizieSenzor(real({ people_now: 2, inferred_total: 24, saturated: true, calibration: calibrare })), {
    acum: "În trecere acum: 2",
    calibrare: "Calibrat pe 13 dec.: eroare 4% pe 50 de treceri",
    deduse: "12% din treceri sunt deduse",
    minim: true,
  });
});

test("zero oameni în trecere se arată", () => {
  assert.equal(precizieSenzor(real({ people_now: 0 }))?.acum, "În trecere acum: 0");
});

test("fără semnal: fără „În trecere acum”, calibrarea și trecerile deduse rămân", () => {
  const p = precizieSenzor(real({ status: "no_data", people_now: 1, inferred_total: 10, calibration: calibrare }));
  assert.equal(p?.acum, undefined);
  assert.equal(p?.calibrare, "Calibrat pe 13 dec.: eroare 4% pe 50 de treceri");
  assert.equal(p?.deduse, "5% din treceri sunt deduse");
});

test("necalibrat și numărătoare minimă", () => {
  const p = precizieSenzor(real({ saturated: true }));
  assert.equal(p?.calibrare, "Necalibrat");
  assert.equal(p?.minim, true);
  assert.equal(precizieSenzor(real({ saturated: false }))?.minim, false);
});

test("trecerile deduse: zero, rotunjire, fără total", () => {
  assert.equal(textDeduse(0, 200), "Nicio trecere dedusă");
  assert.equal(textDeduse(1, 8), "13% din treceri sunt deduse");
  assert.equal(textDeduse(1, 3), "33% din treceri sunt deduse");
  assert.equal(textDeduse(1, 1000), "Sub 1% din treceri sunt deduse");
  assert.equal(textDeduse(5, 5), "100% din treceri sunt deduse");
  assert.equal(textDeduse(5, 0), undefined);
  assert.equal(textDeduse(5, undefined), undefined);
  assert.equal(textDeduse(undefined, 100), undefined);
});

test("calibrarea: plural, zecimală cu virgulă, ziua fără alunecare", () => {
  const cu = (sample_passes: number, error_percent = 4) => textCalibrare({ measured_on: "2026-01-01", sample_passes, error_percent });
  assert.deepEqual(
    [1, 2, 19, 20, 101].map((n) => cu(n)),
    ["1 trecere", "2 treceri", "19 treceri", "20 de treceri", "101 treceri"].map((t) => `Calibrat pe 1 ian.: eroare 4% pe ${t}`),
  );
  assert.equal(cu(50, 4.25), "Calibrat pe 1 ian.: eroare 4,3% pe 50 de treceri");
  assert.equal(cu(50, 0), "Calibrat pe 1 ian.: eroare 0% pe 50 de treceri");
});

test("senzorul simulat nu primește niciun rând nou", () => {
  const virtual = real({ sensor_id: "v", virtual: true, people_now: 2, inferred_total: 3, saturated: true, calibration: calibrare });
  assert.equal(precizieSenzor(virtual), undefined);
  const r = randuriSenzori({ event_id: "e", evening: "2026-12-12", as_of: "2026-12-12T20:00:00Z", simulated: true, sensors: [virtual, real()] });
  assert.equal(r[0].real, true);
  assert.equal(r[0].precizie?.calibrare, "Necalibrat");
  assert.equal(r[1].precizie, undefined);
});
