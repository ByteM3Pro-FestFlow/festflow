import assert from "node:assert/strict";
import { test } from "node:test";
import { TABLOU_PROBA } from "./date-test.ts";
import { COLOANE, ETICHETE, arataScor, celule, randuri, valoareSiUnitate } from "./scor.ts";
import type { Scor, TreiScoruri } from "./tipuri.ts";

const scor = (s: Partial<Scor> = {}): Scor => ({
  acoperireMedie: 0.94,
  minuteNeacoperite: 38,
  asteptareMaxSec: 540,
  minuteCoadaPorti: 1260,
  incidenteRezolvate: 5,
  incidentePierdute: 0,
  raspunsMediuSec: 95,
  serviti: 4820,
  renuntari: 310,
  intrati: 11240,
  mutari: 14,
  ...s,
});

const trei = (t: Partial<TreiScoruri> = {}): TreiScoruri => ({
  laOra: "21:40",
  acum: scor(),
  referinte: {
    doarDispecer: scor({ acoperireMedie: 0.86, minuteNeacoperite: 96, asteptareMaxSec: 660, incidentePierdute: 1, raspunsMediuSec: 210 }),
    faraDispecer: scor({ acoperireMedie: 0.705, minuteNeacoperite: 212, asteptareMaxSec: 1140, incidentePierdute: 3, raspunsMediuSec: null }),
  },
  ...t,
});

test("cele patru celule: valoarea de acum și ambele referințe", () => {
  const ref = (doar: string, fara: string) => [
    { nume: "doar dispecer", valoare: doar },
    { nume: "fără dispecer", valoare: fara },
  ];
  assert.deepEqual(celule(trei()), [
    { eticheta: "Acoperire medie", acum: "94%", referinte: ref("86%", "70%") },
    { eticheta: "Minute-om neacoperite", acum: "38 min-om", referinte: ref("96 min-om", "212 min-om") },
    { eticheta: "Cea mai lungă așteptare la poartă", acum: "9 min", referinte: ref("11 min", "19 min") },
    { eticheta: "Incidente pierdute", acum: "0", referinte: ref("1", "3") },
  ]);
});

test("valoarea și unitatea se despart doar la „min-om”, ca o unitate să nu se rupă la cratimă", () => {
  assert.deepEqual(valoareSiUnitate("1.234.567 min-om"), ["1.234.567", "min-om"]);
  assert.deepEqual(valoareSiUnitate("38 min-om"), ["38", "min-om"]);
  assert.deepEqual(valoareSiUnitate("94%"), ["94%", null]);
  assert.deepEqual(valoareSiUnitate("1 min 35 s"), ["1 min 35 s", null]);
  assert.deepEqual(valoareSiUnitate("–"), ["–", null]);
  assert.deepEqual(valoareSiUnitate("prea puțini"), ["prea puțini", null]);
});

test("fără rulări de referință, celulele au doar valoarea de acum", () => {
  const c = celule(trei({ referinte: null }));
  assert.equal(c?.length, 4);
  assert.ok(c?.every((x) => x.referinte === null));
  assert.equal(c?.[0].acum, "94%");
});

test("fără scor, nicio celulă și niciun rând: pagina spune că simulatorul nu a trimis încă un scor", () => {
  assert.equal(celule(null), null);
  assert.equal(celule(trei({ acum: null })), null);
  assert.equal(randuri(null), null);
  assert.equal(randuri(trei({ acum: null })), null);
  assert.equal(arataScor(null), "Simulatorul nu a trimis încă un scor.");
  assert.equal(arataScor(trei({ acum: null })), "Simulatorul nu a trimis încă un scor.");
  assert.equal(arataScor(trei()), null);
});

test("tabelul are cele unsprezece cifre, cu etichetele cerute și trei coloane", () => {
  const r = randuri(trei())!;
  assert.deepEqual(
    r.map((x) => x.eticheta),
    [
      "Acoperire medie",
      "Minute-om neacoperite",
      "Cea mai lungă așteptare la poartă",
      "Minute-om la cozile porților",
      "Incidente rezolvate",
      "Incidente pierdute",
      "Răspuns mediu la incident",
      "Serviți la standuri",
      "Au renunțat la coadă",
      "Au intrat",
      "Mutări de angajați",
    ],
  );
  assert.deepEqual(ETICHETE, r.map((x) => x.eticheta));
  assert.deepEqual(COLOANE(trei()), ["Rularea de acum", "Doar dispecer", "Fără dispecer"]);
  assert.deepEqual(r[0].valori, ["94%", "86%", "70%"]);
  assert.deepEqual(r[1].valori, ["38 min-om", "96 min-om", "212 min-om"]);
  assert.deepEqual(r[2].valori, ["9 min", "11 min", "19 min"]);
  assert.deepEqual(r[3].valori, ["1.260 min-om", "1.260 min-om", "1.260 min-om"]);
  assert.deepEqual(r[6].valori, ["1 min 35 s", "3 min 30 s", "–"]);
  assert.deepEqual(r[9].valori, ["11.240", "11.240", "11.240"]);
  assert.ok(r.every((x) => x.valori.length === 3));
});

test("fără referințe, tabelul are o singură coloană", () => {
  const t = trei({ referinte: null });
  assert.deepEqual(COLOANE(t), ["Rularea de acum"]);
  assert.ok(randuri(t)!.every((x) => x.valori.length === 1));
});

test("un răspuns mediu necunoscut este o liniuță, nu zero", () => {
  assert.equal(randuri(trei({ acum: scor({ raspunsMediuSec: null }) }))![6].valori[0], "–");
});

test("vizitatorii din scor sub 10 nu se arată: „prea puțini”; zero rămâne zero", () => {
  const r = randuri(trei({ acum: scor({ serviti: 7, renuntari: 0, intrati: 9 }), referinte: null }))!;
  assert.deepEqual(r[7].valori, ["prea puțini"]);
  assert.deepEqual(r[8].valori, ["0"]);
  assert.deepEqual(r[9].valori, ["prea puțini"]);
  // Angajații și incidentele nu sunt vizitatori: se arată cum sunt.
  assert.deepEqual(randuri(trei({ acum: scor({ mutari: 3, incidenteRezolvate: 2 }), referinte: null }))![10].valori, ["3"]);
});

test("datele de probă dau un scor complet", () => {
  assert.equal(celule(TABLOU_PROBA.scor)?.length, 4);
  assert.equal(randuri(TABLOU_PROBA.scor)?.length, 11);
});

test("o cifră de scor care nu e număr sau e negativă se arată „–”", () => {
  const r = randuri(trei({ acum: scor({ acoperireMedie: Number.NaN, minuteNeacoperite: -5, asteptareMaxSec: Number.POSITIVE_INFINITY, mutari: -1 }), referinte: null }))!;
  assert.deepEqual(r[0].valori, ["–"]);
  assert.deepEqual(r[1].valori, ["–"]);
  assert.deepEqual(r[2].valori, ["–"]);
  assert.deepEqual(r[10].valori, ["–"]);
  assert.ok(r.every((x) => x.valori.every((v) => !v.includes("NaN") && !v.includes("Infinity"))));
});

test("scorul fără date de la server spune de ce, în locul cifrelor", async () => {
  const { arataScor: arata, FARA_SCOR: fara } = await import("./scor.ts");
  assert.equal(arata(null, "serverul nu are încă aceste date"), "Scorul simulatorului: fără date, serverul nu are încă aceste date.");
  assert.equal(arata(null), fara);
});
