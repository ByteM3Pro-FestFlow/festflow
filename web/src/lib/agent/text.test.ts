import assert from "node:assert/strict";
import { test } from "node:test";
import { MODURI, STARI, stareaDeciziei, textCifra, textProcent, textSecunde } from "./text.ts";
import type { Actiune, Decizie, StareActiune } from "./tipuri.ts";

test("fiecare stare a unei acțiuni și fiecare mod au o etichetă", () => {
  for (const [, eticheta] of Object.entries(STARI)) assert.ok(eticheta.length > 0);
  assert.equal(Object.keys(STARI).length, 9);
  assert.deepEqual(
    MODURI.map((m) => m.id),
    ["oprit", "supravegheat", "autonom"],
  );
});

test("o cifră ascunsă se arată ca „prea puțini”, una lipsă ca o liniuță", () => {
  assert.equal(textCifra({ fel: "valoare", n: 1240 }), "1.240");
  assert.equal(textCifra({ fel: "valoare", n: 9 }, "min"), "9 min");
  assert.equal(textCifra({ fel: "ascuns" }), "prea puțini");
  assert.equal(textCifra({ fel: "lipsa" }), "–");
});

const cu = (...stari: StareActiune[]): Decizie => ({
  id: "d",
  laOra: "21:40",
  declansator: "",
  rezumat: "",
  motiv: "",
  dovezi: [],
  actiuni: stari.map((stare, i): Actiune => ({ id: `a${i}`, fel: "x", text: "", treapta: "automata", stare, loc: null, sePoateAnula: false })),
  rezultat: null,
  simulat: true,
  fel: "actiune",
});

test("starea unei decizii este cea a acțiunii care vine întâi în ordinea stărilor", () => {
  assert.equal(stareaDeciziei(cu("aplicata", "propusa")), "propusa");
  assert.equal(stareaDeciziei(cu("aplicata", "in_executie")), "in_executie");
  assert.equal(stareaDeciziei(cu("aplicata", "esuata")), "aplicata");
  assert.equal(stareaDeciziei(cu("aplicata", "aplicata")), "aplicata");
  assert.equal(stareaDeciziei(cu("anulata")), "anulata");
  assert.equal(stareaDeciziei(cu()), null);
});

test("duratele și procentele scorului", () => {
  assert.equal(textSecunde(45), "45 s");
  assert.equal(textSecunde(540), "9 min");
  assert.equal(textSecunde(95), "1 min 35 s");
  assert.equal(textProcent(0.94), "94%");
  assert.equal(textProcent(0.705), "71%");
});
