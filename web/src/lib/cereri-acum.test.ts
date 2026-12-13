import assert from "node:assert/strict";
import { test } from "node:test";
import type { Cerere } from "./cereri";
import { cereriAcum, deschiseAdmin } from "./cereri-acum.ts";

const redistribuire: Cerere = {
  id: 1,
  zona: "sala-comedie",
  numeZona: "The Fool",
  trimisa: 200,
  grupuri: [{ de: "arena", nume: "Nibiru Arena", cati: 1, intrebati: 80 }],
  raspunsuri: [],
  inchisa: null,
};
const promovare: Cerere = { ...redistribuire, id: 2, zona: "muzeul-planetelor", numeZona: "Muzeul Planetelor", promovare: { numeLoc: "Promenada Nibiru", terminata: false } };

// Secvența verificării: serverul nu are tabloul (404), adminul întreabă echipa din calculul panoului, apoi tabloul apare
// (`operations_updated`), apoi dispare din nou.
test("o cerere de redistribuire din calculul panoului nu există pentru ecran cât personalul vine de pe server", () => {
  const cereri = [redistribuire, promovare];
  // 404: calculul panoului, cererea se vede și se numără.
  assert.deepEqual(cereriAcum(cereri, false), cereri);
  assert.equal(deschiseAdmin(cereriAcum(cereri, false)), 2);
  // Tabloul apare: rămâne doar promovarea; insigna „Acum” numără doar ce se vede.
  const peServer = cereriAcum(cereri, true);
  assert.deepEqual(peServer, [promovare]);
  assert.equal(deschiseAdmin(peServer), 1);
  // Nimic nu s-a șters: înapoi la calculul panoului, cererea reapare, aceeași.
  assert.equal(cereriAcum(cereri, false)[0], redistribuire);
  assert.equal(cereri.length, 2);
});

test("o cerere de redistribuire deja închisă rămâne și pe server: e o hotărâre, nu o întrebare", () => {
  const confirmata: Cerere = { ...redistribuire, id: 3, inchisa: { anulata: false, alesi: ["e-arena"] } };
  assert.deepEqual(cereriAcum([redistribuire, confirmata], true), [confirmata]);
  assert.equal(deschiseAdmin(cereriAcum([redistribuire, confirmata], true)), 0);
});

test("fără cereri de promovare, pe server nu rămâne nicio cerere de arătat", () => {
  assert.deepEqual(cereriAcum([redistribuire], true), []);
  assert.equal(deschiseAdmin(cereriAcum([redistribuire], true)), 0);
});
