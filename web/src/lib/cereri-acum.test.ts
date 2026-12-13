import assert from "node:assert/strict";
import { test } from "node:test";
import type { Cerere } from "./cereri";
import { cereriAcum, deschiseAdmin, inRezerva, vede } from "./cereri-acum.ts";

const redistribuire: Cerere = {
  id: 1,
  zona: "sala-comedie",
  numeZona: "The Fool",
  trimisa: 200,
  grupuri: [{ de: "arena", nume: "Nibiru Arena", cati: 1, intrebati: 80 }],
  raspunsuri: [],
  inchisa: null,
};
const promovare: Cerere = {
  ...redistribuire,
  id: 2,
  zona: "muzeul-planetelor",
  numeZona: "Muzeul Planetelor",
  grupuri: [{ de: "fara-zona", nume: "Fără zonă fixă", cati: 2, intrebati: 10 }],
  promovare: { numeLoc: "Promenada Nibiru", terminata: false },
};
const raspuns = (c: Cerere, id: string): Cerere => ({
  ...c,
  raspunsuri: [{ id, nume: "Ana", zona: "arena", poate: true, la: 1, simulat: false }],
});

test("cererile se văd doar când panoul știe sigur că e pe rezervă: fără flag, calcul în panou sau simulare locală", () => {
  // Flag oprit: ca azi, de la prima randare, orice ar face serverul.
  assert.equal(inRezerva(false, undefined), true);
  assert.equal(inRezerva(false, "server"), true);
  // Flag pornit: serverul se caută încă (nicio vedere), partea se citește, vine de pe server sau nu mai vine.
  for (const fel of [undefined, "se_citeste", "server", "fara_date"] as const) assert.equal(inRezerva(true, fel), false, String(fel));
  // Flag pornit, rezerva știută: serverul nu are tabloul (404) sau nu e server.
  assert.equal(inRezerva(true, "panou"), true);
  assert.equal(inRezerva(true, "local"), true);
});

// Secvența verificării: serverul nu are tabloul (404), adminul întreabă echipa din calculul panoului, apoi tabloul apare
// (`operations_updated`), apoi dispare din nou.
test("o cerere deschisă din calculul panoului nu există pentru ecran cât personalul nu e sigur pe rezervă", () => {
  const cereri = [redistribuire, promovare];
  // 404: calculul panoului, cererile se văd și se numără.
  assert.deepEqual(cereriAcum(cereri, true), cereri);
  assert.equal(deschiseAdmin(cereriAcum(cereri, true)), 2);
  // Tabloul apare: nici redistribuirea, nici promovarea deschisă nu rămân; insigna „Acum” nu are ce număra.
  const peServer = cereriAcum(cereri, false);
  assert.deepEqual(peServer, []);
  assert.equal(deschiseAdmin(peServer), 0);
  // Nimic nu s-a șters: înapoi la calculul panoului, cererile reapar, aceleași.
  assert.equal(cereriAcum(cereri, true)[0], redistribuire);
  assert.equal(cereriAcum(cereri, true)[1], promovare);
  assert.equal(cereri.length, 2);
});

test("o cerere deja închisă rămâne și pe server: e o hotărâre, nu o întrebare", () => {
  const confirmata: Cerere = { ...redistribuire, id: 3, inchisa: { anulata: false, alesi: ["e-arena"] } };
  const misiune: Cerere = { ...promovare, id: 4, inchisa: { anulata: false, alesi: ["e-mobil"] } };
  assert.deepEqual(cereriAcum([redistribuire, confirmata, promovare, misiune], false), [confirmata, misiune]);
  assert.equal(deschiseAdmin(cereriAcum([redistribuire, confirmata], false)), 0);
});

test("salt și vibrație doar pentru o cerere pe care tabul nu a arătat-o niciodată; trei schimbări ok→404→ok nu le repetă", () => {
  const eu = "e-arena";
  const doua = [redistribuire, { ...redistribuire, id: 5 }];
  let vazute: ReadonlySet<number> = new Set();
  let salturi = 0;
  let vibratii = 0;
  const pas = (deschise: Cerere[]) => {
    const v = vede(vazute, deschise, eu);
    vazute = v.vazute;
    if (v.sari) salturi++;
    if (v.vibreaza) vibratii++;
  };
  // Pe server (ok): cererile sunt ascunse, deci nu le vede nimeni.
  pas([]);
  assert.deepEqual([salturi, vibratii, vazute.size], [0, 0, 0]);
  // 404: apar prima dată, deci aduc o dată pe „Acum” și vibrează o dată.
  pas(doua);
  assert.deepEqual([salturi, vibratii], [1, 1]);
  // Încă o randare cu aceleași cereri: nimic.
  pas(doua);
  // ok → 404 → ok → 404: ascunderea nu golește mulțimea, deci revenirile nu mai fac nimic.
  for (let i = 0; i < 3; i++) {
    pas([]);
    assert.equal(vazute.size, 2, "ascunderea nu uită ce s-a văzut");
    pas(doua);
  }
  assert.deepEqual([salturi, vibratii], [1, 1]);
  // O a treia cerere, nouă, pe rezervă: o dată salt și vibrație.
  const treia = { ...redistribuire, id: 6 };
  pas([...doua, treia]);
  pas([...doua, treia]);
  assert.deepEqual([salturi, vibratii], [2, 2]);
  // O cerere nouă la care angajatul a răspuns deja (din alt tab): îl aduce pe „Acum”, dar nu vibrează.
  pas([...doua, treia, raspuns({ ...redistribuire, id: 7 }, eu)]);
  assert.deepEqual([salturi, vibratii], [3, 2]);
});

test("fără nicio cerere nouă, `vede` întoarce aceeași mulțime, ca aplicația să nu mai randeze o dată", () => {
  const vazute: ReadonlySet<number> = new Set([1]);
  assert.equal(vede(vazute, [redistribuire], "e-arena").vazute, vazute);
  assert.equal(vede(vazute, [], "e-arena").vazute, vazute);
});
