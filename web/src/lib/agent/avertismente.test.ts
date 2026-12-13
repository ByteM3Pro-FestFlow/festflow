import assert from "node:assert/strict";
import { test } from "node:test";
import { AVERTISMENT_FARA_PIN, AVERTISMENT_PIN_GRESIT, creeazaAvertismente } from "./avertismente.ts";

function jurnal() {
  const linii: string[] = [];
  let t = 0;
  return { linii, a: creeazaAvertismente((x) => void linii.push(x), () => t), trece: (ms: number) => void (t += ms) };
}

test("textele, exact și fără nicio valoare", () => {
  assert.equal(AVERTISMENT_FARA_PIN, "Panoul rulează fără CONTROL_PIN: comenzile către agent nu cer PIN.");
  assert.equal(AVERTISMENT_PIN_GRESIT, "PIN greșit la o comandă către agent.");
});

test("fără CONTROL_PIN: prima scriere care trece de paza originii spune o dată, pentru tot procesul", () => {
  const j = jurnal();
  j.a.dupaPaza({ status: 403, cod: "origine" }, false);
  j.a.dupaPaza({ status: 404, cod: "oprit" }, false);
  assert.deepEqual(j.linii, [], "o cerere din altă parte sau cu secțiunea oprită nu e o comandă");
  j.a.dupaPaza(null, false);
  j.a.dupaPaza(null, false);
  j.a.dupaPaza({ status: 413, cod: "prea_mare" }, false);
  assert.deepEqual(j.linii, [AVERTISMENT_FARA_PIN]);
});

test("cu CONTROL_PIN, o scriere bună nu spune nimic", () => {
  const j = jurnal();
  j.a.dupaPaza(null, true);
  assert.deepEqual(j.linii, []);
});

test("un PIN greșit: cel mult o linie pe minut", () => {
  const j = jurnal();
  j.a.dupaPaza({ status: 401, cod: "pin" }, true);
  j.trece(30_000);
  j.a.dupaPaza({ status: 401, cod: "pin" }, true);
  j.trece(29_999);
  j.a.dupaPaza({ status: 401, cod: "pin" }, true);
  assert.deepEqual(j.linii, [AVERTISMENT_PIN_GRESIT]);
  j.trece(1);
  j.a.dupaPaza({ status: 401, cod: "pin" }, true);
  assert.deepEqual(j.linii, [AVERTISMENT_PIN_GRESIT, AVERTISMENT_PIN_GRESIT]);
});

test("fără CONTROL_PIN, o scriere prea mare a trecut deja de PIN: e o comandă și spune o dată că panoul nu cere PIN", () => {
  const j = jurnal();
  j.a.dupaPaza({ status: 413, cod: "prea_mare" }, false);
  j.a.dupaPaza({ status: 413, cod: "prea_mare" }, false);
  assert.deepEqual(j.linii, [AVERTISMENT_FARA_PIN]);
  const cuPin = jurnal();
  cuPin.a.dupaPaza({ status: 413, cod: "prea_mare" }, true);
  assert.deepEqual(cuPin.linii, [], "cu PIN, o scriere prea mare nu spune nimic");
});
