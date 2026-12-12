import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";
import { TABLOU_PROBA } from "./date-proba.ts";
import type { Actiune, Cifra, StareActiune } from "./tipuri.ts";

const t = TABLOU_PROBA;
const actiuni = (): Actiune[] => t.decizii.flatMap((d) => d.actiuni);
const STARI: StareActiune[] = ["propusa", "in_executie", "aplicata", "refuzata", "respinsa", "anulata", "expirata", "esuata"];

/** Unitățile care nu numără vizitatori: minute, procente, angajați. Orice altă cifră numără oameni din public. */
const NU_SUNT_VIZITATORI = new Set(["min", "%", "angajați"]);

test("o seară simulată pe la 21:40, cu agentul autonom și activ", () => {
  assert.equal(t.simulat, true);
  assert.equal(t.oraSerii, "21:40");
  assert.equal(t.mod, "autonom");
  assert.deepEqual(t.stare, { fel: "activ" });
  assert.ok(t.decizii.every((d) => d.simulat), "fiecare decizie e marcată simulată");
});

test("fiecare stare a unei acțiuni apare cel puțin o dată", () => {
  const gasite = new Set(actiuni().map((a) => a.stare));
  for (const s of STARI) assert.ok(gasite.has(s), `lipsește starea ${s}`);
});

test("o notificare către vizitatori propusă, cu termen de expirare", () => {
  const a = actiuni().find((x) => x.stare === "propusa" && x.fel === "notifica_vizitatori");
  assert.ok(a);
  assert.equal(a.treapta, "cu_accept");
  assert.equal(typeof a.expiraInMin, "number");
  assert.ok(a.expiraInMin! > 0);
});

test("o mutare de angajați aplicată care se poate anula și una care nu", () => {
  const mutari = actiuni().filter((a) => a.fel === "muta_angajati" && a.stare === "aplicata");
  assert.ok(mutari.some((a) => a.sePoateAnula));
  assert.ok(mutari.some((a) => !a.sePoateAnula));
  assert.ok(mutari.every((a) => typeof a.aplicataLa === "string"));
});

test("o decizie aplicată are rezultatul măsurat, înainte și după", () => {
  const d = t.decizii.find((x) => x.rezultat && x.actiuni.some((a) => a.stare === "aplicata"));
  assert.ok(d?.rezultat);
  assert.ok(d.rezultat.randuri.length > 0);
});

test("o acțiune refuzată spune limita care a oprit-o", () => {
  const a = actiuni().find((x) => x.stare === "refuzata");
  assert.ok(a?.motivRefuz);
});

test("o decizie are două acțiuni", () => {
  assert.ok(t.decizii.some((d) => d.actiuni.length === 2));
});

test("câmpurile care țin de o stare apar doar la ea", () => {
  for (const a of actiuni()) {
    if (a.expiraInMin !== undefined) assert.equal(a.stare, "propusa", a.id);
    if (a.motivRefuz !== undefined) assert.equal(a.stare, "refuzata", a.id);
    if (a.aplicataLa !== undefined) assert.ok(a.stare === "aplicata" || a.stare === "anulata", a.id);
  }
});

test("o dovadă și sosirile unei porți sunt ascunse sub 10 telefoane", () => {
  assert.ok(t.decizii.some((d) => d.dovezi.some((x) => x.cifra.fel === "ascuns")));
  assert.ok(t.porti.some((p) => p.sosescIn15.fel === "ascuns"));
});

test("porțile publice ale hărții demo: una învechită, una din interior, lipsă, acoperire și surplus", () => {
  const harta = JSON.parse(readFileSync(join(import.meta.dirname, "../../../../map/demo-map.geojson"), "utf8")) as {
    features: { properties: { id: string; name?: string; kind?: string; access?: string } }[];
  };
  const publice = harta.features.filter((f) => f.properties.kind === "gate" && f.properties.access !== "staff");
  const nume = new Map(publice.map((f) => [f.properties.id, f.properties.name]));
  assert.deepEqual(t.porti.map((p) => p.id).sort(), [...nume.keys()].sort());
  for (const p of t.porti) assert.equal(p.nume, nume.get(p.id), p.id);
  assert.ok(t.porti.some((p) => p.invechit));
  const arena = t.porti.find((p) => p.id === "poarta-arena");
  assert.equal(arena?.sursa, "intrari");
  assert.deepEqual(arena?.sosescIn15, { fel: "lipsa" });
  assert.ok(t.porti.some((p) => (p.lipsa ?? 0) > 0), "o poartă descoperită");
  assert.ok(t.porti.some((p) => p.lipsa === 0), "o poartă acoperită");
  assert.ok(t.porti.some((p) => (p.lipsa ?? 0) < 0), "o poartă cu angajați în plus");
  assert.ok(t.porti.some((p) => (p.peDrum ?? 0) > 0), "angajați pe drum");
});

test("lipsa de la fiecare poartă este necesari − prezenți − pe drum", () => {
  for (const p of t.porti) assert.equal(p.lipsa, p.necesari! - p.prezenti! - p.peDrum!, p.id);
});

test("trei scoruri de la aceeași oră a serii, cu ambele rulări de referință", () => {
  assert.ok(t.scor?.acum);
  assert.ok(t.scor.referinte?.doarDispecer && t.scor.referinte.faraDispecer);
  for (const s of [t.scor.acum, t.scor.referinte.doarDispecer, t.scor.referinte.faraDispecer]) {
    assert.ok(s.acoperireMedie >= 0 && s.acoperireMedie <= 1);
    // Vizitatorii numărați de scor (serviți, au renunțat, au intrat) nu sunt niciodată un grup sub 10.
    for (const n of [s.serviti, s.renuntari, s.intrati]) assert.ok(n === 0 || n >= 10, String(n));
  }
});

test("două reguli permanente", () => {
  assert.equal(t.reguli.length, 2);
});

test("identificatorii deciziilor și ai acțiunilor sunt unici", () => {
  const d = t.decizii.map((x) => x.id);
  const a = actiuni().map((x) => x.id);
  assert.equal(new Set(d).size, d.length);
  assert.equal(new Set(a).size, a.length);
});

test("deciziile sunt cele mai noi întâi", () => {
  const ore = t.decizii.map((d) => d.laOra);
  assert.deepEqual(ore, [...ore].sort().reverse());
});

test("nicio cifră despre vizitatori între 1 și 9", () => {
  const vizitatori: [string, Cifra][] = [
    ...t.porti.map((p): [string, Cifra] => [`${p.id} sosesc`, p.sosescIn15]),
    ...t.decizii.flatMap((d) => [
      ...d.dovezi.filter((x) => !NU_SUNT_VIZITATORI.has(x.unitate ?? "")).map((x): [string, Cifra] => [`${d.id} ${x.eticheta}`, x.cifra]),
      ...(d.rezultat?.randuri ?? [])
        .filter((r) => !NU_SUNT_VIZITATORI.has(r.unitate ?? ""))
        .flatMap((r): [string, Cifra][] => [
          [`${d.id} ${r.eticheta} înainte`, r.inainte],
          [`${d.id} ${r.eticheta} după`, r.dupa],
        ]),
    ]),
  ];
  assert.ok(vizitatori.length > 0);
  for (const [unde, c] of vizitatori) if (c.fel === "valoare") assert.ok(c.n === 0 || c.n >= 10, `${unde}: ${c.n}`);
});
