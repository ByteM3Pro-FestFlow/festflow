import assert from "node:assert/strict";
import { test } from "node:test";
import { MODURI, stareaDeciziei, textCifra, textProcent, textSecunde } from "./text.ts";
import type { Actiune, Decizie, StareActiune } from "./tipuri.ts";

test("fiecare mod are o etichetă", () => {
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
  // Rotunjit în jos: „100%” doar de la 1 în sus, ca o acoperire incompletă să nu pară completă.
  assert.equal(textProcent(0.705), "70%");
  assert.equal(textProcent(0.995), "99%");
  assert.equal(textProcent(0.29), "29%");
  assert.equal(textProcent(0.57), "57%");
  assert.equal(textProcent(1), "100%");
  // Niciodată peste „100%”.
  assert.equal(textProcent(1.2), "100%");
  assert.equal(textProcent(37), "100%");
  assert.equal(textProcent(0), "0%");
  assert.equal(textProcent(-0), "0%");
  assert.equal(textProcent(Number.NaN), "–");
  assert.equal(textProcent(Number.POSITIVE_INFINITY), "–");
  assert.equal(textProcent(-0.1), "–");
});

test("formatele scorului și ale porților: număr, minute-om, durată lipsă, vizitatori sub 10", async () => {
  const { textNumar, textMinuteOm, textDurata, textVizitatori } = await import("./text.ts");
  assert.equal(textNumar(11240), "11.240");
  assert.equal(textNumar(0), "0");
  assert.equal(textNumar(null), "–");
  assert.equal(textMinuteOm(38), "38 min-om");
  assert.equal(textMinuteOm(1260), "1.260 min-om");
  assert.equal(textDurata(45), "45 s");
  assert.equal(textDurata(null), "–");
  assert.equal(textVizitatori(0), "0");
  assert.equal(textVizitatori(1), "prea puțini");
  assert.equal(textVizitatori(9), "prea puțini");
  assert.equal(textVizitatori(10), "10");
  assert.equal(textVizitatori(null), "–");
});

test("formatele nu arată niciodată „NaN”, o cifră negativă care nu poate fi negativă sau „-0”", async () => {
  const { textNumar, textMinuteOm, textDurata, textVizitatori } = await import("./text.ts");
  for (const f of [textNumar, textMinuteOm, textDurata, textVizitatori]) {
    assert.equal(f(Number.NaN), "–");
    assert.equal(f(Number.POSITIVE_INFINITY), "–");
    assert.equal(f(Number.NEGATIVE_INFINITY), "–");
    assert.equal(f(-1), "–");
  }
  assert.equal(textNumar(-0), "0");
  assert.equal(textVizitatori(-0), "0");
  assert.equal(textMinuteOm(-0), "0 min-om");
  assert.equal(textDurata(-0), "0 s");
});

test("o parte fără date: ce, apoi motivul, cu un singur punct", async () => {
  const { textFaraDate } = await import("./text.ts");
  assert.equal(textFaraDate("Porți", "serverul nu răspunde"), "Porți: fără date, serverul nu răspunde.");
  assert.equal(textFaraDate("Porți", "serverul nu răspunde."), "Porți: fără date, serverul nu răspunde.");
});

test("câte decizii așteaptă acceptul, cu pluralul românesc", async () => {
  const { textDeciziiAsteapta } = await import("./text.ts");
  const asteptat: [number, string][] = [
    [1, "1 decizie așteaptă acceptul"],
    [2, "2 decizii așteaptă acceptul"],
    [19, "19 decizii așteaptă acceptul"],
    [20, "20 de decizii așteaptă acceptul"],
    [21, "21 de decizii așteaptă acceptul"],
    [100, "100 de decizii așteaptă acceptul"],
    [101, "101 decizii așteaptă acceptul"],
    [119, "119 decizii așteaptă acceptul"],
    [120, "120 de decizii așteaptă acceptul"],
  ];
  for (const [n, text] of asteptat) assert.equal(textDeciziiAsteapta(n), text, String(n));
  assert.equal(textDeciziiAsteapta(0), "");
});

test("deciziile care nu au putut fi citite și lista tăiată, în cuvinte", async () => {
  const { textNecitite, textTaiate } = await import("./text.ts");
  assert.equal(textNecitite(0), "");
  assert.equal(textNecitite(1), "O decizie nu a putut fi citită.");
  assert.equal(textNecitite(2), "2 decizii nu au putut fi citite.");
  assert.equal(textNecitite(21), "21 de decizii nu au putut fi citite.");
  assert.equal(textTaiate(200), "Se arată cele mai noi 200 de decizii.");
});

test("−0 se arată ca 0, nu „-0”, pe fiecare drum al unei cifre", async () => {
  const { procentIntreg, textDurata, textNumar } = await import("./text.ts");
  assert.ok(Object.is(procentIntreg(-0.004), 0));
  assert.ok(Object.is(procentIntreg(-0), 0));
  assert.equal(textNumar(-0), "0");
  assert.equal(textDurata(-0), "0 s");
  assert.equal(textProcent(-0), "0%");
  assert.equal(textCifra({ fel: "valoare", n: -0 }, "oameni"), "0 oameni");
});
